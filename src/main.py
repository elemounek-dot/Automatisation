"""Interface en ligne de commande du projet DevNet Campus.

Exemples :
    python -m src.main run --simulate
    python -m src.main deploy --dry-run
    python -m src.main run --only R1-DKR,SW3-ACC
    python -m src.main verify
    python -m src.main restore --from backups/20261201-101500 --yes
"""

from __future__ import annotations

import argparse
import logging
import sys
from pathlib import Path

from .deploy import Deployer, restore_device
from .inventory import InventoryError, load_inventory
from .logging_setup import setup_logging
from .net import (
    NetmikoDriver,
    backup_running_config,
    get_device_hostname,
    get_running_config,
)
from .simulate import SimulatedDriver
from .utils import load_dotenv, project_root, run_id
from .verify import Verifier

__all__ = ["main", "build_parser"]

log = logging.getLogger("devnet.main")

PROJECT_ROOT = project_root()


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="devnet-campus",
        description=(
            "Automatisation du réseau campus Groupe-ISI : sauvegarde, migration "
            "OSPF -> EIGRP, STP/portfast et vérifications."
        ),
    )
    parser.add_argument("--version", action="version", version="devnet-campus 1.0.0")

    common = argparse.ArgumentParser(add_help=False)
    common.add_argument(
        "--inventory",
        default=str(PROJECT_ROOT / "inventory.yaml"),
        help="fichier d'inventaire YAML (défaut : inventory.yaml)",
    )
    common.add_argument(
        "--config-dir",
        default=str(PROJECT_ROOT / "configs"),
        help="répertoire des configurations par équipement",
    )
    common.add_argument(
        "--backup-dir",
        default=str(PROJECT_ROOT / "backups"),
        help="répertoire racine des sauvegardes",
    )
    common.add_argument(
        "--log-dir", default=str(PROJECT_ROOT / "logs"), help="répertoire des logs"
    )
    common.add_argument(
        "--report-dir",
        default=str(PROJECT_ROOT / "reports"),
        help="répertoire des rapports JSON/Markdown",
    )
    common.add_argument(
        "--only",
        action="append",
        metavar="NOM|SITE|ROLE",
        help="limiter à des équipements (répétable ou séparé par des virgules)",
    )
    common.add_argument(
        "--log-level",
        default="INFO",
        choices=["DEBUG", "INFO", "WARNING", "ERROR"],
        help="niveau de journalisation (défaut : INFO)",
    )
    common.add_argument(
        "--simulate",
        action="store_true",
        help="utiliser le lab jumeau hors-ligne (aucun équipement réel)",
    )
    common.add_argument(
        "--simulate-fail",
        default="",
        metavar="NOMS",
        help="équipements injoignables en simulation (test de robustesse)",
    )
    common.add_argument(
        "--dry-run",
        action="store_true",
        help="afficher les commandes sans se connecter (deploy uniquement)",
    )

    subparsers = parser.add_subparsers(dest="command", required=True)

    subparsers.add_parser(
        "run", parents=[common], help="backup + déploiement + vérifications"
    )
    subparsers.add_parser(
        "deploy", parents=[common], help="backup + déploiement (sans vérification)"
    )
    subparsers.add_parser("backup", parents=[common], help="sauvegarde seule")
    subparsers.add_parser("verify", parents=[common], help="vérifications seules")

    restore = subparsers.add_parser(
        "restore", parents=[common], help="restauration best-effort d'une sauvegarde"
    )
    restore.add_argument(
        "--from",
        dest="restore_from",
        required=True,
        help="répertoire contenant les fichiers <HOSTNAME>.cfg",
    )
    restore.add_argument(
        "--yes",
        action="store_true",
        help="confirmer l'écrasement de la configuration courante (obligatoire)",
    )
    return parser


def _parse_only(values: list[str] | None) -> list[str]:
    patterns: list[str] = []
    for value in values or []:
        patterns.extend(part.strip() for part in value.split(",") if part.strip())
    return patterns


def _make_driver(args: argparse.Namespace):
    if args.simulate:
        failures = _parse_only([args.simulate_fail])
        log.warning(
            "Mode SIMULATION : lab jumeau hors-ligne utilisé, aucun équipement réel."
        )
        return SimulatedDriver(fail_names=failures)
    return NetmikoDriver()


def _load(args: argparse.Namespace):
    load_dotenv(PROJECT_ROOT / ".env")
    inventory = load_inventory(args.inventory)
    devices = inventory.select(_parse_only(args.only))
    if not devices:
        raise InventoryError("Aucun équipement ne correspond au filtre --only")
    log.info(
        "Inventaire %s : %d équipement(s) sélectionné(s) sur %d",
        inventory.source,
        len(devices),
        len(inventory.devices),
    )
    return inventory, devices


def _write_deployment_report(report, report_dir: str, prefix: str) -> None:
    directory = Path(report_dir)
    json_path = report.write_json(directory / f"{prefix}_{report.run_id}.json")
    md_path = directory / f"{prefix}_{report.run_id}.md"
    md_path.write_text(report.to_markdown(), encoding="utf-8")
    log.info("Rapport de déploiement : %s", json_path)
    log.info("Rapport de déploiement : %s", md_path)


def cmd_deploy(args: argparse.Namespace) -> int:
    _, devices = _load(args)
    driver = None if args.dry_run else _make_driver(args)
    deployer = Deployer(
        driver,
        config_dir=args.config_dir,
        backup_root=args.backup_dir,
        dry_run=args.dry_run,
    )
    report = deployer.run(devices)
    _write_deployment_report(report, args.report_dir, "deploiement")

    log.info(
        "Déploiement : %d/%d OK%s",
        len(report.ok),
        len(report.outcomes),
        " (dry-run)" if args.dry_run else "",
    )
    for outcome in report.failed:
        log.error("ÉCHEC %s [%s] : %s", outcome.name, outcome.stage, outcome.message)
    return 0 if report.success else 1


