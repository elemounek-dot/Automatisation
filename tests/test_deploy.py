"""Tests d'intégration du déploiement sur le lab jumeau (sans équipement)."""

from __future__ import annotations

from pathlib import Path

import pytest

from src.deploy import Deployer
from src.simulate import SimulatedDriver, SimulatedLab
from src.verify import Verifier

PROJECT_ROOT = Path(__file__).resolve().parents[1]
CONFIG_DIR = PROJECT_ROOT / "configs"


@pytest.fixture
def driver() -> SimulatedDriver:
    return SimulatedDriver(lab=SimulatedLab.default())


def test_full_pipeline_backup_migration_and_verification(
    real_inventory, driver, tmp_path
) -> None:
    deployer = Deployer(
        driver,
        config_dir=CONFIG_DIR,
        backup_root=tmp_path / "backups",
    )
    report = deployer.run(real_inventory.devices)

    assert report.success, [o.message for o in report.failed]
    assert len(report.ok) == 6
    for outcome in report.ok:
        assert outcome.backup_path is not None
        assert Path(outcome.backup_path).is_file()
        assert outcome.commands_count > 0
        assert driver.lab.get(outcome.name).saved is True

    # OSPF a bien été retiré et EIGRP configuré sur les deux routeurs.
    for router in driver.lab.routers():
        assert router.ospf_ids == []
        assert router.eigrp_as == 100
    assert driver.lab.eigrp_converged()

    verification = Verifier(driver, real_inventory).run(real_inventory.devices)
    assert verification.success, [
        (d.name, [c.name for c in d.failed_checks]) for d in verification.devices
    ]
    assert verification.total_checks >= 40
    assert verification.failed_checks == 0


def test_one_unreachable_device_does_not_stop_the_others(
    real_inventory, tmp_path
) -> None:
    driver = SimulatedDriver(fail_names=["SW3-ACC"])
    deployer = Deployer(
        driver,
        config_dir=CONFIG_DIR,
        backup_root=tmp_path / "backups",
    )
    report = deployer.run(real_inventory.devices)

    assert not report.success
    assert [o.name for o in report.failed] == ["SW3-ACC"]
    assert report.failed[0].stage == "connexion"
    assert len(report.ok) == 5


def test_identity_mismatch_aborts_only_that_device(real_inventory, tmp_path) -> None:
    lab = SimulatedLab.default()
    lab.devices["SW3-ACC"].hostname = "SW1-CORE"  # mauvais câblage simulé
    driver = SimulatedDriver(lab=lab)
    deployer = Deployer(
        driver,
        config_dir=CONFIG_DIR,
        backup_root=tmp_path / "backups",
    )
    report = deployer.run(real_inventory.devices)

    failed = {o.name: o for o in report.failed}
    assert set(failed) == {"SW3-ACC"}
    assert "Identité incohérente" in failed["SW3-ACC"].message
    assert len(report.ok) == 5


def test_missing_config_file_fails_cleanly(real_inventory, driver, tmp_path) -> None:
    deployer = Deployer(
        driver,
        config_dir=tmp_path / "absent",
        backup_root=tmp_path / "backups",
    )
    report = deployer.run(real_inventory.devices[:1])

    assert not report.success
    assert report.failed[0].stage == "lecture de la configuration"
    assert "Fichier de configuration absent" in report.failed[0].message


def test_dry_run_never_connects(real_inventory, tmp_path) -> None:
    deployer = Deployer(
        None,
        config_dir=CONFIG_DIR,
        backup_root=tmp_path / "backups",
        dry_run=True,
    )
    report = deployer.run(real_inventory.devices)

    assert report.success
    assert all(outcome.commands_count > 0 for outcome in report.outcomes)
    assert all(outcome.backup_path is None for outcome in report.outcomes)
    assert not (tmp_path / "backups").exists()


def test_verifier_detects_portfast_on_a_trunk(real_inventory, driver, tmp_path) -> None:
    deployer = Deployer(
        driver,
        config_dir=CONFIG_DIR,
        backup_root=tmp_path / "backups",
    )
    deployer.run(real_inventory.devices)

    trunk = driver.lab.get("SW1-CORE").interfaces["GigabitEthernet1/0"]
    trunk.portfast = True  # erreur volontaire

    verification = Verifier(driver, real_inventory).run(real_inventory.devices)
    sw1 = next(d for d in verification.devices if d.name == "SW1-CORE")
    failed_names = [check.name for check in sw1.failed_checks]
    assert "portfast absent des trunks" in failed_names
    assert "trunk GigabitEthernet1/0" in failed_names
