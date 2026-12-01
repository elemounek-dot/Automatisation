"""Fixtures partagées des tests."""

from __future__ import annotations

import sys
from pathlib import Path

import pytest

PROJECT_ROOT = Path(__file__).resolve().parents[1]
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

from src.inventory import load_inventory  # noqa: E402


@pytest.fixture
def inventory_env(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("NET_USERNAME", "admin")
    monkeypatch.setenv("NET_PASSWORD", "Str0ngP@ss")
    monkeypatch.setenv("NET_SECRET", "Str0ngP@ss")


@pytest.fixture
def real_inventory(inventory_env: None):
    return load_inventory(PROJECT_ROOT / "inventory.yaml")
