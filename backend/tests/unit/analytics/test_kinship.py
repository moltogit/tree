"""Unit and property tests for the pure kinship calculator."""

from __future__ import annotations

from datetime import UTC, datetime
from uuid import UUID, uuid4

import pytest
from hypothesis import given
from hypothesis import settings as hypothesis_settings
from hypothesis import strategies as st

from tree_app.domain.analytics import (
    KinshipLink,
    KinshipResult,
    calculate_kinship,
)
from tree_app.domain.entities.person import Person
from tree_app.domain.errors import NotFoundError
from tree_app.domain.value_objects.person_values import Gender

NOW = datetime(2026, 1, 1, 12, 0, tzinfo=UTC)


def make_person(
    name: str,
    *,
    gender: Gender = Gender.UNKNOWN,
    person_id: UUID | None = None,
    tree_id: UUID | None = None,
) -> Person:
    return Person.create(
        tree_id or uuid4(),
        name,
        gender=gender,
        person_id=person_id,
        now=NOW,
    )


def people_map(*persons: Person) -> dict[UUID, Person]:
    return {person.id: person for person in persons}


def parent_link(parent: Person, child: Person, link_id: str) -> KinshipLink:
    return KinshipLink(
        source_id=parent.id,
        target_id=child.id,
        kind="parent_child",
        link_id=link_id,
    )


def partner_link(a: Person, b: Person, link_id: str) -> KinshipLink:
    first, second = sorted((a, b), key=lambda person: str(person.id))
    return KinshipLink(
        source_id=first.id,
        target_id=second.id,
        kind="partner",
        link_id=link_id,
    )


def test_same_person_and_missing_person() -> None:
    ana = make_person("Ana", gender=Gender.FEMALE)
    persons = people_map(ana)
    result = calculate_kinship(ana.id, ana.id, persons, [])
    assert result == KinshipResult(
        related=True,
        relationship="misma persona",
        description="Es la misma persona",
        degree=None,
        path_person_ids=[ana.id],
        path_link_ids=[],
    )

    missing = uuid4()
    with pytest.raises(NotFoundError) as exc_info:
        calculate_kinship(missing, ana.id, persons, [])
    assert exc_info.value.code == "person_not_found"
    with pytest.raises(NotFoundError) as exc_info:
        calculate_kinship(ana.id, missing, persons, [])
    assert exc_info.value.code == "person_not_found"


def test_unrelated_people() -> None:
    ana = make_person("Ana", gender=Gender.FEMALE)
    beto = make_person("Beto", gender=Gender.MALE)
    result = calculate_kinship(ana.id, beto.id, people_map(ana, beto), [])
    assert result.related is False
    assert result.relationship == "sin parentesco"
    assert result.description == "No se encontró parentesco en el árbol"
    assert result.degree is None
    assert result.path_person_ids == []
    assert result.path_link_ids == []


def test_direct_parent_child_description_and_relationship() -> None:
    ana = make_person("Ana", gender=Gender.FEMALE)
    beto = make_person("Beto", gender=Gender.MALE)
    link = parent_link(ana, beto, "l1")
    persons = people_map(ana, beto)

    forward = calculate_kinship(ana.id, beto.id, persons, [link])
    assert forward.related is True
    assert forward.degree == 1
    assert forward.description == "Ana es madre de Beto"
    assert forward.relationship == "hijo"  # B relative to A, using B's gender
    assert forward.path_person_ids == [ana.id, beto.id]
    assert forward.path_link_ids == ["l1"]

    backward = calculate_kinship(beto.id, ana.id, persons, [link])
    assert backward.related is True
    assert backward.degree == 1
    assert backward.description == "Beto es hijo de Ana"
    assert backward.relationship == "madre"  # B (Ana) relative to A (Beto)
    assert backward.path_person_ids == [beto.id, ana.id]
    assert backward.path_link_ids == ["l1"]


