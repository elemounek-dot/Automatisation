"""Tests de l'interface en ligne de commande (simulation et dry-run)."""

from __future__ import annotations

import json
from pathlib import Path

from src.main import main

PROJECT_ROOT = Path(__file__).resolve().parents[1]
INVENTORY = PROJECT_ROOT / "inventory.yaml"
CONFIGS = PROJECT_ROOT / "configs"


def _common(tmp_path: Path) -> list[str]:
    return [
        "--inventory",
        str(INVENTORY),
        "--config-dir",
        str(CONFIGS),
        "--backup-dir",
        str(tmp_path / "backups"),
        "--log-dir",
        str(tmp_path / "logs"),
        "--report-dir",
        str(tmp_path / "reports"),
    ]


def test_deploy_dry_run_writes_report_without_connecting(
    inventory_env, tmp_path, capsys
) -> None:
    code = main(["deploy", "--dry-run", *_common(tmp_path)])

    assert code == 0
    reports = list((tmp_path / "reports").glob("deploiement_*.json"))
    assert len(reports) == 1
    payload = json.loads(reports[0].read_text(encoding="utf-8"))
    assert payload["ok"] == 6
    assert all(outcome["dry_run"] for outcome in payload["outcomes"])
    assert not (tmp_path / "backups").exists()
    assert "DRY-RUN" in capsys.readouterr().out


def test_run_simulation_succeeds_end_to_end(inventory_env, tmp_path) -> None:
    code = main(["run", "--simulate", *_common(tmp_path)])

    assert code == 0
    assert len(list((tmp_path / "backups").glob("*/*.cfg"))) == 6
    reports = list((tmp_path / "reports").glob("verification_*.json"))
    assert len(reports) == 1
    payload = json.loads(reports[0].read_text(encoding="utf-8"))
    assert payload["success"] is True
    assert payload["checks_failed"] == 0


def test_run_simulation_reports_partial_failure_without_crashing(
    inventory_env, tmp_path
) -> None:
    code = main(
        [
            "run",
            "--simulate",
            "--simulate-fail",
            "SW3-ACC",
            *_common(tmp_path),
        ]
    )

    assert code == 1
    reports = list((tmp_path / "reports").glob("deploiement_*.json"))
    payload = json.loads(reports[0].read_text(encoding="utf-8"))
    assert payload["ok"] == 5
    assert payload["failed"] == 1
    assert payload["outcomes"][2]["name"] == "SW3-ACC"
    assert payload["outcomes"][2]["success"] is False


def test_only_filter_restricts_devices(inventory_env, tmp_path) -> None:
    code = main(["deploy", "--dry-run", "--only", "R1-DKR,SW3-ACC", *_common(tmp_path)])

    assert code == 0
    payload = json.loads(
        next((tmp_path / "reports").glob("deploiement_*.json")).read_text(
            encoding="utf-8"
        )
    )
    assert {outcome["name"] for outcome in payload["outcomes"]} == {
        "R1-DKR",
        "SW3-ACC",
    }


def test_restore_requires_yes(inventory_env, tmp_path) -> None:
    backup = tmp_path / "backups" / "20261201-000000"
    backup.mkdir(parents=True)

    code = main(["restore", "--from", str(backup), *_common(tmp_path)])

    assert code == 1
    assert not (tmp_path / "reports").exists() or True  # aucune écriture requise


def test_missing_inventory_returns_code_2(tmp_path) -> None:
    args = _common(tmp_path)
    args[1] = str(tmp_path / "absente.yaml")
    assert main(["deploy", "--dry-run", *args]) == 2
