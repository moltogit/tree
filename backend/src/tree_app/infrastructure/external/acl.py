"""Anti-corruption layer for external genealogy payloads.

External providers use wildly different field names, nesting and date formats.
This module normalizes those payloads into :class:`ExternalPersonCandidate`
without leaking provider quirks into the application layer. Unknown fields are
ignored and malformed entries are either rejected with
:class:`ExternalProviderError` (single-record mapping) or skipped with a warning
(search response mapping).
"""

from __future__ import annotations

import math
import re
import unicodedata
from collections.abc import Mapping
from typing import Any

import structlog

from tree_app.application.dto import ExternalPersonCandidate
from tree_app.application.ports.external_genealogy import ExternalProviderError
from tree_app.domain.resolution.normalization import normalize_name, phonetic_key
from tree_app.domain.value_objects.fuzzy_date import FuzzyDate
from tree_app.domain.value_objects.person_values import Gender

logger = structlog.get_logger(__name__)

DEFAULT_DISPLAY_NAME = "Sin nombre"

_ID_ALIASES = (
    "external_id",
    "externalid",
    "id",
    "person_id",
    "personid",
    "pid",
    "profile",
    "profile_id",
    "profileid",
    "fs_id",
    "fsid",
    "wikitree_id",
    "wikitreeid",
    "key",
    "gedcom_id",
    "gedcomid",
)

_NAME_ALIASES = (
    "display_name",
    "displayname",
    "full_name",
    "fullname",
    "name",
    "nombre",
    "nombre_completo",
    "fulltext",
    "full_text",
)

_GIVEN_NAME_ALIASES = (
    "given_name",
    "givenname",
    "first_name",
    "firstname",
    "given",
    "nombres",
    "nombres_pila",
)

_SURNAME_ALIASES = (
    "surname",
    "last_name",
    "lastname",
    "family_name",
    "familyname",
    "apellido",
    "apellidos",
)

_GENDER_ALIASES = ("gender", "sex", "genero", "sexo", "gender_code", "gendercode")

_BIRTH_DATE_ALIASES = (
    "birth_date",
    "birthdate",
    "birth",
    "born",
    "fecha_nacimiento",
    "fecha_de_nacimiento",
    "nacimiento",
)

_DEATH_DATE_ALIASES = (
    "death_date",
    "deathdate",
    "death",
    "died",
    "fecha_fallecimiento",
    "fecha_de_fallecimiento",
    "fallecimiento",
    "muerte",
)

_BIRTH_PLACE_ALIASES = (
    "birth_place",
    "birthplace",
    "birth_location",
    "birthlocation",
    "lugar_nacimiento",
    "lugar_de_nacimiento",
    "nacimiento_lugar",
)

_DEATH_PLACE_ALIASES = (
    "death_place",
    "deathplace",
    "death_location",
    "deathlocation",
    "lugar_fallecimiento",
    "lugar_de_fallecimiento",
    "fallecimiento_lugar",
)

_SOURCE_URL_ALIASES = (
    "source_url",
    "sourceurl",
    "url",
    "link",
    "href",
    "profile_url",
    "profileurl",
    "permalink",
    "page",
    "wiki_url",
)

_SCORE_ALIASES = (
    "score",
    "relevance",
    "rank",
    "confidence",
    "similarity",
    "match_score",
    "matchscore",
)

_SEARCH_COLLECTION_KEYS = (
    "results",
    "matches",
    "people",
    "persons",
    "items",
    "entries",
    "searchresults",
    "search_results",
)

_GENDER_VALUES = {
    "m": Gender.MALE,
    "male": Gender.MALE,
    "man": Gender.MALE,
    "hombre": Gender.MALE,
    "masculino": Gender.MALE,
    "varon": Gender.MALE,
    "f": Gender.FEMALE,
    "female": Gender.FEMALE,
    "woman": Gender.FEMALE,
    "mujer": Gender.FEMALE,
    "femenino": Gender.FEMALE,
    "femenina": Gender.FEMALE,
    "x": Gender.OTHER,
    "other": Gender.OTHER,
    "otro": Gender.OTHER,
    "otra": Gender.OTHER,
    "nonbinary": Gender.OTHER,
    "non_binary": Gender.OTHER,
    "no_binario": Gender.OTHER,
    "no_binaria": Gender.OTHER,
    "unknown": Gender.UNKNOWN,
    "desconocido": Gender.UNKNOWN,
    "desconocida": Gender.UNKNOWN,
    "u": Gender.UNKNOWN,
    "none": Gender.UNKNOWN,
    "null": Gender.UNKNOWN,
}