def test_unknown_and_other_gender_forms() -> None:
    unknown = make_person("Alex", gender=Gender.UNKNOWN)
    other = make_person("Sam", gender=Gender.OTHER)
    child = make_person("Hija", gender=Gender.FEMALE)
    link = parent_link(unknown, other, "l1")
    link2 = parent_link(unknown, child, "l2")
    persons = people_map(unknown, other, child)
    result = calculate_kinship(unknown.id, other.id, persons, [link])
    assert result.description == "Alex es padre/madre de Sam"
    assert result.relationship == "hijo/a"
    result2 = calculate_kinship(unknown.id, child.id, persons, [link2])
    assert result2.description == "Alex es padre/madre de Hija"
    assert result2.relationship == "hija"


def test_multigeneration_description() -> None:
    ana = make_person("Ana", gender=Gender.FEMALE)
    beto = make_person("Beto", gender=Gender.MALE)
    carla = make_person("Carla", gender=Gender.FEMALE)
    links = [
        parent_link(ana, beto, "l1"),
        parent_link(beto, carla, "l2"),
    ]
    result = calculate_kinship(
        ana.id, carla.id, people_map(ana, beto, carla), links
    )
    assert result.degree == 2
    assert result.description == "Ana es madre de Beto; Beto es padre de Carla"
    assert result.relationship == "nieta"
    assert result.path_person_ids == [ana.id, beto.id, carla.id]
    assert result.path_link_ids == ["l1", "l2"]


