"""Domain-only test configuration.

The repository-wide coverage gate (85% over the whole package) is only
meaningful for the full test suite. When pytest is invoked exclusively for
tests/unit/domain, keep coverage reporting but do not fail on the global
threshold because application/infrastructure modules are not exercised.
"""

from __future__ import annotations

from collections.abc import Sequence

import pytest


def pytest_collection_modifyitems(
    config: pytest.Config, items: list[pytest.Item]
) -> None:
    args: Sequence[str] = config.invocation_params.args
    test_args = [arg for arg in args if not str(arg).startswith("-")]
    if test_args and all("tests/unit/domain" in str(arg) for arg in test_args):
        cov_plugin = config.pluginmanager.getplugin("_cov")
        options = getattr(cov_plugin, "options", None)
        if options is not None and hasattr(options, "cov_fail_under"):
            options.cov_fail_under = 0
