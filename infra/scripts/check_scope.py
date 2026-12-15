#!/usr/bin/env python3
"""Valida que los archivos tocados pertenezcan al scope (hito) declarado.

Lee la matriz de propiedad de ``infra/scope-manifest.json`` y comprueba que
cada archivo del cambio actual esté cubierto por algún patrón glob del scope.
Solo usa la biblioteca estándar de Python 3.12.

Uso:
    # Lista explícita de archivos:
    python3 infra/scripts/check_scope.py --scope W0-M1 \\
        --files infra/docker/backend.Dockerfile docker-compose.yml

    # Desde stdin (uno por línea):
    git diff --name-only | python3 infra/scripts/check_scope.py --scope W1-M1

    # Sin --files ni stdin: usa el diff actual del repo
    # (git diff HEAD + untracked):
    python3 infra/scripts/check_scope.py --scope W0-M1

    # Scope de ola completa (agrega todos los hitos W0-M*):
    python3 infra/scripts/check_scope.py --scope W0

    # Ver la matriz / un scope sin validar:
    python3 infra/scripts/check_scope.py --list
    python3 infra/scripts/check_scope.py --scope W1-M2 --print-paths

Códigos de salida:
    0  Todos los archivos están dentro del scope (o no hay archivos).
    1  Hay archivos fuera de scope, el scope no existe o el manifiesto es inválido.
"""

from __future__ import annotations

import argparse
import fnmatch
import json
import subprocess
import sys
from pathlib import Path, PurePosixPath
from typing import Iterable

DEFAULT_MANIFEST = Path(__file__).resolve().parent.parent / "scope-manifest.json"


def load_manifest(path: Path) -> dict:
    """Carga y valida mínimamente el manifiesto JSON."""
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except OSError as exc:
        raise SystemExit(f"error: no se pudo leer el manifiesto {path}: {exc}")
    except json.JSONDecodeError as exc:
        raise SystemExit(f"error: manifiesto JSON inválido {path}: {exc}")
    scopes = data.get("scopes")
    if not isinstance(scopes, dict) or not scopes:
        raise SystemExit(f"error: {path} no contiene un objeto 'scopes' válido")
    return data


def resolve_scope(scopes: dict, scope: str) -> tuple[str, dict]:
    """Resuelve un hito exacto (W0-M1) o una ola (W0 -> todos sus hitos)."""
    if scope in scopes:
        entry = scopes[scope]
        return scope, {
            "title": entry.get("title", ""),
            "paths": list(entry.get("paths", [])),
        }

    prefix = f"{scope}-"
    matched = {name: entry for name, entry in scopes.items() if name.startswith(prefix)}
    if matched:
        combined: list[str] = []
        for entry in matched.values():
            for pattern in entry.get("paths", []):
                if pattern not in combined:
                    combined.append(pattern)
        return scope, {
            "title": f"todos los hitos {scope} ({', '.join(sorted(matched))})",
            "paths": combined,
        }

    available = ", ".join(scopes)
    raise SystemExit(f"error: scope '{scope}' desconocido. Disponibles: {available}")


def normalize_path(raw: str, repo_root: Path) -> str:
    """Normaliza un path a forma POSIX relativa al repo cuando sea posible."""
    value = raw.strip().strip('"')
    if not value:
        return ""
    value = value.replace("\\", "/")
    path = Path(value)
    if path.is_absolute():
        try:
            value = path.resolve().relative_to(repo_root).as_posix()
        except ValueError:
            value = path.as_posix()
    while value.startswith("./"):
        value = value[2:]
    return value.rstrip("/")


def is_allowed(path: str, patterns: Iterable[str]) -> bool:
    """Comprueba si ``path`` matchea algún patrón glob del scope."""
    pure = PurePosixPath(path)
    for pattern in patterns:
        # fnmatch permite que '*' cruce '/', por lo que 'dir/**' cubre todo
        # el subárbol. Además aceptamos match estructural de PurePosixPath.
        if fnmatch.fnmatchcase(path, pattern):
            return True
        if pure.match(pattern):
            return True
    return False


