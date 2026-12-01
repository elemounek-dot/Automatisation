"""Déploiement : sauvegarde, migration OSPF -> EIGRP, application, sauvegarde.

Le traitement est volontairement séquentiel et isolé équipement par équipement :
une erreur sur un équipement est journalisée et n'interrompt jamais les autres.
"""

from __future__ import annotations

import json
import logging
import time
from dataclasses import asdict, dataclass, field
from datetime import datetime
from pathlib import Path
from typing import Any, Iterable

from .inventory import Device
from .net import (
    ConfigPushError,
    Connection,
    DeviceConnectionError,
    backup_running_config,
    discover_ospf_processes,
    get_device_hostname,
    get_running_config,
    prepare_restore_commands,
    save_running_config,
    send_config,
)
from .utils import HostnameError, parse_hostname, prepare_commands, run_id

__all__ = [
    "DeviceOutcome",
    "DeploymentReport",
    "Deployer",
    "restore_device",
]

log = logging.getLogger(__name__)


@dataclass
class DeviceOutcome:
    name: str
    host: str
    success: bool = False
    stage: str = "init"
    message: str = ""
    hostname: str | None = None
    role: str | None = None
    device_type: str | None = None
    backup_path: str | None = None
    commands_count: int = 0
    duration_s: float = 0.0
    dry_run: bool = False


@dataclass
class DeploymentReport:
    run_id: str
    started_at: str
    outcomes: list[DeviceOutcome] = field(default_factory=list)
    finished_at: str | None = None

    @property
    def ok(self) -> list[DeviceOutcome]:
        return [o for o in self.outcomes if o.success]

    @property
    def failed(self) -> list[DeviceOutcome]:
        return [o for o in self.outcomes if not o.success]

    @property
    def success(self) -> bool:
        return bool(self.outcomes) and not self.failed

    def to_dict(self) -> dict[str, Any]:
        return {
            "run_id": self.run_id,
            "started_at": self.started_at,
            "finished_at": self.finished_at,
            "success": self.success,
            "ok": len(self.ok),
            "failed": len(self.failed),
            "outcomes": [asdict(o) for o in self.outcomes],
        }

    def write_json(self, path: str | Path) -> Path:
        destination = Path(path)
        destination.parent.mkdir(parents=True, exist_ok=True)
        destination.write_text(
            json.dumps(self.to_dict(), indent=2, ensure_ascii=False) + "\n",
            encoding="utf-8",
        )
        return destination

    def to_markdown(self) -> str:
        lines = [
            "# Rapport de déploiement",
            "",
            f"- Exécution : `{self.run_id}`",
            f"- Début : {self.started_at}",
            f"- Fin : {self.finished_at or '-'}",
            f"- Résultat : **{len(self.ok)}/{len(self.outcomes)} équipements OK**",
            "",
            "| Équipement | IP | Rôle détecté | Type SSH | Résultat | Détail |",
            "|---|---|---|---|---|---|",
        ]
        for outcome in self.outcomes:
            status = "OK" if outcome.success else "ÉCHEC"
            detail = (outcome.message or "").replace("|", "/").replace("\n", " ")
            lines.append(
                f"| {outcome.name} | {outcome.host} | {outcome.role or '-'} | "
                f"{outcome.device_type or '-'} | {status} ({outcome.stage}) | {detail} |"
            )
        lines.append("")
        return "\n".join(lines)


