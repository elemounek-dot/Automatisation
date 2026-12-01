"""Fonctions utilitaires pures du projet DevNet Campus.

Ce module ne dépend ni de Netmiko ni du réseau : toutes les fonctions y sont
testables unitairement (c'est volontaire, cf. cahier des charges §3.2).
"""

from __future__ import annotations

import os
import re
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path

__all__ = [
    "HostnameError",
    "HostnameInfo",
    "KNOWN_ROLES",
    "clean_prompt",
    "parse_hostname",
    "detect_role",
    "prepare_commands",
    "timestamp",
    "run_id",
    "load_dotenv",
    "mask_secret",
    "project_root",
]


class HostnameError(ValueError):
    """Hostname d'équipement non reconnu par la convention de nommage."""


# Convention du lab Groupe-ISI :
#   R<n>-<SITE>[-<FONCTION>]       -> routeur        (ex. R1-DKR, R3-THS)
#   SW<n>-<CORE|ACC|DIST>          -> switch         (ex. SW1-CORE, SW3-ACC)
#   SW<n>-<SITE>-<FONCTION>        -> switch multi-site (ex. SW5-THS-ACC)
# Le site peut donc être absent du hostname d'un switch : l'inventaire le porte.
_HOSTNAME_RE = re.compile(
    r"^(?P<prefix>SW|R)(?P<index>\d+)"
    r"(?:-(?P<part1>[A-Za-z]{2,6}))?"
    r"(?:-(?P<part2>[A-Za-z]{2,6}))?$"
)

_ROLE_BY_FUNCTION = {
    "CORE": "switch_core",
    "ACC": "switch_access",
    "ACCESS": "switch_access",
    "DIST": "switch_distribution",
}

KNOWN_ROLES = frozenset(
    {"router", "switch", "switch_core", "switch_access", "switch_distribution"}
)


@dataclass(frozen=True)
class HostnameInfo:
    """Décomposition d'un hostname d'équipement."""

    hostname: str
    prefix: str
    index: int
    site: str
    function: str | None
    role: str

    @property
    def is_router(self) -> bool:
        return self.role == "router"

    @property
    def is_switch(self) -> bool:
        return self.role.startswith("switch")


def clean_prompt(prompt: str) -> str:
    """Transforme un prompt Cisco en hostname exploitable.

    >>> clean_prompt("R1-DKR#")
    'R1-DKR'
    >>> clean_prompt("SW1-CORE(config-if)#")
    'SW1-CORE'
    >>> clean_prompt("r2-abj.lab.local>")
    'R2-ABJ'
    """

    if not isinstance(prompt, str):
        raise HostnameError(f"Prompt invalide (attendu str) : {prompt!r}")
    text = prompt.strip()
    # Retire les marqueurs de mode : R1-DKR(config-if)# -> R1-DKR#
    text = re.sub(r"\([^)]*\)", "", text)
    # Retire les caractères de prompt et les espaces résiduels
    text = text.strip().rstrip("#>").strip()
    if not text:
        raise HostnameError("Prompt vide : impossible d'extraire le hostname")
    # Ne garde que le premier mot (certains prompts peuvent être préfixés)
    text = text.split()[0]
    # Retire un éventuel nom de domaine : R1-DKR.lab.local -> R1-DKR
    return text.split(".")[0].upper()


