"""Contract test fixtures: frozen OpenAPI document and an in-memory TreeService fake."""

from __future__ import annotations

from collections.abc import Callable, Mapping
from datetime import UTC, datetime
from pathlib import Path
from typing import Any
from uuid import UUID, uuid4

import pytest
import yaml
from fastapi import FastAPI

from tree_app.application.dto import (
    CreateLinkResult,
    CreateTreeResult,
    DeleteLinkResult,
    DeletePersonResult,
    LinkView,
    QuickCreateResult,
    SubgraphView,
    UndoResult,
    UpdatePersonResult,
)
from tree_app.application.link_ids import (
    make_parent_child_link_id,
    make_partner_link_id,
)
from tree_app.application.services.readiness import ReadinessService
from tree_app.domain import (
    FuzzyDate,
    Gender,
    NotFoundError,
    Person,
    Point,
    SelfRelationshipError,
    Tree,
    Union,
    ValidationError,
)
from tree_app.domain.value_objects.readiness import CheckState
from tree_app.infrastructure.config import Settings
from tree_app.infrastructure.http import create_app

NOW = datetime(2026, 1, 1, 12, 0, tzinfo=UTC)
PATCH_FIELDS = frozenset(
    {
        "display_name",
        "gender",
        "birth_date",
        "death_date",
        "birth_place",
        "death_place",
        "notes",
        "position",
    }
)


class StaticChecker:
    """Minimal readiness checker with a fixed state."""

    def __init__(self, name: str, state: CheckState = CheckState.OK) -> None:
        self.name = name
        self.state = state

    async def check(self) -> CheckState:
        return self.state


def _union_links(union: Union) -> list[LinkView]:
    links: list[LinkView] = []
    if len(union.partners) == 2:
        first, second = sorted(union.partners, key=str)
        links.append(
            LinkView(
                id=make_partner_link_id(union.id, first, second),
                tree_id=union.tree_id,
                kind="partner",
                source_person_id=first,
                target_person_id=second,
                union_id=union.id,
            )
        )
    for parent_id in union.partners:
        for child_id in union.children:
            links.append(
                LinkView(
                    id=make_parent_child_link_id(union.id, parent_id, child_id),
                    tree_id=union.tree_id,
                    kind="parent_child",
                    source_person_id=parent_id,
                    target_person_id=child_id,
                    union_id=union.id,
                )
            )
    return links