class Deployer:
    """Orchestre le déploiement sur un lot d'équipements."""

    def __init__(
        self,
        driver: Any,
        config_dir: str | Path = "configs",
        backup_root: str | Path = "backups",
        dry_run: bool = False,
    ) -> None:
        self.driver = driver
        self.config_dir = Path(config_dir)
        self.backup_root = Path(backup_root)
        self.dry_run = dry_run
        self.report = DeploymentReport(
            run_id=run_id(), started_at=datetime.now().isoformat(timespec="seconds")
        )
        self._backup_dir = self.backup_root / self.report.run_id

    def run(self, devices: Iterable[Device]) -> DeploymentReport:
        for device in devices:
            self.report.outcomes.append(self.process(device))
        self.report.finished_at = datetime.now().isoformat(timespec="seconds")
        return self.report

    # ------------------------------------------------------------------ #
    # Traitement d'un équipement
    # ------------------------------------------------------------------ #
    def process(self, device: Device) -> DeviceOutcome:
        started = time.monotonic()
        outcome = DeviceOutcome(name=device.name, host=device.host, dry_run=self.dry_run)
        stage = "préparation"
        conn: Connection | None = None

        try:
            if self.dry_run:
                self._dry_run_device(device, outcome)
            else:
                stage = "connexion"
                conn = self.driver.connect(device)

                stage = "détection du rôle"
                outcome.hostname = get_device_hostname(conn, device.name)
                info = parse_hostname(outcome.hostname)
                outcome.role = info.role
                outcome.device_type = getattr(conn, "device_type", None)

                self._check_identity(device, outcome)

                stage = "lecture de la configuration"
                config_path = self._config_path(outcome.hostname)
                commands = self._load_config(config_path)

                stage = "sauvegarde avant modification"
                running_config = get_running_config(conn)
                outcome.backup_path = str(
                    backup_running_config(
                        conn,
                        outcome.hostname,
                        self._backup_dir,
                        running_config=running_config,
                    )
                )

                stage = "migration OSPF -> EIGRP"
                ospf_ids = discover_ospf_processes(running_config)
                if ospf_ids:
                    log.info(
                        "%s : suppression des processus OSPF %s avant EIGRP",
                        outcome.hostname,
                        ospf_ids,
                    )
                    send_config(
                        conn,
                        [f"no router ospf {process_id}" for process_id in ospf_ids],
                        allow_warnings=True,
                    )
                else:
                    log.info("%s : aucun processus OSPF présent", outcome.hostname)

                stage = "application de la configuration"
                log.info(
                    "%s : envoi de %d commandes depuis %s",
                    outcome.hostname,
                    len(commands),
                    config_path.name,
                )
                send_config(conn, commands)
                outcome.commands_count = len(commands)

                stage = "sauvegarde finale"
                save_running_config(conn)

            outcome.success = True
            outcome.stage = "terminé"
            outcome.message = (
                f"{outcome.commands_count} commandes prêtes (dry-run)"
                if self.dry_run
                else "configuration appliquée et sauvegardée"
            )
            log.info("%s : %s", device.name, outcome.message)
        except (
            DeviceConnectionError,
            ConfigPushError,
            HostnameError,
            FileNotFoundError,
        ) as exc:
            outcome.success = False
            outcome.stage = stage
            outcome.message = str(exc)
            log.error("%s : échec à l'étape '%s' — %s", device.name, stage, exc)
        except Exception as exc:  # noqa: BLE001 - isolation par équipement
            outcome.success = False
            outcome.stage = stage
            outcome.message = f"{type(exc).__name__}: {exc}"
            log.exception("%s : erreur inattendue à l'étape '%s'", device.name, stage)
        finally:
            if conn is not None:
                try:
                    conn.disconnect()
                except Exception:  # noqa: BLE001
                    log.debug("%s : erreur à la fermeture de session", device.name)
            outcome.duration_s = round(time.monotonic() - started, 2)
        return outcome

    # ------------------------------------------------------------------ #
    # Helpers
    # ------------------------------------------------------------------ #
    def _check_identity(self, device: Device, outcome: DeviceOutcome) -> None:
        """Vérifie que l'équipement joint est bien celui attendu.

        Le rôle n'est jamais décidé par l'IP : il vient du hostname réel. La
        comparaison avec l'inventaire est un garde-fou anti-erreur de câblage.
        """

        if outcome.hostname is None:
            raise DeviceConnectionError("Hostname réel indisponible")

        if outcome.hostname.upper() != device.name.upper():
            raise DeviceConnectionError(
                f"Identité incohérente : l'inventaire annonce {device.name} "
                f"({device.host}) mais l'équipement répond {outcome.hostname}. "
                "Déploiement annulé pour cet équipement."
            )

        if device.expected_role and outcome.role != device.expected_role:
            raise DeviceConnectionError(
                f"Rôle détecté {outcome.role!r} incompatible avec "
                f"expected_role={device.expected_role!r} pour {device.name}"
            )

    def _config_path(self, hostname: str) -> Path:
        path = self.config_dir / f"{hostname}.txt"
        if not path.is_file():
            raise FileNotFoundError(
                f"Fichier de configuration absent : {path} "
                f"(un fichier externe par équipement est obligatoire)"
            )
        return path

    def _load_config(self, path: Path) -> list[str]:
        commands = prepare_commands(path.read_text(encoding="utf-8"))
        if not commands:
            raise ConfigPushError(f"Fichier de configuration vide : {path}")
        return commands

    def _dry_run_device(self, device: Device, outcome: DeviceOutcome) -> None:
        """Mode sans connexion : valide et affiche les commandes."""

        info = parse_hostname(device.name)
        outcome.hostname = device.name
        outcome.role = info.role
        outcome.device_type = "non connecté (dry-run)"

        config_path = self._config_path(device.name)
        commands = self._load_config(config_path)
        outcome.commands_count = len(commands)

        log.info("[DRY-RUN] %s (%s) — %s", device.name, device.host, config_path)
        for command in commands:
            log.info("[DRY-RUN] %s | %s", device.name, command)


def restore_device(
    conn: Connection,
    device_name: str,
    backup_file: str | Path,
    save: bool = True,
) -> int:
    """Restaure un running-config sauvegardé (best-effort, lab uniquement).

    Retourne le nombre de commandes envoyées. Les limites (secrets chiffrés,
    lignes générées par IOS) sont documentées dans le README et le rapport.
    """

    path = Path(backup_file)
    if not path.is_file():
        raise FileNotFoundError(f"Sauvegarde introuvable : {path}")

    commands = prepare_restore_commands(path.read_text(encoding="utf-8"))
    if not commands:
        raise ConfigPushError(f"Aucune commande restaurable dans {path}")

    log.warning(
        "%s : restauration best-effort de %s (%d commandes)",
        device_name,
        path,
        len(commands),
    )
    send_config(conn, commands, allow_warnings=True)
    if save:
        save_running_config(conn)
    return len(commands)
