"""Identifiers and configuration."""

from __future__ import annotations

from pathlib import Path

import pytest

from factory.core.config import FactorySettings
from factory.core.exceptions import FactoryError, InvalidProjectId
from factory.core.identifiers import validate_project_id


@pytest.mark.parametrize("value", ["crm-platform", "ab", "a1", "x" * 50])
def test_accepts_usable_ids(value: str) -> None:
    assert validate_project_id(value) == value


@pytest.mark.parametrize(
    "value",
    [
        "a",  # too short
        "Uppercase",
        "with space",
        "with.dot",
        "with/slash",
        "../escape",
        "-leading",
        "trailing-",
        "",
        "x" * 51,
    ],
)
def test_rejects_unusable_ids(value: str) -> None:
    with pytest.raises(InvalidProjectId):
        validate_project_id(value)


def test_settings_resolve_paths_under_the_root(factory_root: Path) -> None:
    settings = FactorySettings.from_root(factory_root)

    assert settings.paths.projects == factory_root / "projects"
    assert settings.paths.registry == factory_root / "registry.yaml"
    assert settings.default_template == "fullstack"
    assert settings.runtime.adapter == "mock"
    assert settings.governance.allow_direct_factory_writes is False


def test_a_missing_config_is_an_operator_error(tmp_path: Path) -> None:
    with pytest.raises(FactoryError, match="factory.yaml"):
        FactorySettings.from_root(tmp_path)