class FakeTreeService:
    """In-memory implementation of the W1-M2 TreeService interface."""

    def __init__(self) -> None:
        self.trees: dict[UUID, Tree] = {}
        self.persons: dict[UUID, Person] = {}
        self.unions: dict[UUID, Union] = {}
        self.undo_actions: dict[str, str] = {}
        self.errors: dict[str, Exception] = {}
        self.calls: list[tuple[str, dict[str, Any]]] = []
        self.default_undo_action = "quick_create"

    def _record(self, method: str, **kwargs: Any) -> None:
        self.calls.append((method, kwargs))
        error = self.errors.get(method)
        if error is not None:
            raise error

    def _tree_for(self, tree_id: UUID) -> Tree:
        existing = self.trees.get(tree_id)
        if existing is not None:
            return existing
        tree = Tree(id=tree_id, name="Mi árbol", created_at=NOW, updated_at=NOW)
        self.trees[tree_id] = tree
        return tree

    def _person_for(self, person_id: UUID) -> Person:
        existing = self.persons.get(person_id)
        if existing is not None:
            return existing
        person = Person.create(uuid4(), now=NOW, person_id=person_id)
        self.persons[person_id] = person
        return person

    async def list_trees(self) -> list[Tree]:
        self._record("list_trees")
        return list(self.trees.values())

    async def create_tree(
        self, name: str = "Mi árbol", create_root_person: bool = True
    ) -> CreateTreeResult:
        self._record("create_tree", name=name, create_root_person=create_root_person)
        tree = Tree.create(name, now=NOW)
        self.trees[tree.id] = tree
        root_person: Person | None = None
        if create_root_person:
            root_person = Person.create(tree.id, now=NOW)
            self.persons[root_person.id] = root_person
        return CreateTreeResult(tree=tree, root_person=root_person)

    async def get_tree(self, tree_id: UUID) -> Tree:
        self._record("get_tree", tree_id=tree_id)
        return self._tree_for(tree_id)

    async def update_tree(self, tree_id: UUID, name: str) -> Tree:
        self._record("update_tree", tree_id=tree_id, name=name)
        tree = self._tree_for(tree_id)
        tree.rename(name, now=NOW)
        return tree

    async def get_subgraph(
        self,
        tree_id: UUID,
        root_person_id: UUID | None = None,
        depth: int = 12,
    ) -> SubgraphView:
        self._record(
            "get_subgraph",
            tree_id=tree_id,
            root_person_id=root_person_id,
            depth=depth,
        )
        tree = self._tree_for(tree_id)
        persons = [p for p in self.persons.values() if p.tree_id == tree_id]
        unions = [u for u in self.unions.values() if u.tree_id == tree_id]
        links = sorted(
            (link for union in unions for link in _union_links(union)),
            key=lambda link: link.id,
        )
        return SubgraphView(tree=tree, persons=persons, unions=unions, links=links)

    async def quick_create_person(
        self,
        tree_id: UUID,
        *,
        display_name: str | None = None,
        position: Point | None = None,
        relative_to_person_id: UUID | None = None,
        relation_kind: str | None = None,
    ) -> QuickCreateResult:
        self._record(
            "quick_create_person",
            tree_id=tree_id,
            display_name=display_name,
            position=position,
            relative_to_person_id=relative_to_person_id,
            relation_kind=relation_kind,
        )
        self._tree_for(tree_id)
        person = Person.create(tree_id, display_name, position=position, now=NOW)
        self.persons[person.id] = person
        result_union: Union | None = None
        links: list[LinkView] = []
        if relative_to_person_id is not None:
            if relation_kind is None:
                raise ValidationError(
                    "relation_kind is required when relative_to_person_id is set"
                )
            relative = self._person_for(relative_to_person_id)
            if relation_kind == "parent":
                result_union = Union.create(
                    tree_id, partners=[person.id], children=[relative.id], now=NOW
                )
            elif relation_kind == "partner":
                result_union = Union.create(
                    tree_id, partners=[relative.id, person.id], now=NOW
                )
            elif relation_kind == "child":
                result_union = Union.create(
                    tree_id, partners=[relative.id], children=[person.id], now=NOW
                )
            else:
                raise ValidationError(
                    "relation_kind must be one of parent, partner, child"
                )
            self.unions[result_union.id] = result_union
            links = sorted(
                (
                    link
                    for link in _union_links(result_union)
                    if person.id in (link.source_person_id, link.target_person_id)
                ),
                key=lambda link: link.id,
            )
        token = str(uuid4())
        self.undo_actions[token] = "quick_create"
        return QuickCreateResult(
            person=person,
            links=links,
            union=result_union,
            undo_token=token,
        )

    async def get_person(self, person_id: UUID) -> Person:
        self._record("get_person", person_id=person_id)
        return self._person_for(person_id)

    async def update_person(
        self, person_id: UUID, changes: Mapping[str, object]
    ) -> UpdatePersonResult:
        recorded = dict(changes)
        self._record("update_person", person_id=person_id, changes=recorded)
        current = self._person_for(person_id)
        unknown = set(changes) - PATCH_FIELDS
        if unknown:
            raise ValidationError(
                "Unknown person fields: " + ", ".join(sorted(unknown))
            )
        data: dict[str, Any] = {
            "display_name": current.display_name,
            "gender": current.gender,
            "birth_date": current.birth_date,
            "death_date": current.death_date,
            "birth_place": current.birth_place,
            "death_place": current.death_place,
            "notes": current.notes,
            "position": current.position,
        }
        for key, value in changes.items():
            data[key] = value
        updated = Person(
            id=current.id,
            tree_id=current.tree_id,
            created_at=current.created_at,
            updated_at=NOW,
            **data,
        )
        self.persons[person_id] = updated
        token = str(uuid4())
        self.undo_actions[token] = "update_person"
        return UpdatePersonResult(person=updated, undo_token=token)

    async def delete_person(self, person_id: UUID) -> DeletePersonResult:
        self._record("delete_person", person_id=person_id)
        person = self.persons.pop(person_id, None)
        if person is not None:
            for union in list(self.unions.values()):
                if person_id in union.partners:
                    union.remove_partner(person_id, now=NOW)
                if person_id in union.children:
                    union.remove_child(person_id, now=NOW)
        token = str(uuid4())
        self.undo_actions[token] = "delete_person"
        return DeletePersonResult(deleted_person_id=person_id, undo_token=token)

    async def create_link(
        self,
        tree_id: UUID,
        *,
        kind: str,
        person_id: UUID,
        other_person_id: UUID,
    ) -> CreateLinkResult:
        self._record(
            "create_link",
            tree_id=tree_id,
            kind=kind,
            person_id=person_id,
            other_person_id=other_person_id,
        )
        self._tree_for(tree_id)
        if person_id == other_person_id:
            raise SelfRelationshipError("A person cannot be linked to themself")
        if kind == "partner":
            union = Union.create(
                tree_id, partners=[person_id, other_person_id], now=NOW
            )
            first, second = sorted((person_id, other_person_id), key=str)
            link = LinkView(
                id=make_partner_link_id(union.id, first, second),
                tree_id=tree_id,
                kind="partner",
                source_person_id=first,
                target_person_id=second,
                union_id=union.id,
            )
        elif kind == "parent_child":
            union = Union.create(
                tree_id, partners=[person_id], children=[other_person_id], now=NOW
            )
            link = LinkView(
                id=make_parent_child_link_id(union.id, person_id, other_person_id),
                tree_id=tree_id,
                kind="parent_child",
                source_person_id=person_id,
                target_person_id=other_person_id,
                union_id=union.id,
            )
        else:
            raise ValidationError("kind must be partner or parent_child")
        self.unions[union.id] = union
        token = str(uuid4())
        self.undo_actions[token] = "create_link"
        return CreateLinkResult(link=link, union=union, undo_token=token)

    async def delete_link(self, tree_id: UUID, link_id: str) -> DeleteLinkResult:
        self._record("delete_link", tree_id=tree_id, link_id=link_id)
        token = str(uuid4())
        self.undo_actions[token] = "delete_link"
        return DeleteLinkResult(deleted_link_id=link_id, undo_token=token)

    async def undo(self, tree_id: UUID, undo_token: str) -> UndoResult:
        self._record("undo", tree_id=tree_id, undo_token=undo_token)
        action = self.undo_actions.pop(undo_token, self.default_undo_action)
        return UndoResult(undone=True, action=action, tree_id=tree_id)


