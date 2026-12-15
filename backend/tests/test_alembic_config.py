"""Alembic environment smoke checks (no database required)."""

import importlib.util
from pathlib import Path
from types import ModuleType

from alembic.config import Config


def _backend_root() -> Path:
    return Path(__file__).resolve().parents[1]


def test_alembic_ini_points_to_versions_directory() -> None:
    config = Config(_backend_root() / "alembic.ini")

    script_location = config.get_main_option("script_location")
    assert script_location == "alembic"
    versions_dir = _backend_root() / str(script_location) / "versions"
    assert versions_dir.is_dir()
    assert (versions_dir / ".gitkeep").is_file()
    assert (_backend_root() / "alembic" / "script.py.mako").is_file()


def test_env_module_imports_without_database_or_versions() -> None:
    env_path = _backend_root() / "alembic" / "env.py"
    spec = importlib.util.spec_from_file_location("tree_test_alembic_env", env_path)
    assert spec is not None
    assert spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)

    assert isinstance(module, ModuleType)
    assert module.config is None
    assert module.target_metadata is None
    assert callable(module.run_migrations_offline)
    assert callable(module.run_migrations_online)
    assert callable(module.do_run_migrations)
