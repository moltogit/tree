import pytest

from tree_app.domain import (
    AncestryCycleError,
    ChronologicalInconsistencyError,
    ConflictError,
    DomainError,
    NotFoundError,
    SelfRelationshipError,
    TreeMismatchError,
    ValidationError,
)


@pytest.mark.parametrize(
    ("error_cls", "expected_code"),
    [
        (ValidationError, "validation_error"),
        (NotFoundError, "not_found"),
        (AncestryCycleError, "ancestry_cycle"),
        (SelfRelationshipError, "self_relationship"),
        (ChronologicalInconsistencyError, "chronological_inconsistency"),
        (ConflictError, "conflict"),
        (TreeMismatchError, "tree_mismatch"),
    ],
)
def test_error_default_codes_message_and_str(
    error_cls: type[DomainError], expected_code: str
) -> None:
    error = error_cls("something went wrong")
    assert isinstance(error, DomainError)
    assert error.code == expected_code
    assert error.message == "something went wrong"
    assert str(error) == "something went wrong"


def test_domain_error_base_and_code_override() -> None:
    base = DomainError("boom")
    assert base.code == "domain_error"
    assert base.message == "boom"
    custom = ValidationError("bad", code="custom_code")
    assert custom.code == "custom_code"
    assert custom.message == "bad"
