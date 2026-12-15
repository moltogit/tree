from collections.abc import Iterator

import pytest

from tree_app.infrastructure.config import clear_settings_cache


@pytest.fixture(autouse=True)
def _reset_settings_cache() -> Iterator[None]:
    clear_settings_cache()
    yield
    clear_settings_cache()
