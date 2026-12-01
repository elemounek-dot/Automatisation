"""Journalisation console + fichier horodaté."""

from __future__ import annotations

import logging
import sys
from datetime import datetime
from pathlib import Path

__all__ = ["setup_logging", "get_logger"]

_HANDLER_TAG = "_devnet_campus_handler"
_FORMAT = "%(asctime)s | %(levelname)-8s | %(name)-20s | %(message)s"
_DATE_FORMAT = "%Y-%m-%d %H:%M:%S"


def setup_logging(
    log_dir: str | Path = "logs",
    level: int = logging.INFO,
    prefix: str = "run",
    console: bool = True,
) -> Path:
    """Configure le logger racine et retourne le chemin du fichier créé.

    La sortie console reste lisible par un humain, le fichier garde la même
    information avec un horodatage pour l'exploitation post-incident.
    """

    directory = Path(log_dir)
    directory.mkdir(parents=True, exist_ok=True)
    log_path = directory / f"{prefix}_{datetime.now():%Y%m%d-%H%M%S}.log"

    root = logging.getLogger()
    root.setLevel(level)

    # Retire uniquement les handlers installés par ce module (utile en test).
    for handler in list(root.handlers):
        if getattr(handler, _HANDLER_TAG, False):
            root.removeHandler(handler)
            handler.close()

    formatter = logging.Formatter(_FORMAT, datefmt=_DATE_FORMAT)

    file_handler = logging.FileHandler(log_path, encoding="utf-8")
    file_handler.setFormatter(formatter)
    file_handler.setLevel(level)
    setattr(file_handler, _HANDLER_TAG, True)
    root.addHandler(file_handler)

    if console:
        stream_handler = logging.StreamHandler(sys.stdout)
        stream_handler.setFormatter(formatter)
        stream_handler.setLevel(level)
        setattr(stream_handler, _HANDLER_TAG, True)
        root.addHandler(stream_handler)

    logging.getLogger(__name__).debug("Journalisation initialisée : %s", log_path)
    return log_path


def get_logger(name: str) -> logging.Logger:
    """Raccourci pour obtenir un logger nommé."""

    return logging.getLogger(name)