def find_repo_root() -> Path:
    """Devuelve la raíz del repo git (o el cwd si no estamos en un repo)."""
    try:
        result = subprocess.run(
            ["git", "rev-parse", "--show-toplevel"],
            check=True,
            capture_output=True,
            text=True,
        )
        return Path(result.stdout.strip())
    except (OSError, subprocess.CalledProcessError):
        return Path.cwd()


def git_files(repo_root: Path) -> list[str]:
    """Lista archivos modificados/untracked del repo actual."""
    commands = [
        ["git", "diff", "--name-only", "--diff-filter=ACMR", "HEAD"],
        ["git", "ls-files", "--others", "--exclude-standard"],
    ]
    files: list[str] = []
    for cmd in commands:
        try:
            result = subprocess.run(
                cmd,
                cwd=repo_root,
                check=True,
                capture_output=True,
                text=True,
            )
        except (OSError, subprocess.CalledProcessError) as exc:
            raise SystemExit(f"error: falló '{' '.join(cmd)}': {exc}")
        for line in result.stdout.splitlines():
            path = normalize_path(line, repo_root)
            if path and path not in files:
                files.append(path)
    return files


def read_stdin_files(repo_root: Path) -> list[str]:
    files: list[str] = []
    for line in sys.stdin:
        for token in line.split():
            path = normalize_path(token, repo_root)
            if path and path not in files:
                files.append(path)
    return files


def collect_files(args: argparse.Namespace, repo_root: Path) -> list[str]:
    if args.files is not None:
        raw_files = args.files
    elif not sys.stdin.isatty():
        raw_files = []
        for line in sys.stdin:
            raw_files.extend(line.split())
        # stdin vacío (p. ej. /dev/null en make): usar el diff de git.
        if not raw_files:
            return git_files(repo_root)
    else:
        return git_files(repo_root)

    files: list[str] = []
    for raw in raw_files:
        path = normalize_path(raw, repo_root)
        if path and path not in files:
            files.append(path)
    return files


def parse_args(argv: list[str] | None = None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description="Valida archivos contra la matriz de scope de infra/scope-manifest.json.",
    )
    parser.add_argument(
        "--scope",
        help="Hito (p. ej. W0-M1) o ola completa (W0).",
    )
    parser.add_argument(
        "--files",
        nargs="*",
        default=None,
        help="Lista de archivos a validar. Si se omite, lee stdin o usa git diff.",
    )
    parser.add_argument(
        "--manifest",
        type=Path,
        default=DEFAULT_MANIFEST,
        help=f"Ruta al manifiesto JSON (default: {DEFAULT_MANIFEST}).",
    )
    parser.add_argument(
        "--list",
        action="store_true",
        help="Lista todos los scopes definidos y sale.",
    )
    parser.add_argument(
        "--print-paths",
        action="store_true",
        help="Imprime los patrones permitidos del scope y sale.",
    )
    return parser.parse_args(argv)


def main(argv: list[str] | None = None) -> int:
    args = parse_args(argv)
    manifest = load_manifest(args.manifest)
    scopes = manifest["scopes"]

    if args.list:
        for name, entry in scopes.items():
            print(f"{name}: {entry.get('title', '')}")
            for pattern in entry.get("paths", []):
                print(f"  - {pattern}")
        return 0

    if not args.scope:
        print("error: --scope es obligatorio (o usá --list).", file=sys.stderr)
        return 1

    scope_name, scope = resolve_scope(scopes, args.scope)

    if args.print_paths:
        for pattern in scope["paths"]:
            print(pattern)
        return 0

    repo_root = find_repo_root()
    files = collect_files(args, repo_root)

    if not files:
        print(f"[scope] {scope_name}: sin archivos para validar (OK).")
        return 0

    violations = [path for path in files if not is_allowed(path, scope["paths"])]

    if violations:
        print(
            f"[scope] {scope_name} — {scope['title']}: "
            f"{len(violations)} de {len(files)} archivo(s) FUERA de scope:",
            file=sys.stderr,
        )
        for path in violations:
            print(f"  FAIL {path}", file=sys.stderr)
        print("  Permitidos:", file=sys.stderr)
        for pattern in scope["paths"]:
            print(f"    - {pattern}", file=sys.stderr)
        return 1

    print(
        f"[scope] {scope_name} — {scope['title']}: "
        f"{len(files)} archivo(s) dentro de scope (OK)."
    )
    for path in files:
        print(f"  OK {path}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