def parse_hostname(hostname: str) -> HostnameInfo:
    """Analyse un hostname et en déduit le rôle fonctionnel.

    Le rôle est déduit du nom réel de l'équipement (obtenu par
    ``find_prompt()``), jamais de son adresse IP.

    >>> parse_hostname("R1-DKR").role
    'router'
    >>> parse_hostname("SW1-CORE").role
    'switch_core'
    >>> parse_hostname("SW4-ACC").role
    'switch_access'
    """

    if not isinstance(hostname, str):
        raise HostnameError(f"Hostname invalide (attendu str) : {hostname!r}")

    if hostname.strip().endswith(("#", ">")):
        cleaned = clean_prompt(hostname)
    else:
        # Nom fourni par l'inventaire : on retire un éventuel domaine DNS.
        cleaned = hostname.strip().split(".")[0].upper()
    match = _HOSTNAME_RE.match(cleaned)
    if not match:
        raise HostnameError(
            f"Hostname {hostname!r} hors convention "
            "(attendu : R<n>-<SITE> ou SW<n>-<CORE|ACC|DIST>)"
        )

    prefix = match.group("prefix").upper()
    part1 = match.group("part1")
    part2 = match.group("part2")
    part1 = part1.upper() if part1 else None
    part2 = part2.upper() if part2 else None

    site = ""
    function: str | None = None

    if prefix == "R":
        # R1-DKR : le premier segment est le site. Un second segment serait
        # une fonction (R1-DKR-EDGE) mais le rôle reste 'router'.
        if not part1:
            raise HostnameError(
                f"Hostname {hostname!r} incomplet : site attendu (ex. R1-DKR)"
            )
        site = part1
        function = part2
        role = "router"
    else:
        if part2:
            site, function = part1 or "", part2
        elif part1 is not None:
            function = part1
        else:
            function = None

        if function:
            role = _ROLE_BY_FUNCTION.get(function, "")
            if role not in KNOWN_ROLES:
                raise HostnameError(
                    f"Fonction {function!r} inconnue dans {hostname!r} "
                    f"(valeurs acceptées : {', '.join(sorted(_ROLE_BY_FUNCTION))})"
                )
        else:
            role = "switch"

    return HostnameInfo(
        hostname=cleaned,
        prefix=prefix,
        index=int(match.group("index")),
        site=site,
        function=function,
        role=role,
    )


def detect_role(hostname: str) -> str:
    """Retourne le rôle ('router', 'switch_core', ...) d'un hostname.

    C'est la fonction pure utilisée comme critère de test automatisé dans
    ``tests/test_role_detection.py``.
    """

    return parse_hostname(hostname).role


def prepare_commands(config_text: str) -> list[str]:
    """Nettoie un fichier de configuration avant envoi à Netmiko.

    - supprime le BOM éventuel et normalise les fins de ligne ;
    - ignore les lignes vides ;
    - ignore les commentaires ``!`` (IOS) et ``#`` (commentaires de l'outil) ;
    - conserve l'indentation utile (sous-commandes).
    """

    if not isinstance(config_text, str):
        raise TypeError("config_text doit être une chaîne")

    text = config_text.replace("\r\n", "\n").replace("\r", "\n")
    text = text.lstrip("\ufeff")

    commands: list[str] = []
    for raw_line in text.split("\n"):
        line = raw_line.rstrip()
        stripped = line.strip()
        if not stripped:
            continue
        if stripped.startswith(("!", "#")):
            continue
        commands.append(line)
    return commands


def timestamp() -> str:
    """Horodatage lisible pour les noms de fichiers."""

    return datetime.now().strftime("%Y%m%d-%H%M%S")


def run_id() -> str:
    """Identifiant commun à une exécution (logs, backups, rapports)."""

    return datetime.now().strftime("%Y%m%d-%H%M%S")


def project_root() -> Path:
    """Racine du dépôt (dossier parent de ``src/``)."""

    return Path(__file__).resolve().parent.parent


def load_dotenv(path: str | Path, override: bool = False) -> dict[str, str]:
    """Charge un fichier ``.env`` minimal sans dépendance externe.

    Les variables déjà présentes dans l'environnement ne sont pas écrasées
    (sauf ``override=True``). Le fichier ``.env`` est ignoré par Git : aucun
    secret n'est versionné.
    """

    env_path = Path(path)
    loaded: dict[str, str] = {}
    if not env_path.is_file():
        return loaded

    for raw_line in env_path.read_text(encoding="utf-8").splitlines():
        line = raw_line.strip()
        if not line or line.startswith(("#", ";")):
            continue
        if line.startswith("export "):
            line = line[len("export ") :].strip()
        if "=" not in line:
            continue
        key, value = line.split("=", 1)
        key = key.strip()
        value = value.strip().strip("\"'")
        loaded[key] = value
        if override or key not in os.environ:
            os.environ[key] = value
    return loaded


def mask_secret(value: str | None) -> str:
    """Masque un secret pour les logs."""

    return "***" if value else "(vide)"