def test_relationship_labels_for_common_patterns() -> None:
    # Grandparent: A=grandchild, B=grandmother via [up, up].
    grandchild = make_person("Nieta", gender=Gender.FEMALE)
    parent = make_person("Madre", gender=Gender.FEMALE)
    grandmother = make_person("Abuela", gender=Gender.FEMALE)
    gp_links = [
        parent_link(grandmother, parent, "g1"),
        parent_link(parent, grandchild, "g2"),
    ]
    gp_persons = people_map(grandmother, parent, grandchild)
    grandparent_result = calculate_kinship(
        grandchild.id, grandmother.id, gp_persons, gp_links
    )
    assert grandparent_result.relationship == "abuela"
    assert grandparent_result.degree == 2
    grandchild_result = calculate_kinship(
        grandmother.id, grandchild.id, gp_persons, gp_links
    )
    assert grandchild_result.relationship == "nieta"
    assert grandchild_result.description == (
        "Abuela es madre de Madre; Madre es madre de Nieta"
    )

    # Sibling: A -> parent (up) -> B (down).
    sibling_a = make_person("Hermana", gender=Gender.FEMALE)
    sibling_b = make_person("Hermano", gender=Gender.MALE)
    sib_parent = make_person("Padre", gender=Gender.MALE)
    sib_links = [
        parent_link(sib_parent, sibling_a, "s1"),
        parent_link(sib_parent, sibling_b, "s2"),
    ]
    sibling_result = calculate_kinship(
        sibling_a.id,
        sibling_b.id,
        people_map(sibling_a, sibling_b, sib_parent),
        sib_links,
    )
    assert sibling_result.relationship == "hermano"
    assert sibling_result.degree == 2
    assert sibling_result.description == (
        "Hermana es hija de Padre; Padre es padre de Hermano"
    )

    # Uncle/aunt: A up, up, down to B.
    niece_person = make_person("Sobrino", gender=Gender.MALE)
    u_parent = make_person("Papá", gender=Gender.MALE)
    u_grandparent = make_person("Abuelo", gender=Gender.MALE)
    u_uncle = make_person("Tía", gender=Gender.FEMALE)
    u_links = [
        parent_link(u_grandparent, u_parent, "u1"),
        parent_link(u_parent, niece_person, "u2"),
        parent_link(u_grandparent, u_uncle, "u3"),
    ]
    u_persons = people_map(
        niece_person, u_parent, u_grandparent, u_uncle
    )
    uncle_result = calculate_kinship(
        niece_person.id, u_uncle.id, u_persons, u_links
    )
    assert uncle_result.relationship == "tía"
    assert uncle_result.degree == 3

    # Niece/nephew: A up, down, down to B.
    n_uncle = make_person("Tío", gender=Gender.MALE)
    n_grandparent = make_person("Abuela", gender=Gender.FEMALE)
    n_parent = make_person("Hermana", gender=Gender.FEMALE)
    n_niece = make_person("Sobrina", gender=Gender.FEMALE)
    n_links = [
        parent_link(n_grandparent, n_uncle, "n1"),
        parent_link(n_grandparent, n_parent, "n2"),
        parent_link(n_parent, n_niece, "n3"),
    ]
    n_persons = people_map(n_uncle, n_grandparent, n_parent, n_niece)
    niece_result = calculate_kinship(
        n_uncle.id, n_niece.id, n_persons, n_links
    )
    assert niece_result.relationship == "sobrina"
    assert niece_result.degree == 3

    # Cousin: A up, up, down, down to B.
    c_a = make_person("PrimoA", gender=Gender.MALE)
    c_parent = make_person("PadrePrimo", gender=Gender.MALE)
    c_grandparent = make_person("Abuelo", gender=Gender.MALE)
    c_uncle = make_person("TíoPrimo", gender=Gender.MALE)
    c_b = make_person("PrimaB", gender=Gender.FEMALE)
    c_links = [
        parent_link(c_parent, c_a, "c1"),
        parent_link(c_grandparent, c_parent, "c2"),
        parent_link(c_grandparent, c_uncle, "c3"),
        parent_link(c_uncle, c_b, "c4"),
    ]
    c_persons = people_map(c_a, c_parent, c_grandparent, c_uncle, c_b)
    cousin_result = calculate_kinship(c_a.id, c_b.id, c_persons, c_links)
    assert cousin_result.relationship == "prima"
    assert cousin_result.degree == 4

    # Partner.
    partner_a = make_person("Padre", gender=Gender.MALE)
    partner_b = make_person("Pareja", gender=Gender.FEMALE)
    partner_result = calculate_kinship(
        partner_a.id,
        partner_b.id,
        people_map(partner_a, partner_b),
        [partner_link(partner_a, partner_b, "lp")],
    )
    assert partner_result.relationship == "pareja"
    assert partner_result.description == "Padre es pareja de Pareja"

    # Partner + child falls back to a generic label with full description.
    partner_child = make_person("HijoPareja", gender=Gender.MALE)
    persons_with_child = people_map(partner_a, partner_b, partner_child)
    partner_child_links = [
        partner_link(partner_a, partner_b, "pc1"),
        parent_link(partner_b, partner_child, "pc2"),
    ]
    fallback = calculate_kinship(
        partner_a.id, partner_child.id, persons_with_child, partner_child_links
    )
    assert fallback.relationship == "familiar (2 pasos)"
    assert fallback.description == (
        "Padre es pareja de Pareja; Pareja es madre de HijoPareja"
    )

    # Direct [down, up] path is mapped to niece/nephew label per spec.
    a = make_person("A", gender=Gender.FEMALE)
    child = make_person("C", gender=Gender.FEMALE)
    b = make_person("B", gender=Gender.MALE)
    short_links = [parent_link(a, child, "s1"), parent_link(b, child, "s2")]
    down_up = calculate_kinship(a.id, b.id, people_map(a, child, b), short_links)
    assert down_up.relationship == "sobrino"


def test_description_is_truncated_to_300_characters() -> None:
    persons: list[Person] = []
    links: list[KinshipLink] = []
    for index in range(4):
        persons.append(make_person(f"Persona{index}-" + "x" * 50, gender=Gender.MALE))
    for index in range(3):
        links.append(parent_link(persons[index], persons[index + 1], f"l{index}"))
    result = calculate_kinship(
        persons[0].id,
        persons[3].id,
        people_map(*persons),
        links,
    )
    assert len(result.description) <= 300
    assert result.description.endswith("…")
    assert len(result.relationship) <= 120