def cmd_run(args: argparse.Namespace) -> int:
    inventory, devices = _load(args)
    driver = _make_driver(args)

    deployer = Deployer(
        driver,
        config_dir=args.config_dir,
        backup_root=args.backup_dir,
        dry_run=False,
    )
    deployment = deployer.run(devices)
    _write_deployment_report(deployment, args.report_dir, "deploiement")

    log.info(
        "Déploiement : %d/%d OK", len(deployment.ok), len(deployment.outcomes)
    )
    for outcome in deployment.failed:
        log.error("ÉCHEC %s [%s] : %s", outcome.name, outcome.stage, outcome.message)

    verifier = Verifier(driver, inventory)
    verification = verifier.run(devices)
    directory = Path(args.report_dir)
    json_path = verification.write_json(
        directory / f"verification_{verification.run_id}.json"
    )
    md_path = directory / f"verification_{verification.run_id}.md"
    md_path.write_text(verification.to_markdown(), encoding="utf-8")
    log.info("Rapport de vérification : %s", json_path)
    log.info("Rapport de vérification : %s", md_path)

    log.info(
        "Vérification : %s — contrôles %d/%d OK",
        "SUCCÈS" if verification.success else "ÉCHEC",
        verification.total_checks - verification.failed_checks,
        verification.total_checks,
    )
    return 0 if (deployment.success and verification.success) else 1


def cmd_backup(args: argparse.Namespace) -> int:
    _, devices = _load(args)
    driver = _make_driver(args)
    batch_id = run_id()
    destination = Path(args.backup_dir) / batch_id
    ok = 0

    for device in devices:
        conn = None
        try:
            conn = driver.connect(device)
            hostname = get_device_hostname(conn, device.name)
            config = get_running_config(conn)
            path = backup_running_config(
                conn, hostname, destination, running_config=config
            )
            log.info("%s : sauvegarde OK -> %s", device.name, path)
            ok += 1
        except Exception as exc:  # noqa: BLE001 - isolation par équipement
            log.error("%s : sauvegarde impossible — %s", device.name, exc)
        finally:
            if conn is not None:
                conn.disconnect()

    log.info("Sauvegarde : %d/%d OK dans %s", ok, len(devices), destination)
    return 0 if ok == len(devices) else 1


def cmd_verify(args: argparse.Namespace) -> int:
    inventory, devices = _load(args)
    driver = _make_driver(args)
    verifier = Verifier(driver, inventory)
    report = verifier.run(devices)

    directory = Path(args.report_dir)
    json_path = report.write_json(directory / f"verification_{report.run_id}.json")
    md_path = directory / f"verification_{report.run_id}.md"
    md_path.write_text(report.to_markdown(), encoding="utf-8")
    log.info("Rapport de vérification : %s", json_path)
    log.info("Rapport de vérification : %s", md_path)
    log.info(
        "Vérification : %s — contrôles %d/%d OK",
        "SUCCÈS" if report.success else "ÉCHEC",
        report.total_checks - report.failed_checks,
        report.total_checks,
    )
    return 0 if report.success else 1


def cmd_restore(args: argparse.Namespace) -> int:
    _, devices = _load(args)
    source = Path(args.restore_from)
    if not source.is_dir():
        log.error("Répertoire de sauvegarde introuvable : %s", source)
        return 2

    if not args.yes:
        log.error(
            "Restauration refusée : l'option --yes est obligatoire pour écraser "
            "la configuration courante de %d équipement(s).",
            len(devices),
        )
        return 1

    driver = _make_driver(args)
    ok = 0
    for device in devices:
        backup_file = source / f"{device.name}.cfg"
        if not backup_file.is_file():
            log.error("%s : fichier absent %s", device.name, backup_file)
            continue
        conn = None
        try:
            conn = driver.connect(device)
            restored = restore_device(conn, device.name, backup_file)
            log.info("%s : %d commandes restaurées", device.name, restored)
            ok += 1
        except Exception as exc:  # noqa: BLE001 - isolation par équipement
            log.error("%s : restauration impossible — %s", device.name, exc)
        finally:
            if conn is not None:
                conn.disconnect()

    log.info("Restauration : %d/%d OK", ok, len(devices))
    return 0 if ok == len(devices) else 1


_COMMANDS = {
    "run": cmd_run,
    "deploy": cmd_deploy,
    "backup": cmd_backup,
    "verify": cmd_verify,
    "restore": cmd_restore,
}


def main(argv: list[str] | None = None) -> int:
    try:
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")
        sys.stderr.reconfigure(encoding="utf-8", errors="replace")
    except (AttributeError, ValueError):  # pragma: no cover - flux non standard
        pass

    parser = build_parser()
    args = parser.parse_args(argv)

    if args.dry_run and args.command != "deploy":
        parser.error("--dry-run n'est disponible que pour la commande 'deploy'")

    setup_logging(
        args.log_dir,
        level=getattr(logging, args.log_level),
        prefix=args.command,
    )
    log.info("Commande : %s", " ".join(sys.argv[1:] if argv is None else argv))
    try:
        return _COMMANDS[args.command](args)
    except InventoryError as exc:
        log.error("Inventaire invalide : %s", exc)
        return 2
    except KeyboardInterrupt:
        log.warning("Interruption utilisateur.")
        return 130
    except Exception as exc:  # noqa: BLE001 - dernier rempart
        log.exception("Erreur fatale : %s", exc)
        return 2


if __name__ == "__main__":  # pragma: no cover
    raise SystemExit(main())
