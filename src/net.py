"""Couche réseau : connexion SSH, autodétection et primitives d'exploitation.

Toutes les connexions réelles passent par Netmiko. Le ``device_type`` n'est
jamais codé en dur : il est déterminé à l'exécution par ``SSHDetect``.
"""

from __future__ import annotations

import logging
import re
from pathlib import Path
from typing import Any, Protocol

from netmiko import ConnectHandler, SSHDetect
from netmiko.exceptions import (
    ConfigInvalidException,
    NetmikoAuthenticationException,
    NetmikoTimeoutException,
)

from .inventory import Device
from .utils import clean_prompt, prepare_commands

__all__ = [
    "DeviceConnectionError",
    "ConfigPushError",
    "Connection",
    "NetmikoDriver",
    "open_session",
    "get_device_hostname",
    "discover_ospf_processes",
    "get_running_config",
    "send_config",
    "save_running_config",
    "backup_running_config",
    "prepare_restore_commands",
]

log = logging.getLogger(__name__)


class DeviceConnectionError(Exception):
    """Impossible d'ouvrir une session ou de joindre l'équipement."""


class ConfigPushError(Exception):
    """Une commande de configuration a été rejetée par l'équipement."""


class Connection(Protocol):
    """Contrat minimal utilisé par le déploiement et la vérification.

    Netmiko le respecte nativement ; le simulateur hors-ligne aussi.
    """

    def find_prompt(self, *args: Any, **kwargs: Any) -> str: ...

    def send_command(self, command_string: str, *args: Any, **kwargs: Any) -> str: ...

    def send_config_set(
        self, config_commands: Any = None, *args: Any, **kwargs: Any
    ) -> str: ...

    def save_config(self, *args: Any, **kwargs: Any) -> str: ...

    def disconnect(self) -> None: ...


class NetmikoDriver:
    """Ouvre des sessions Netmiko réelles avec autodétection du device_type."""

    def connect(self, device: Device) -> Any:
        return open_session(device)


def open_session(device: Device) -> Any:
    """Ouvre une session Netmiko en autodétectant le type d'équipement.

    Étapes :
      1. ``SSHDetect`` interroge l'équipement et renvoie son ``device_type``
         (ex. ``cisco_ios``) ; aucun type n'est fourni par l'inventaire.
      2. ``ConnectHandler`` réutilise ce type détecté pour la session.
      3. Si un secret enable est fourni et que le prompt est ``>``, on passe
         en mode privilégié.
    """

    params = device.netmiko_params()
    log.debug("%s : autodétection du device_type via SSHDetect", device.name)

    try:
        detect = SSHDetect(device_type="autodetect", **params)
        detected = detect.autodetect()
    except (NetmikoTimeoutException, NetmikoAuthenticationException, OSError) as exc:
        raise DeviceConnectionError(
            f"{device.name} ({device.host}) : autodétection impossible — {exc}"
        ) from exc

    if not detected:
        raise DeviceConnectionError(
            f"{device.name} ({device.host}) : SSHDetect n'a reconnu aucun type "
            "d'équipement (SSH actif ? identifiants corrects ?)"
        )

    log.info("%s : device_type détecté = %s", device.name, detected)
    try:
        conn = ConnectHandler(device_type=detected, **params)
    except (NetmikoTimeoutException, NetmikoAuthenticationException, OSError) as exc:
        raise DeviceConnectionError(
            f"{device.name} ({device.host}) : connexion refusée — {exc}"
        ) from exc

    try:
        prompt = conn.find_prompt()
        if prompt.rstrip().endswith(">") and params.get("secret"):
            log.debug("%s : passage en mode enable", device.name)
            conn.enable()
    except Exception as exc:  # noqa: BLE001 - on ne doit pas laisser SSH ouvert
        conn.disconnect()
        raise DeviceConnectionError(
            f"{device.name} : impossible de lire le prompt / passer en enable — {exc}"
        ) from exc

    return conn


