"""Chargement et validation de l'inventaire des équipements.

L'inventaire est entièrement externalisé dans ``inventory.yaml`` : plus aucune
saisie interactive (``input()`` / ``getpass()``) dans le flux d'exécution.
Les identifiants ne sont *jamais* stockés dans le YAML versionné : le fichier
ne contient que les **noms des variables d'environnement** à lire.
"""

from __future__ import annotations

import ipaddress
import os
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Iterable, Mapping

import yaml

from .utils import KNOWN_ROLES

__all__ = [
    "InventoryError",
    "Device",
    "Inventory",
    "load_inventory",
]


class InventoryError(Exception):
    """Inventaire absent, illisible ou invalide."""


DEFAULT_USERNAME_ENV = "NET_USERNAME"
DEFAULT_PASSWORD_ENV = "NET_PASSWORD"
DEFAULT_SECRET_ENV = "NET_SECRET"


@dataclass
class Device:
    """Un équipement de l'inventaire, prêt pour Netmiko."""

    name: str
    host: str
    site: str
    username: str
    password: str
    secret: str | None = None
    expected_role: str | None = None
    port: int = 22
    timeout: int = 20
    session_timeout: int = 60
    verify: dict[str, Any] = field(default_factory=dict)

    def netmiko_params(self) -> dict[str, Any]:
        """Paramètres communs à SSHDetect et ConnectHandler.

        ``device_type`` n'est volontairement pas présent : il sera toujours
        déterminé par SSHDetect (cahier des charges §3.1).
        """

        params: dict[str, Any] = {
            "host": self.host,
            "username": self.username,
            "password": self.password,
            "port": self.port,
            "timeout": self.timeout,
            "session_timeout": self.session_timeout,
            "fast_cli": False,
        }
        if self.secret:
            params["secret"] = self.secret
        return params

    def __str__(self) -> str:  # pragma: no cover - confort d'affichage
        return f"{self.name} ({self.host})"


@dataclass
class Inventory:
    """Inventaire validé."""

    devices: list[Device]
    sites: dict[str, dict[str, Any]]
    checks: dict[str, Any]
    source: Path

    def by_name(self, name: str) -> Device:
        for device in self.devices:
            if device.name.upper() == name.upper():
                return device
        raise KeyError(f"Équipement {name!r} absent de l'inventaire")

    def select(self, patterns: Iterable[str] | None = None) -> list[Device]:
        """Filtre les équipements par nom, site ou rôle.

        ``--only R1,SW3`` ou ``--only DKR`` fonctionnent. Sans filtre, tous les
        équipements sont retournés dans l'ordre du fichier YAML.
        """

        raw_patterns = [p.strip().upper() for p in (patterns or []) if p and p.strip()]
        patterns: list[str] = []
        for raw in raw_patterns:
            patterns.extend(part.strip() for part in raw.split(",") if part.strip())
        if not patterns:
            return list(self.devices)

        selected: list[Device] = []
        for device in self.devices:
            haystacks = {
                device.name.upper(),
                device.site.upper(),
                (device.expected_role or "").upper(),
            }
            if any(
                pattern in haystack
                for pattern in patterns
                for haystack in haystacks
                if haystack
            ):
                selected.append(device)
        return selected


def _require_mapping(value: Any, label: str) -> dict[str, Any]:
    if not isinstance(value, dict):
        raise InventoryError(f"{label} doit être un dictionnaire YAML")
    return value


def _resolve_env(
    devices: list[dict[str, Any]],
    credentials: dict[str, Any],
    env: Mapping[str, str],
) -> tuple[str, str, str | None]:
    """Résout les identifiants depuis l'environnement (jamais depuis le YAML)."""

    username_env = str(credentials.get("username_env", DEFAULT_USERNAME_ENV))
    password_env = str(credentials.get("password_env", DEFAULT_PASSWORD_ENV))
    secret_env = str(credentials.get("secret_env", DEFAULT_SECRET_ENV))

    username = env.get(username_env, "").strip()
    password = env.get(password_env, "")
    secret = env.get(secret_env) or None

    missing: list[str] = []
    if not username:
        missing.append(username_env)
    if not password:
        missing.append(password_env)
    if missing:
        raise InventoryError(
            "Identifiants absents : "
            + ", ".join(missing)
            + ". Copiez .env.example vers .env et renseignez les variables, "
            "ou exportez-les dans l'environnement (cf. README)."
        )

    # Un mot de passe en clair dans le YAML serait une faille : on le refuse.
    for item in devices:
        if "password" in item or "username" in item:
            raise InventoryError(
                f"L'équipement {item.get('name', '?')!r} contient un identifiant "
                "en clair dans inventory.yaml. Utilisez les variables "
                "d'environnement NET_USERNAME / NET_PASSWORD / NET_SECRET."
            )

    return username, password, secret