_QUALIFIER_PREFIXES = {
    "abt": "ABT",
    "about": "ABT",
    "approx": "ABT",
    "aproximada": "ABT",
    "aproximado": "ABT",
    "circa": "ABT",
    "ca": "ABT",
    "bef": "BEF",
    "before": "BEF",
    "antes": "BEF",
    "aft": "AFT",
    "after": "AFT",
    "despues": "AFT",
    "between": "BET",
}

_ISO_DATETIME_RE = re.compile(r"^(\d{4}-\d{1,2}-\d{1,2})(?:[T ].*)?$")


def _strip_accents(value: str) -> str:
    decomposed = unicodedata.normalize("NFD", value)
    return "".join(
        character
        for character in decomposed
        if unicodedata.category(character) != "Mn"
    )


def _normalize_key(key: object) -> str:
    stripped = _strip_accents(str(key)).strip().lower()
    for character in ("-", " ", "."):
        stripped = stripped.replace(character, "_")
    return stripped


def _key_map(raw: Mapping[str, Any]) -> dict[str, Any]:
    """Build a case/format-insensitive lookup map for a raw record."""
    result: dict[str, Any] = {}
    for key, value in raw.items():
        normalized = _normalize_key(key)
        result[normalized] = value
        compact = normalized.replace("_", "")
        result.setdefault(compact, value)
    return result


def _raw_get(mapping: Mapping[str, Any], *aliases: str) -> Any:
    for alias in aliases:
        if alias in mapping:
            return mapping[alias]
    return None


def _get(mapping: Mapping[str, Any], *aliases: str) -> Any:
    for alias in aliases:
        normalized = _normalize_key(alias)
        for candidate in (normalized, normalized.replace("_", "")):
            if candidate in mapping:
                value = mapping[candidate]
                if value is not None and value != "":
                    return value
    return None


def _primitive_string(value: object) -> str | None:
    if not isinstance(value, str):
        return None
    cleaned = " ".join(value.split())
    return cleaned or None


def _extract_external_id(keys: Mapping[str, Any]) -> str | None:
    value = _get(keys, *_ID_ALIASES)
    if isinstance(value, bool):
        return None
    if isinstance(value, str):
        cleaned = value.strip()
        return cleaned or None
    if isinstance(value, int):
        return str(value)
    return None


def _unwrap_record(raw: Mapping[str, Any]) -> Mapping[str, Any]:
    keys = _key_map(raw)
    if _extract_external_id(keys) is not None:
        return raw
    for container in ("person", "profile", "individual", "content", "record", "item"):
        nested = _raw_get(keys, container)
        if isinstance(nested, Mapping):
            return _unwrap_record(nested)
    gedcomx = _raw_get(keys, "gedcomx")
    if isinstance(gedcomx, Mapping):
        persons = _key_map(gedcomx).get("persons")
        if isinstance(persons, list) and persons and isinstance(persons[0], Mapping):
            return _unwrap_record(persons[0])
    return raw