def get_device_hostname(conn: Connection, device_name: str = "?") -> str:
    """Récupère le hostname réel de l'équipement.

    Méthode principale : ``find_prompt()`` (l'équipement annonce son nom réel).
    Repli documenté : lecture de la ligne ``hostname`` du running-config si le
    prompt est illisible.
    """

    try:
        prompt = conn.find_prompt()
        hostname = clean_prompt(prompt)
        if hostname:
            return hostname
    except Exception as exc:  # noqa: BLE001 - repli volontaire
        log.warning(
            "%s : find_prompt() a échoué (%s), repli sur show running-config",
            device_name,
            exc,
        )

    output = conn.send_command("show running-config | include ^hostname", read_timeout=30)
    match = re.search(r"^hostname\s+(\S+)", output, re.MULTILINE)
    if not match:
        raise DeviceConnectionError(
            f"{device_name} : hostname introuvable via find_prompt() et show run"
        )
    return clean_prompt(match.group(1))


def get_running_config(conn: Connection, read_timeout: int = 90) -> str:
    """Récupère le running-config complet."""

    output = conn.send_command("show running-config", read_timeout=read_timeout)
    if not output or "hostname" not in output:
        raise DeviceConnectionError("Running-config vide ou incomplet")
    return output


def discover_ospf_processes(running_config: str) -> list[int]:
    """Retourne les identifiants des processus OSPF présents.

    Permet de retirer proprement OSPF sans supposer que le processus s'appelle
    toujours ``1`` (migration vers EIGRP robuste).
    """

    return sorted(
        {
            int(match.group(1))
            for match in re.finditer(
                r"^router\s+ospf\s+(\d+)", running_config, re.MULTILINE
            )
        }
    )


_ERROR_PATTERNS = re.compile(
    r"%(?: Invalid input| Incomplete command| Ambiguous command| "
    r"Unrecognized command| Authorization failed)",
    re.IGNORECASE,
)


def send_config(
    conn: Connection,
    commands: list[str],
    read_timeout: int = 90,
    allow_warnings: bool = False,
) -> str:
    """Envoie une liste de commandes et vérifie qu'aucune n'a été rejetée."""

    if not commands:
        return ""

    try:
        output = conn.send_config_set(commands, read_timeout=read_timeout)
    except ConfigInvalidException as exc:
        raise ConfigPushError(f"Configuration refusée par l'équipement : {exc}") from exc

    if _ERROR_PATTERNS.search(output) and not allow_warnings:
        snippet = (
            "\n".join(line for line in output.splitlines() if "%" in line)
            or output[-500:]
        )
        raise ConfigPushError(f"Erreur détectée dans la sortie IOS :\n{snippet}")
    return output


def save_running_config(conn: Connection) -> str:
    """Sauvegarde la configuration (``write memory`` via Netmiko)."""

    output = conn.save_config()
    log.debug("save_config() : %s", "OK" if output is not None else "sans sortie")
    return output


def backup_running_config(
    conn: Connection,
    hostname: str,
    backup_dir: str | Path,
    running_config: str | None = None,
) -> Path:
    """Sauvegarde le running-config dans un fichier horodaté.

    Le fichier n'est jamais versionné (``backups/`` est dans ``.gitignore``).
    """

    directory = Path(backup_dir)
    directory.mkdir(parents=True, exist_ok=True)
    path = directory / f"{hostname}.cfg"
    content = running_config if running_config is not None else get_running_config(conn)
    path.write_text(content.rstrip() + "\n", encoding="utf-8")
    log.info("%s : sauvegarde du running-config -> %s", hostname, path)
    return path


# Lignes générées par IOS qui ne sont pas des commandes de configuration.
_READ_ONLY_PREFIXES = (
    "Building configuration",
    "Current configuration",
    "version ",
    "boot-start-marker",
    "boot-end-marker",
    "Last configuration change",
    "NVRAM config last updated",
)

_READ_ONLY_EXACT = {"end", "!"}


def prepare_restore_commands(running_config: str) -> list[str]:
    """Extrait les commandes exploitables d'un running-config sauvegardé.

    La restauration d'un running-config complet est fragile (lignes générées,
    secrets chiffrés, ``boot``...). On retire les lignes non rejouables et on
    documente cette limite dans le rapport.
    """

    commands: list[str] = []
    for command in prepare_commands(running_config):
        stripped = command.strip()
        if stripped in _READ_ONLY_EXACT:
            continue
        if stripped.startswith(_READ_ONLY_PREFIXES):
            continue
        commands.append(command)
    return commands