@pytest.fixture(scope="session")
def contract_doc() -> dict[str, Any]:
    contract_path = Path(__file__).resolve().parents[3] / "contracts" / "openapi.yaml"
    loaded = yaml.safe_load(contract_path.read_text(encoding="utf-8"))
    assert isinstance(loaded, dict)
    return loaded


@pytest.fixture
def fake_service() -> FakeTreeService:
    return FakeTreeService()


@pytest.fixture
def app_factory(
    fake_service: FakeTreeService,
) -> Callable[..., FastAPI]:
    def _factory(
        *,
        tree_service: FakeTreeService | None = None,
        readiness: bool = True,
        **settings_overrides: Any,
    ) -> FastAPI:
        checkers: list[StaticChecker] = []
        if readiness:
            checkers = [StaticChecker("database", CheckState.OK)]
        return create_app(
            settings=Settings(_env_file=None, **settings_overrides),
            readiness_service=ReadinessService(checkers),
            tree_service=tree_service if tree_service is not None else fake_service,
        )

    return _factory


@pytest.fixture
def app(app_factory: Callable[..., FastAPI]) -> FastAPI:
    return app_factory()


@pytest.fixture
def sample_tree() -> Tree:
    return Tree(id=uuid4(), name="Familia", created_at=NOW, updated_at=NOW)


@pytest.fixture
def sample_person(sample_tree: Tree) -> Person:
    return Person(
        id=uuid4(),
        tree_id=sample_tree.id,
        display_name="Ana",
        gender=Gender.FEMALE,
        birth_date=FuzzyDate.parse("BET 1940 AND 1945"),
        death_date=None,
        birth_place="Rosario",
        death_place=None,
        notes="Notas",
        position=Point(10.0, 20.0),
        created_at=NOW,
        updated_at=NOW,
    )


def not_found() -> NotFoundError:
    return NotFoundError("Missing")
