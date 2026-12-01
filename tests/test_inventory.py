"""Tests de chargement et de validation de l'inventaire YAML."""

from __future__ import annotations

from pathlib import Path

import pytest

from src.inventory import InventoryError, load_inventory

CONFTEXT_ROOT = Path(__file__).resolve().parents[1]


def _write(tmp_path: Path, content: str) -> Path:
    path = tmp_path / "inventory.yaml"
    path.write_text(content, encoding="utf-8")
    return path


BASE = """
defaults:
  port: 22
credentials:
  username_env: NET_USERNAME
  password_env: NET_PASSWORD
  secret_env: NET_SECRET
sites:
  DKR: {vlan: 10}
devices:
  - name: R1-DKR
    host: 192.168.10.1
    site: DKR
    expected_role: router
"""


def test_real_inventory_is_valid(real_inventory) -> None:
    assert len(real_inventory.devices) == 6
    assert {device.name for device in real_inventory.devices} == {
        "R1-DKR",
        "R2-ABJ",
        "SW1-CORE",
        "SW2-CORE",
        "SW3-ACC",
        "SW4-ACC",
    }
    assert real_inventory.checks["eigrp"]["as"] == 100
    assert all(device.password == "Str0ngP@ss" for device in real_inventory.devices)
    assert all(device.netmiko_params().get("device_type") is None for device in real_inventory.devices)


def test_missing_credentials_raise(tmp_path, monkeypatch) -> None:
    monkeypatch.delenv("NET_PASSWORD", raising=False)
    path = _write(tmp_path, BASE)
    with pytest.raises(InventoryError, match="NET_PASSWORD"):
        load_inventory(path)


def test_plaintext_password_in_yaml_is_rejected(tmp_path, inventory_env) -> None:
    content = BASE.replace(
        "    expected_role: router",
        "    expected_role: router\n    password: secret-en-clair",
    )
    path = _write(tmp_path, content)
    with pytest.raises(InventoryError, match="identifiant en clair"):
        load_inventory(path)


def test_duplicate_host_is_rejected(tmp_path, inventory_env) -> None:
    content = BASE + """
  - name: R2-ABJ
    host: 192.168.10.1
    site: DKR
    expected_role: router
"""
    path = _write(tmp_path, content)
    with pytest.raises(InventoryError, match="dupliquée"):
        load_inventory(path)


def test_invalid_ip_is_rejected(tmp_path, inventory_env) -> None:
    content = BASE.replace("192.168.10.1", "192.168.10.999")
    path = _write(tmp_path, content)
    with pytest.raises(InventoryError, match="IP invalide"):
        load_inventory(path)


def test_unknown_expected_role_is_rejected(tmp_path, inventory_env) -> None:
    content = BASE.replace("expected_role: router", "expected_role: firewall")
    path = _write(tmp_path, content)
    with pytest.raises(InventoryError, match="expected_role"):
        load_inventory(path)


def test_missing_devices_is_rejected(tmp_path, inventory_env) -> None:
    path = _write(tmp_path, "devices: []\n")
    with pytest.raises(InventoryError, match="devices"):
        load_inventory(path)


def test_select_filters_by_name_site_and_role(real_inventory) -> None:
    assert [d.name for d in real_inventory.select(["DKR"])] == [
        "R1-DKR",
        "SW1-CORE",
        "SW3-ACC",
    ]
    assert [d.name for d in real_inventory.select(["router"])] == ["R1-DKR", "R2-ABJ"]
    assert [d.name for d in real_inventory.select(["SW3,SW4"])] == ["SW3-ACC", "SW4-ACC"]
    assert len(real_inventory.select([])) == 6


def test_inventory_is_generic_for_a_third_site(tmp_path, inventory_env) -> None:
    content = BASE + """
  - name: SW1-CORE
    host: 192.168.10.11
    site: DKR
    expected_role: switch_core
  - name: R3-THS
    host: 192.168.10.3
    site: THS
    expected_role: router
  - name: SW5-ACC
    host: 192.168.10.15
    site: THS
    expected_role: switch_access
"""
    inventory = load_inventory(_write(tmp_path, content))
    assert len(inventory.devices) == 4
    assert [device.name for device in inventory.select(["THS"])] == ["R3-THS", "SW5-ACC"]
