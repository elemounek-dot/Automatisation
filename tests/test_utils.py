"""Tests des fonctions utilitaires pures."""

from __future__ import annotations

import os

from src.net import discover_ospf_processes, prepare_restore_commands
from src.utils import load_dotenv, mask_secret, prepare_commands


def test_prepare_commands_ignores_comments_and_blank_lines() -> None:
    text = (
        "\ufeff# commentaire outil\r\n"
        "!\r\n"
        "interface Gi0/1\r\n"
        " description test\r\n"
        "\r\n"
        "!"
    )
    assert prepare_commands(text) == [
        "interface Gi0/1",
        " description test",
    ]


def test_prepare_commands_keeps_indentation() -> None:
    commands = prepare_commands("router eigrp 100\n network 10.0.0.0 0.0.0.255\n")
    assert commands[-1].startswith(" network")


def test_load_dotenv_does_not_override_existing_env(tmp_path, monkeypatch) -> None:
    path = tmp_path / ".env"
    path.write_text(
        "NET_USERNAME=depuis_fichier\nNET_PASSWORD='secret'\n", encoding="utf-8"
    )
    monkeypatch.setenv("NET_USERNAME", "depuis_env")
    monkeypatch.delenv("NET_PASSWORD", raising=False)

    loaded = load_dotenv(path)

    assert loaded["NET_PASSWORD"] == "secret"
    assert os.environ["NET_PASSWORD"] == "secret"
    assert os.environ["NET_USERNAME"] == "depuis_env"


def test_mask_secret() -> None:
    assert mask_secret("abc") == "***"
    assert mask_secret(None) == "(vide)"


def test_discover_ospf_processes() -> None:
    config = (
        "hostname R1-DKR\n"
        "!\n"
        "router ospf 1\n"
        " network 10.0.0.0 0.255.255.255 area 0\n"
        "!\n"
        "router ospf 42\n"
        "!\n"
    )
    assert discover_ospf_processes(config) == [1, 42]
    assert discover_ospf_processes("hostname R2-ABJ\n") == []


def test_prepare_restore_commands_filters_generated_lines() -> None:
    config = (
        "Building configuration...\n"
        "\n"
        "Current configuration : 1234 bytes\n"
        "!\n"
        "version 15.2\n"
        "boot-start-marker\n"
        "boot-end-marker\n"
        "hostname R1-DKR\n"
        "interface GigabitEthernet0/1\n"
        " ip address 192.168.20.1 255.255.255.0\n"
        "end\n"
    )
    commands = prepare_restore_commands(config)
    assert "hostname R1-DKR" in commands
    assert " ip address 192.168.20.1 255.255.255.0" in commands
    assert all("Building configuration" not in command for command in commands)
    assert all(not command.strip().startswith("version ") for command in commands)
    assert "end" not in [command.strip() for command in commands]
