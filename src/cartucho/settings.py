"""Guarda as preferências da janela (último IP, portas, pastas)."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any, Optional

from .client import DEFAULT_PORT
from .files import write_json
from .ftp_transport import DBI_INSTALL_PORT
from .mtp import DESTINATIONS, SD

CONFIG_DIR = Path.home() / ".cartucho"
# Versão do arquivo de configuração. Na 2 o "pular o que já foi instalado"
# passou a vir ligado para todo mundo, mesmo quem tinha desligado antes. Na 3
# a porta de instalação 5000 vira 6000: pela documentação do DBI, a 5000 só
# copia para o cartão SD e nunca instala. Na 4 a janela ficou menor: o tamanho
# guardado era da antiga.
CONFIG_VERSION = 4
NETWORK, CABLE = "rede", "cabo"
DEFAULTS: dict[str, Any] = {
    "config_version": CONFIG_VERSION,
    "method": NETWORK,
    "cable_destination": SD,
    "host": "",
    "send_port": DEFAULT_PORT,
    "send_dest": "/",
    "install_port": DBI_INSTALL_PORT,
    "skip_installed": True,
    "wait_minutes": 30,
    "retries": 3,
    "saves_folder": "",  # vazio: Documentos/Cartucho/Saves
    "sounds": True,
    "geometry": "",
}


def load(path: Optional[Path] = None) -> dict[str, Any]:
    path = path or CONFIG_DIR / "config.json"
    data = dict(DEFAULTS)
    try:
        saved = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return data
    if isinstance(saved, dict):
        for key, default in DEFAULTS.items():
            value = saved.get(key, default)
            # bool também é int no Python: "porta": true não pode virar porta 1.
            if isinstance(value, type(default)) and isinstance(value, bool) == isinstance(default, bool):
                data[key] = value
        version = saved.get("config_version", 1)
        if not isinstance(version, int) or version < 2:
            data["skip_installed"] = True
        if not isinstance(version, int) or version < 3:
            if data["install_port"] == DEFAULT_PORT:
                data["install_port"] = DBI_INSTALL_PORT
        if not isinstance(version, int) or version < 4:
            data["geometry"] = ""
        data["config_version"] = CONFIG_VERSION
        if data["method"] not in (NETWORK, CABLE):
            data["method"] = NETWORK
        if data["cable_destination"] not in DESTINATIONS:
            data["cable_destination"] = SD
    return data


def save(values: dict[str, Any], path: Optional[Path] = None) -> None:
    path = path or CONFIG_DIR / "config.json"
    write_json(path, {key: values.get(key, default) for key, default in DEFAULTS.items()})
