"""Unit tests for the external provider registry and factory."""

from __future__ import annotations

import httpx
import pytest

from tree_app.domain.errors import ValidationError
from tree_app.infrastructure.config import Settings
from tree_app.infrastructure.external.familysearch import FamilySearchProvider
from tree_app.infrastructure.external.registry import (
    ExternalProviderRegistry,
    build_default_external_providers,
    build_external_provider,
)
from tree_app.infrastructure.external.sandbox import SandboxExternalProvider
from tree_app.infrastructure.external.wikitree import WikiTreeProvider


async def test_build_external_provider_known_and_unknown() -> None:
    assert isinstance(build_external_provider("sandbox"), SandboxExternalProvider)
    assert isinstance(
        build_external_provider("  SANDBOX  "), SandboxExternalProvider
    )
    assert isinstance(build_external_provider("familysearch"), FamilySearchProvider)
    assert isinstance(build_external_provider("wikitree"), WikiTreeProvider)

    settings = Settings(
        _env_file=None,
        familysearch_base_url="https://fs.test",
        familysearch_api_key="fs-key",
        wikitree_base_url="https://wt.test",
        wikitree_api_key="wt-key",
    )
    async with httpx.AsyncClient() as client:
        fs = build_external_provider("familysearch", settings=settings, client=client)
        wt = build_external_provider("wikitree", settings=settings, client=client)
    assert isinstance(fs, FamilySearchProvider)
    assert isinstance(wt, WikiTreeProvider)

    with pytest.raises(ValidationError) as exc_info:
        build_external_provider("unknown")
    assert exc_info.value.code == "unsupported_provider"


def test_build_default_providers_registers_real_ones_only_when_configured() -> None:
    default = build_default_external_providers(Settings(_env_file=None))
    assert set(default) == {"sandbox"}
    assert isinstance(default["sandbox"], SandboxExternalProvider)

    only_fs = build_default_external_providers(
        Settings(_env_file=None, familysearch_api_key="fs-key")
    )
    assert set(only_fs) == {"sandbox", "familysearch"}
    assert isinstance(only_fs["familysearch"], FamilySearchProvider)

    only_wt = build_default_external_providers(
        Settings(_env_file=None, wikitree_api_key="wt-key")
    )
    assert set(only_wt) == {"sandbox", "wikitree"}
    assert isinstance(only_wt["wikitree"], WikiTreeProvider)

    both = build_default_external_providers(
        Settings(
            _env_file=None,
            familysearch_api_key="fs-key",
            wikitree_api_key="wt-key",
        )
    )
    assert set(both) == {"sandbox", "familysearch", "wikitree"}


def test_registry_register_get_resolve_and_errors() -> None:
    sandbox = SandboxExternalProvider()
    registry = ExternalProviderRegistry({" Sandbox ": sandbox})
    assert registry.get("sandbox") is sandbox
    assert registry.get("  SANDBOX ") is sandbox
    assert registry.get("missing") is None
    assert registry.resolve("sandbox") is sandbox
    assert registry.providers == {"sandbox": sandbox}

    copied = registry.providers
    assert isinstance(copied, dict)
    copied["mutated"] = sandbox
    assert registry.get("mutated") is None

    with pytest.raises(ValidationError) as exc_info:
        registry.resolve("unknown")
    assert exc_info.value.code == "unsupported_provider"

    with pytest.raises(ValidationError) as exc_info:
        registry.register("   ", sandbox)
    assert exc_info.value.code == "unsupported_provider"

    other = SandboxExternalProvider()
    registry.register("Other", other)
    assert registry.get("other") is other


def test_registry_from_settings() -> None:
    settings = Settings(_env_file=None, wikitree_api_key="wt-key")
    registry = ExternalProviderRegistry.from_settings(settings)
    assert set(registry.providers) == {"sandbox", "wikitree"}
