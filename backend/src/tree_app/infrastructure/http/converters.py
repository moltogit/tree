"""Conversions between domain/application objects and HTTP schemas."""

from __future__ import annotations

from tree_app.application.dto import LinkView, SubgraphView
from tree_app.domain.entities.person import Person as DomainPerson
from tree_app.domain.entities.tree import Tree as DomainTree
from tree_app.domain.entities.union import Union as DomainUnion
from tree_app.domain.value_objects.fuzzy_date import FuzzyDate as DomainFuzzyDate
from tree_app.domain.value_objects.person_values import (
    Gender as DomainGender,
)
from tree_app.domain.value_objects.person_values import (
    Point as DomainPoint,
)
from tree_app.infrastructure.config import Settings
from tree_app.infrastructure.http.schemas import (
    FuzzyDate,
    FuzzyDatePrecision,
    FuzzyDateQualifier,
    Gender,
    Link,
    LinkKind,
    Person,
    Point,
    SubgraphResponse,
    Tree,
    Union,
)


def fuzzy_date_to_schema(value: DomainFuzzyDate) -> FuzzyDate:
    """Convert a domain FuzzyDate into its contract schema."""
    return FuzzyDate(
        raw=value.raw,
        qualifier=FuzzyDateQualifier(value.qualifier.value),
        precision=FuzzyDatePrecision(value.precision.value),
        year=value.year,
        month=value.month,
        day=value.day,
        end_year=value.end_year,
        end_month=value.end_month,
        end_day=value.end_day,
    )


def fuzzy_date_from_schema(value: FuzzyDate | None) -> DomainFuzzyDate | None:
    """Build a domain FuzzyDate from its editable raw representation."""
    if value is None:
        return None
    return DomainFuzzyDate.parse(value.raw)


def point_to_schema(value: DomainPoint) -> Point:
    """Convert a domain Point into its contract schema."""
    return Point(x=value.x, y=value.y)


def point_from_schema(value: Point | None) -> DomainPoint | None:
    """Convert a contract Point into the domain value object."""
    if value is None:
        return None
    return DomainPoint(x=value.x, y=value.y)


def gender_from_schema(value: Gender) -> DomainGender:
    """Convert a contract Gender enum into the domain enum."""
    return DomainGender(value.value)


def person_to_schema(person: DomainPerson, settings: Settings) -> Person:
    """Convert a domain Person into its contract schema."""
    return Person(
        id=person.id,
        tree_id=person.tree_id,
        display_name=person.display_name,
        gender=Gender(person.gender.value),
        birth_date=(
            fuzzy_date_to_schema(person.birth_date)
            if person.birth_date is not None
            else None
        ),
        death_date=(
            fuzzy_date_to_schema(person.death_date)
            if person.death_date is not None
            else None
        ),
        birth_place=person.birth_place,
        death_place=person.death_place,
        notes=person.notes,
        position=(
            point_to_schema(person.position) if person.position is not None else None
        ),
        is_living=person.is_living(age_years=settings.living_age_years),
        created_at=person.created_at,
        updated_at=person.updated_at,
    )


def tree_to_schema(tree: DomainTree) -> Tree:
    """Convert a domain Tree into its contract schema."""
    return Tree(
        id=tree.id,
        name=tree.name,
        created_at=tree.created_at,
        updated_at=tree.updated_at,
    )


def union_to_schema(union: DomainUnion) -> Union:
    """Convert a domain Union into its contract schema."""
    return Union(
        id=union.id,
        tree_id=union.tree_id,
        partners=list(union.partners),
        children=list(union.children),
        created_at=union.created_at,
        updated_at=union.updated_at,
    )


def link_to_schema(link: LinkView) -> Link:
    """Convert an application LinkView into its contract schema."""
    return Link(
        id=link.id,
        tree_id=link.tree_id,
        kind=LinkKind(link.kind),
        source_person_id=link.source_person_id,
        target_person_id=link.target_person_id,
        union_id=link.union_id,
    )


def subgraph_to_schema(view: SubgraphView, settings: Settings) -> SubgraphResponse:
    """Convert an application SubgraphView into its contract schema."""
    return SubgraphResponse(
        tree=tree_to_schema(view.tree),
        persons=[person_to_schema(person, settings) for person in view.persons],
        unions=[union_to_schema(union) for union in view.unions],
        links=[link_to_schema(link) for link in view.links],
    )
