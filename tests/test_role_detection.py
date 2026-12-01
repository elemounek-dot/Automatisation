"""Tests de la détection de rôle à partir du hostname (fonction pure)."""

from __future__ import annotations

import pytest

from src.utils import HostnameError, clean_prompt, detect_role, parse_hostname


@pytest.mark.parametrize(
    ("hostname", "role"),
    [
        ("R1-DKR", "router"),
        ("R2-ABJ", "router"),
        ("r3-ths", "router"),
        ("SW1-CORE", "switch_core"),
        ("SW2-CORE", "switch_core"),
        ("SW3-ACC", "switch_access"),
        ("SW4-ACC", "switch_access"),
        ("SW5-ACC", "switch_access"),
        ("SW9", "switch"),
        ("SW1-CORE.lab.baobab.local", "switch_core"),
    ],
)
def test_detect_role_from_hostname(hostname: str, role: str) -> None:
    assert detect_role(hostname) == role


def test_detect_role_from_raw_cisco_prompt() -> None:
    assert detect_role("R1-DKR#") == "router"
    assert detect_role("SW1-CORE(config-if)#") == "switch_core"
    assert detect_role("  sw4-acc>  ") == "switch_access"


def test_parse_hostname_exposes_site_and_index() -> None:
    info = parse_hostname("SW3-ACC")
    assert info.prefix == "SW"
    assert info.index == 3
    assert info.site == ""
    assert info.function == "ACC"
    assert info.is_switch is True
    assert info.is_router is False

    router = parse_hostname("R2-ABJ")
    assert router.site == "ABJ"
    assert router.function is None
    assert router.is_router is True


def test_unknown_function_is_rejected() -> None:
    with pytest.raises(HostnameError, match="Fonction"):
        detect_role("SW1-FOO")


@pytest.mark.parametrize("hostname", ["PC1", "R1", "routeur-dakar", "", "R1-"])
def test_invalid_hostname_raises(hostname: str) -> None:
    with pytest.raises(HostnameError):
        detect_role(hostname)


def test_clean_prompt_strips_mode_and_domain() -> None:
    assert clean_prompt("R1-DKR(config)#") == "R1-DKR"
    assert clean_prompt("SW2-CORE.lab.local>") == "SW2-CORE"
    assert clean_prompt("r1-dkr#") == "R1-DKR"