def _extract_name_from_mapping(keys: Mapping[str, Any], *, depth: int = 0) -> str | None:
    direct = _get(keys, *_NAME_ALIASES)
    if isinstance(direct, str):
        cleaned = _primitive_string(direct)
        if cleaned is not None:
            return cleaned
    elif isinstance(direct, Mapping) and depth < 2:
        nested = _extract_name_from_mapping(_key_map(direct), depth=depth + 1)
        if nested is not None:
            return nested

    given = _primitive_string(_get(keys, *_GIVEN_NAME_ALIASES))
    surname = _primitive_string(_get(keys, *_SURNAME_ALIASES))
    if given is not None or surname is not None:
        joined = " ".join(part for part in (given, surname) if part is not None)
        if joined:
            return joined

    if depth < 2:
        names = _raw_get(keys, "names")
        if isinstance(names, list):
            for entry in names:
                if isinstance(entry, str):
                    cleaned = _primitive_string(entry)
                    if cleaned is not None:
                        return cleaned
                elif isinstance(entry, Mapping):
                    entry_keys = _key_map(entry)
                    nested = _extract_name_from_mapping(entry_keys, depth=depth + 1)
                    if nested is not None:
                        return nested
                    forms = _raw_get(entry_keys, "nameforms", "name_forms")
                    if isinstance(forms, list):
                        for form in forms:
                            if isinstance(form, Mapping):
                                form_keys = _key_map(form)
                                full = _primitive_string(
                                    _get(form_keys, "fulltext", "full_text", "name")
                                )
                                if full is not None:
                                    return full
        elif isinstance(names, Mapping):
            nested = _extract_name_from_mapping(_key_map(names), depth=depth + 1)
            if nested is not None:
                return nested
    return None


def _extract_display_name(keys: Mapping[str, Any]) -> str:
    name = _extract_name_from_mapping(keys)
    return name if name is not None else DEFAULT_DISPLAY_NAME


def normalize_external_gender(value: object) -> Gender:
    """Map provider gender codes onto the contract Gender enum."""
    if isinstance(value, Gender):
        return value
    if value is None or isinstance(value, bool):
        return Gender.UNKNOWN
    if isinstance(value, int):
        text = str(value)
    elif isinstance(value, str):
        text = value
    else:
        return Gender.UNKNOWN
    normalized = normalize_name(text).replace(" ", "_")
    if not normalized:
        return Gender.UNKNOWN
    return _GENDER_VALUES.get(normalized, Gender.UNKNOWN)


def _date_from_string(value: str) -> FuzzyDate | None:
    cleaned = " ".join(value.split())
    if not cleaned:
        return None
    match = _ISO_DATETIME_RE.fullmatch(cleaned)
    if match is not None:
        cleaned = match.group(1)
    try:
        return FuzzyDate.parse(cleaned)
    except Exception:
        return None


def _coerce_int(value: object) -> int | None:
    if isinstance(value, bool):
        return None
    if isinstance(value, int):
        return value
    if isinstance(value, str):
        text = value.strip()
        if text.isdigit():
            return int(text)
    return None


def _date_from_mapping(value: Mapping[str, Any]) -> FuzzyDate | None:
    keys = _key_map(value)
    for alias in (
        "raw",
        "date",
        "value",
        "original",
        "normalized",
        "formatted",
        "text",
        "iso",
    ):
        candidate = _get(keys, alias)
        if isinstance(candidate, str):
            parsed = _date_from_string(candidate)
            if parsed is not None:
                return parsed
        elif isinstance(candidate, Mapping):
            parsed = _date_from_mapping(candidate)
            if parsed is not None:
                return parsed

    year = _coerce_int(_get(keys, "year", "anio"))
    if year is None:
        return None
    month = _coerce_int(_get(keys, "month", "mes"))
    day = _coerce_int(_get(keys, "day", "dia"))
    if month is not None and not 1 <= month <= 12:
        return None
    if day is not None and not 1 <= day <= 31:
        return None
    if day is not None and month is None:
        return None

    start = f"{year:04d}"
    if month is not None:
        start += f"-{month:02d}"
        if day is not None:
            start += f"-{day:02d}"

    qualifier = _primitive_string(_get(keys, "qualifier", "prefix", "type"))
    if qualifier is not None:
        normalized_qualifier = normalize_name(qualifier)
        if normalized_qualifier in {"between", "bet"}:
            end_year = _coerce_int(_get(keys, "end_year", "endyear"))
            if end_year is not None:
                end = f"{end_year:04d}"
                end_month = _coerce_int(_get(keys, "end_month", "endmonth"))
                end_day = _coerce_int(_get(keys, "end_day", "endday"))
                if end_month is not None:
                    if not 1 <= end_month <= 12:
                        return None
                    end += f"-{end_month:02d}"
                    if end_day is not None:
                        if not 1 <= end_day <= 31:
                            return None
                        end += f"-{end_day:02d}"
                return _date_from_string(f"BET {start} AND {end}")
        prefix = _QUALIFIER_PREFIXES.get(normalized_qualifier)
        if prefix == "BET":
            prefix = None
        if prefix is not None:
            return _date_from_string(f"{prefix} {start}")
    return _date_from_string(start)