def _validate_device(
    raw: Any,
    index: int,
    username: str,
    password: str,
    secret: str | None,
    defaults: dict[str, Any],
    seen_names: set[str],
    seen_hosts: set[str],
) -> Device:
    item = _require_mapping(raw, f"devices[{index}]")

    name = str(item.get("name", "")).strip()
    host = str(item.get("host", "")).strip()
    if not name:
        raise InventoryError(f"devices[{index}] : champ 'name' obligatoire")
    if not host:
        raise InventoryError(f"devices[{index}] ({name}) : champ 'host' obligatoire")

    try:
        ipaddress.ip_address(host)
    except ValueError as exc:
        raise InventoryError(
            f"devices[{index}] ({name}) : adresse IP invalide {host!r}"
        ) from exc

    if name.upper() in seen_names:
        raise InventoryError(f"Nom d'équipement dupliqué : {name}")
    if host in seen_hosts:
        raise InventoryError(f"Adresse IP dupliquée dans l'inventaire : {host}")
    seen_names.add(name.upper())
    seen_hosts.add(host)

    expected_role = item.get("expected_role")
    if expected_role is not None:
        expected_role = str(expected_role).strip()
        if expected_role not in KNOWN_ROLES:
            raise InventoryError(
                f"{name} : expected_role {expected_role!r} inconnu "
                f"(valeurs : {', '.join(sorted(KNOWN_ROLES))})"
            )

    site = str(item.get("site", "")).strip().upper()
    if not site:
        raise InventoryError(f"{name} : champ 'site' obligatoire (ex. DKR, ABJ)")

    port = int(item.get("port", defaults.get("port", 22)))
    timeout = int(item.get("timeout", defaults.get("timeout", 20)))
    session_timeout = int(
        item.get("session_timeout", defaults.get("session_timeout", 60))
    )
    if not 1 <= port <= 65535:
        raise InventoryError(f"{name} : port SSH invalide {port}")
    if timeout <= 0 or session_timeout <= 0:
        raise InventoryError(f"{name} : timeout/session_timeout doit être > 0")

    verify = item.get("verify", {}) or {}
    verify = _require_mapping(verify, f"{name}.verify")

    return Device(
        name=name.upper(),
        host=host,
        site=site,
        username=username,
        password=password,
        secret=secret,
        expected_role=expected_role,
        port=port,
        timeout=timeout,
        session_timeout=session_timeout,
        verify=dict(verify),
    )


def load_inventory(
    path: str | Path,
    env: Mapping[str, str] | None = None,
) -> Inventory:
    """Charge et valide ``inventory.yaml``.

    Lève ``InventoryError`` avec un message explicite en cas de problème.
    """

    inventory_path = Path(path)
    if not inventory_path.is_file():
        raise InventoryError(f"Inventaire introuvable : {inventory_path}")

    try:
        data = yaml.safe_load(inventory_path.read_text(encoding="utf-8"))
    except yaml.YAMLError as exc:
        raise InventoryError(f"YAML invalide dans {inventory_path} : {exc}") from exc

    data = _require_mapping(data, "La racine de l'inventaire")

    raw_devices = data.get("devices")
    if not isinstance(raw_devices, list) or not raw_devices:
        raise InventoryError("L'inventaire doit contenir une liste 'devices' non vide")

    credentials = _require_mapping(data.get("credentials", {}), "credentials")
    defaults = _require_mapping(data.get("defaults", {}), "defaults")
    sites = _require_mapping(data.get("sites", {}), "sites")
    checks = _require_mapping(data.get("checks", {}), "checks")

    env = env if env is not None else os.environ
    username, password, secret = _resolve_env(raw_devices, credentials, env)

    devices: list[Device] = []
    seen_names: set[str] = set()
    seen_hosts: set[str] = set()
    for index, raw in enumerate(raw_devices):
        devices.append(
            _validate_device(
                raw,
                index,
                username,
                password,
                secret,
                defaults,
                seen_names,
                seen_hosts,
            )
        )

    return Inventory(
        devices=devices,
        sites={str(k).upper(): v for k, v in sites.items()},
        checks=checks,
        source=inventory_path,
    )