def test_shortest_path_tie_breaking_is_deterministic_and_symmetric() -> None:
    ana = make_person("Ana", gender=Gender.FEMALE)
    beto = make_person("Beto", gender=Gender.MALE)
    carla = make_person("Carla", gender=Gender.FEMALE)
    dario = make_person("Darío", gender=Gender.MALE)
    persons = people_map(ana, beto, carla, dario)
    # Two equal-length paths Ana -> Beto -> Darío and Ana -> Carla -> Darío.
    links = [
        parent_link(ana, beto, "l1"),
        parent_link(beto, dario, "l2"),
        parent_link(ana, carla, "l3"),
        parent_link(carla, dario, "l4"),
    ]
    first = calculate_kinship(ana.id, dario.id, persons, links)
    second = calculate_kinship(ana.id, dario.id, persons, list(reversed(links)))
    assert first.path_person_ids == second.path_person_ids
    assert first.path_link_ids == second.path_link_ids
    reverse = calculate_kinship(dario.id, ana.id, persons, links)
    assert reverse.path_person_ids == list(reversed(first.path_person_ids))
    assert reverse.path_link_ids == list(reversed(first.path_link_ids))


def test_bfs_handles_long_chain_without_recursion() -> None:
    count = 5000
    persons: list[Person] = []
    links: list[KinshipLink] = []
    for index in range(count):
        persons.append(make_person(f"P{index}", gender=Gender.UNKNOWN))
    for index in range(count - 1):
        links.append(parent_link(persons[index], persons[index + 1], f"l{index}"))
    result = calculate_kinship(
        persons[0].id,
        persons[-1].id,
        people_map(*persons),
        links,
    )
    assert result.related is True
    assert result.degree == count - 1
    assert len(result.path_person_ids) == count
    assert result.path_link_ids[0] == "l0"
    assert result.path_link_ids[-1] == f"l{count - 2}"


@given(
    edge_data=st.lists(
        st.tuples(
            st.integers(min_value=0, max_value=4),
            st.integers(min_value=0, max_value=4),
            st.sampled_from(["parent_child", "partner"]),
        ),
        max_size=8,
    ),
    a_index=st.integers(min_value=0, max_value=4),
    b_index=st.integers(min_value=0, max_value=4),
)
@hypothesis_settings(max_examples=35, deadline=None)
def test_kinship_symmetry_properties(
    edge_data: list[tuple[int, int, str]],
    a_index: int,
    b_index: int,
) -> None:
    person_ids = [uuid4() for _ in range(5)]
    persons = {
        person_id: make_person(
            f"P{index}",
            person_id=person_id,
            gender=[Gender.MALE, Gender.FEMALE, Gender.UNKNOWN][index % 3],
        )
        for index, person_id in enumerate(person_ids)
    }
    links: list[KinshipLink] = []
    for index, (source, target, kind) in enumerate(edge_data):
        if source == target:
            continue
        links.append(
            KinshipLink(
                source_id=person_ids[source],
                target_id=person_ids[target],
                kind=kind,
                link_id=f"link-{index}",
            )
        )
    a = person_ids[a_index]
    b = person_ids[b_index]
    forward = calculate_kinship(a, b, persons, links)
    backward = calculate_kinship(b, a, persons, links)
    assert forward.related == backward.related
    assert forward.degree == backward.degree
    assert list(reversed(forward.path_person_ids)) == backward.path_person_ids
    assert list(reversed(forward.path_link_ids)) == backward.path_link_ids
    if not forward.related:
        assert forward.degree is None
        assert forward.path_person_ids == []
        assert forward.path_link_ids == []
    elif a != b:
        assert forward.degree is not None
        assert forward.degree >= 1
        assert len(forward.path_person_ids) == forward.degree + 1
        assert len(forward.path_link_ids) == forward.degree
        assert forward.path_person_ids[0] == a
        assert forward.path_person_ids[-1] == b
        assert len(forward.relationship) <= 120
        assert len(forward.description) <= 300
    else:
        assert forward.degree is None
        assert forward.relationship == "misma persona"
