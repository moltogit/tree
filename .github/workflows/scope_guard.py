#!/usr/bin/env python3
"""Scope guard for Tree milestone PRs.

Validates that every file changed in a pull request belongs to the allowed
paths of the milestone inferred from the branch name
(``feat/w<wave>-m<milestone>-<slug>`` -> ``W<wave>-M<milestone>``) or, as a
fallback, from a ``milestone:W<wave>-M<milestone>`` PR label.

Only the Python standard library is used so the script can run directly on
GitHub-hosted runners (``python3 .github/workflows/scope_guard.py``).
"""

from __future__ import annotations

import argparse
import fnmatch
import json
import os
import re
import sys
from pathlib import Path

OWNERSHIP: dict[str, tuple[str, ...]] = {
    "W0-M1": ("infra/**", "docker-compose.yml", "Makefile"),
    "W0-M2": ("backend/**",),
    "W0-M3": ("frontend/**",),
    "W0-M4": (".github/workflows/**", "e2e/**"),
    "W1-M1": (
        "backend/src/tree_app/domain/**",
        "backend/tests/unit/domain/**",
    ),
    "W1-M2": (
        "backend/src/tree_app/application/**",
        "backend/src/tree_app/infrastructure/db/**",
        "backend/alembic/**",
        "backend/tests/integration/**",
    ),
    "W1-M3": (
        "backend/src/tree_app/infrastructure/http/**",
        "backend/tests/contract/**",
    ),
    "W1-M4": (
        "frontend/src/features/canvas/**",
        "frontend/src/features/quick-actions/**",
        "frontend/src/core/commands/**",
    ),
    "W1-M5": ("frontend/src/features/inspector/**",),
    "W2-M1": (
        "backend/src/tree_app/domain/security/**",
        "backend/src/tree_app/infrastructure/auth/**",
    ),
    "W2-M2": (
        "backend/src/tree_app/domain/versioning/**",
        "backend/src/tree_app/infrastructure/db/snapshots/**",
    ),
    "W2-M3": (
        "backend/src/tree_app/infrastructure/storage/**",
        "backend/src/tree_app/domain/sources/**",
    ),
    "W2-M4": (
        "backend/src/tree_app/infrastructure/gedcom/**",
        "backend/tests/fixtures/gedcom/**",
    ),
    "W2-M5": (
        "frontend/src/features/sharing/**",
        "frontend/src/features/history/**",
        "frontend/src/features/gedcom/**",
    ),
    "W3-M1": (
        "backend/src/tree_app/infrastructure/outbox/**",
        "backend/src/tree_app/infrastructure/workers/**",
        "backend/src/tree_app/infrastructure/vector/**",
    ),
    "W3-M2": (
        "backend/src/tree_app/infrastructure/ai/**",
        "backend/src/tree_app/application/ai/**",
    ),
    "W3-M3": (
        "backend/src/tree_app/domain/resolution/**",
        "backend/src/tree_app/application/resolution/**",
    ),
    "W3-M4": (
        "frontend/src/features/ai-chat/**",
        "frontend/src/features/dedup/**",
    ),
    "W4-M1": (
        "backend/src/tree_app/domain/analytics/**",
        "backend/src/tree_app/application/analytics/**",
    ),
    "W4-M2": ("backend/src/tree_app/infrastructure/external/**",),
    "W4-M3": ("frontend/src/features/analytics/**",),
    "W4-M4": (
        "infra/observability/**",
        "backend/tests/load/**",
        ".github/workflows/release.yml",
    ),
}

BRANCH_RE = re.compile(r"^feat/w(\d+)-m(\d+)(?:-|$)", re.IGNORECASE)
MILESTONE_RE = re.compile(r"^W(\d+)-M(\d+)$", re.IGNORECASE)
LABEL_PREFIX = "milestone:"


def normalize_milestone(value: str) -> str | None:
    match = MILESTONE_RE.match(value.strip())
    if not match:
        return None
    return f"W{int(match.group(1))}-M{int(match.group(2))}"


def milestone_from_branch(branch: str) -> str | None:
    cleaned = branch.strip()
    for prefix in ("refs/heads/", "origin/"):
        if cleaned.startswith(prefix):
            cleaned = cleaned[len(prefix) :]
    match = BRANCH_RE.match(cleaned)
    if not match:
        return None
    return f"W{int(match.group(1))}-M{int(match.group(2))}"


def milestone_from_labels(labels: list[str]) -> str | None:
    found: list[str] = []
    for raw in labels:
        label = raw.strip()
        if not label.lower().startswith(LABEL_PREFIX):
            continue
        milestone = normalize_milestone(label[len(LABEL_PREFIX) :])
        if milestone and milestone not in found:
            found.append(milestone)
    if len(found) > 1:
        raise ValueError(
            "conflicting milestone labels found: " + ", ".join(found)
        )
    return found[0] if found else None


def labels_from_event() -> list[str]:
    event_path = os.environ.get("GITHUB_EVENT_PATH")
    if not event_path:
        return []
    path = Path(event_path)
    if not path.is_file():
        return []
    try:
        payload = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as exc:
        print(
            f"::warning::Could not read GitHub event payload {event_path}: {exc}",
            file=sys.stderr,
        )
        return []
    pull_request = payload.get("pull_request") or {}
    raw_labels = pull_request.get("labels") or []
    return [
        str(label.get("name", ""))
        for label in raw_labels
        if isinstance(label, dict)
    ]