def normalize_external_date(value: object) -> FuzzyDate | None:
    """Convert strings, dates or component dicts into a domain FuzzyDate."""
    if value is None:
        return None
    if isinstance(value, FuzzyDate):
        return value
    if isinstance(value, str):
        return _date_from_string(value)
    if isinstance(value, Mapping):
        return _date_from_mapping(value)
    return None


def normalize_external_place(value: object) -> str | None:
    """Extract a clean place name from a string or nested object."""
    if isinstance(value, str):
        cleaned = " ".join(value.split())
        return cleaned or None
    if isinstance(value, Mapping):
        keys = _key_map(value)
        for alias in (
            "name",
            "place",
            "original",
            "full_name",
            "fullname",
            "display_name",
            "location",
            "city",
            "ciudad",
            "lugar",
        ):
            candidate = _get(keys, alias)
            nested = normalize_external_place(candidate)
            if nested is not None:
                return nested
    return None


def _extract_date(
    keys: Mapping[str, Any], aliases: tuple[str, ...]
) -> FuzzyDate | None:
    for alias in aliases:
        value = _get(keys, alias)
        if value is None:
            continue
        parsed = normalize_external_date(value)
        if parsed is not None:
            return parsed
    return None


def _extract_place(
    keys: Mapping[str, Any],
    *,
    direct_aliases: tuple[str, ...],
    event_aliases: tuple[str, ...],
) -> str | None:
    for alias in direct_aliases:
        place = normalize_external_place(_get(keys, alias))
        if place is not None:
            return place
    for alias in event_aliases:
        event = _raw_get(keys, alias, alias.replace("_", ""))
        if isinstance(event, Mapping):
            event_keys = _key_map(event)
            for place_alias in (
                "place",
                "location",
                "lugar",
                "place_name",
                "placename",
                "city",
                "ciudad",
            ):
                place = normalize_external_place(_get(event_keys, place_alias))
                if place is not None:
                    return place
    return None


def _coerce_score(value: object) -> float | None:
    if isinstance(value, bool):
        return None
    numeric: float | None = None
    if isinstance(value, int | float):
        numeric = float(value)
    elif isinstance(value, str):
        try:
            numeric = float(value.strip())
        except ValueError:
            return None
    if numeric is None or not math.isfinite(numeric):
        return None
    return min(1.0, max(0.0, numeric))


def _token_match(
    query_token: str, query_phonetic: str, name_token: str, name_phonetic: str
) -> float:
    if query_token == name_token:
        return 1.0
    if query_phonetic and query_phonetic == name_phonetic:
        return 0.8
    if len(query_token) >= 2 and (
        query_token in name_token or name_token in query_token
    ):
        return 0.55
    if len(query_phonetic) >= 2 and (
        query_phonetic in name_phonetic or name_phonetic in query_phonetic
    ):
        return 0.45
    return 0.0


def calculate_name_similarity(query: str | None, display_name: str) -> float:
    """Deterministic relevance score in [0, 1] for a free-text name query."""
    if query is None:
        return 0.0
    query_norm = normalize_name(query)
    name_norm = normalize_name(display_name)
    if not query_norm or not name_norm:
        return 0.0
    if query_norm == name_norm:
        return 1.0

    query_tokens = query_norm.split()
    name_tokens = name_norm.split()
    query_phonetics = [phonetic_key(token) for token in query_tokens]
    name_phonetics = [phonetic_key(token) for token in name_tokens]

    query_scores = [
        max(
            _token_match(qt, qp, nt, np)
            for nt, np in zip(name_tokens, name_phonetics, strict=True)
        )
        for qt, qp in zip(query_tokens, query_phonetics, strict=True)
    ]
    name_scores = [
        max(
            _token_match(qt, qp, nt, np)
            for qt, qp in zip(query_tokens, query_phonetics, strict=True)
        )
        for nt, np in zip(name_tokens, name_phonetics, strict=True)
    ]
    query_coverage = sum(query_scores) / len(query_tokens)
    name_coverage = sum(name_scores) / len(name_tokens)
    score = 0.65 * query_coverage + 0.35 * name_coverage
    if query_norm in name_norm:
        score = max(score, 0.75)
    elif name_norm in query_norm:
        score = max(score, 0.65)
    return round(min(1.0, max(0.0, score)), 4)