def read_changed_files(args: argparse.Namespace) -> list[str]:
    if args.files is not None:
        raw_lines = args.files
    elif args.files_file:
        raw_lines = Path(args.files_file).read_text(encoding="utf-8").splitlines()
    else:
        raw_lines = sys.stdin.read().splitlines()

    files: list[str] = []
    for line in raw_lines:
        path = line.strip()
        if not path:
            continue
        path = path.replace("\\", "/")
        while path.startswith("./"):
            path = path[2:]
        if path and path not in files:
            files.append(path)
    return files


def path_allowed(path: str, patterns: tuple[str, ...]) -> bool:
    return any(fnmatch.fnmatchcase(path, pattern) for pattern in patterns)


def resolve_milestone(args: argparse.Namespace) -> tuple[str, str]:
    if args.milestone:
        milestone = normalize_milestone(args.milestone)
        if not milestone:
            raise ValueError(
                f"invalid --milestone value '{args.milestone}'; "
                "expected W<wave>-M<milestone> (e.g. W0-M4)"
            )
        if milestone not in OWNERSHIP:
            raise ValueError(
                f"milestone {milestone} is not defined in the ownership matrix. "
                "Known milestones: " + ", ".join(OWNERSHIP)
            )
        return milestone, "explicit --milestone"

    branch = (
        args.branch
        or os.environ.get("GITHUB_HEAD_REF")
        or os.environ.get("GITHUB_REF_NAME")
        or ""
    )
    branch_milestone = milestone_from_branch(branch) if branch else None

    if args.labels is not None:
        labels = [part for part in args.labels.split(",") if part.strip()]
    else:
        labels = labels_from_event()
    label_milestone = milestone_from_labels(labels)

    if branch_milestone and label_milestone and branch_milestone != label_milestone:
        print(
            f"::warning::Branch '{branch}' implies {branch_milestone} but "
            f"label implies {label_milestone}; using branch-derived milestone.",
            file=sys.stderr,
        )

    if branch_milestone:
        if branch_milestone in OWNERSHIP:
            return branch_milestone, f"branch '{branch}'"
        if label_milestone and label_milestone in OWNERSHIP:
            return label_milestone, f"label milestone:{label_milestone}"
        raise ValueError(
            f"milestone {branch_milestone} parsed from branch '{branch}' is not "
            "defined in the ownership matrix. Known milestones: "
            + ", ".join(OWNERSHIP)
        )

    if label_milestone:
        if label_milestone in OWNERSHIP:
            return label_milestone, f"label milestone:{label_milestone}"
        raise ValueError(
            f"milestone {label_milestone} from PR label is not defined in the "
            "ownership matrix. Known milestones: " + ", ".join(OWNERSHIP)
        )

    raise ValueError(
        "could not determine the milestone: "
        f"branch '{branch or '<unknown>'}' does not match "
        "'feat/w<wave>-m<milestone>-<slug>' (e.g. feat/w0-m4-ci-e2e) and no "
        "'milestone:W<wave>-M<milestone>' label was found. Scope guard only "
        "validates agent milestone branches; merges to wave/** and main are "
        "handled by the orchestrator."
    )


def parse_args(argv: list[str]) -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description="Validate PR changed files against milestone ownership."
    )
    parser.add_argument(
        "--milestone",
        help="Explicit milestone (e.g. W0-M4). Overrides branch/label detection.",
    )
    parser.add_argument(
        "--branch",
        help="Branch name used to infer the milestone (defaults to GITHUB_HEAD_REF/GITHUB_REF_NAME).",
    )
    parser.add_argument(
        "--labels",
        help="Comma-separated PR labels (defaults to reading GITHUB_EVENT_PATH).",
    )
    parser.add_argument(
        "--files",
        nargs="*",
        help="Changed files passed directly on the command line.",
    )
    parser.add_argument(
        "--files-file",
        help="Path to a newline-separated list of changed files.",
    )
    return parser.parse_args(argv)


def main(argv: list[str]) -> int:
    args = parse_args(argv)

    try:
        milestone, source = resolve_milestone(args)
    except ValueError as exc:
        print(f"::error::{exc}", file=sys.stderr)
        print(f"ERROR: {exc}", file=sys.stderr)
        return 1

    allowed = OWNERSHIP[milestone]
    changed = read_changed_files(args)

    print(f"Milestone: {milestone} (from {source})")
    print("Allowed paths:")
    for pattern in allowed:
        print(f"  - {pattern}")

    if not changed:
        print("No changed files detected; scope guard passed.")
        return 0

    violations = [path for path in changed if not path_allowed(path, allowed)]

    if violations:
        print(
            f"::error::Scope violation for {milestone}: "
            f"{len(violations)} changed file(s) outside allowed paths.",
            file=sys.stderr,
        )
        for path in violations:
            print(f"  - {path}", file=sys.stderr)
        print(f"Allowed paths for {milestone}:", file=sys.stderr)
        for pattern in allowed:
            print(f"  - {pattern}", file=sys.stderr)
        print(
            "Move out-of-scope changes to the milestone branch/PR that owns them.",
            file=sys.stderr,
        )
        return 1

    print(
        f"Scope guard passed: {len(changed)} changed file(s) belong to {milestone}."
    )
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