def normalize_external_payload(
    provider: str,
    raw: object,
    *,
    query: str | None = None,
) -> ExternalPersonCandidate:
    """Normalize one raw provider record into an ExternalPersonCandidate."""
    if not isinstance(raw, Mapping):
        raise ExternalProviderError(
            "External record must be a mapping",
            code="malformed_external_payload",
            status=502,
        )
    record = _unwrap_record(raw)
    keys = _key_map(record)
    external_id = _extract_external_id(keys)
    if external_id is None:
        raise ExternalProviderError(
            "External record is missing an external id",
            code="malformed_external_payload",
            status=502,
        )
    display_name = _extract_display_name(keys)
    provider_name = provider.strip().lower() or "external"
    birth_date = _extract_date(keys, _BIRTH_DATE_ALIASES)
    death_date = _extract_date(keys, _DEATH_DATE_ALIASES)
    birth_place = _extract_place(
        keys,
        direct_aliases=_BIRTH_PLACE_ALIASES,
        event_aliases=("birth", "birth_event", "birthevent", "nacimiento"),
    )
    death_place = _extract_place(
        keys,
        direct_aliases=_DEATH_PLACE_ALIASES,
        event_aliases=("death", "death_event", "deathevent", "fallecimiento"),
    )
    score = _coerce_score(_get(keys, *_SCORE_ALIASES))
    if score is None:
        score = calculate_name_similarity(query, display_name)
    source_url = _primitive_string(_get(keys, *_SOURCE_URL_ALIASES))
    gender = normalize_external_gender(_get(keys, *_GENDER_ALIASES))
    return ExternalPersonCandidate(
        external_id=external_id,
        provider=provider_name,
        display_name=display_name,
        gender=gender,
        birth_date=birth_date,
        death_date=death_date,
        birth_place=birth_place,
        death_place=death_place,
        score=score,
        source_url=source_url,
    )


def _extract_records(payload: object) -> list[object]:
    if isinstance(payload, list):
        records: list[object] = []
        for item in payload:
            if isinstance(item, Mapping):
                keys = _key_map(item)
                nested_list: list[object] | None = None
                for key in _SEARCH_COLLECTION_KEYS:
                    candidate = _raw_get(keys, key)
                    if isinstance(candidate, list):
                        nested_list = candidate
                        break
                if nested_list is not None:
                    records.extend(_extract_records(nested_list))
                else:
                    records.append(item)
            else:
                records.append(item)
        return records
    if isinstance(payload, Mapping):
        keys = _key_map(payload)
        for key in _SEARCH_COLLECTION_KEYS:
            candidate = _raw_get(keys, key)
            if isinstance(candidate, list):
                return _extract_records(candidate)
        gedcomx = _raw_get(keys, "gedcomx")
        if isinstance(gedcomx, Mapping):
            return _extract_records(gedcomx)
        return [payload]
    return []


def normalize_external_search_results(
    provider: str,
    payload: object,
    *,
    query: str | None = None,
    limit: int | None = None,
) -> list[ExternalPersonCandidate]:
    """Map a raw search response, discarding malformed records with a warning."""
    candidates: list[ExternalPersonCandidate] = []
    for raw in _extract_records(payload):
        try:
            candidate = normalize_external_payload(provider, raw, query=query)
        except ExternalProviderError as exc:
            logger.warning(
                "external_record_skipped",
                provider=provider,
                code=exc.code,
                reason=exc.message,
            )
            continue
        candidates.append(candidate)
        if limit is not None and limit > 0 and len(candidates) >= limit:
            break
    if limit is not None and limit <= 0:
        return []
    return candidates


__all__ = [
    "DEFAULT_DISPLAY_NAME",
    "calculate_name_similarity",
    "normalize_external_date",
    "normalize_external_gender",
    "normalize_external_payload",
    "normalize_external_place",
    "normalize_external_search_results",
]
