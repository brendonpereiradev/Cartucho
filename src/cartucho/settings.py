"""Guarda as preferências da janela (último IP, portas, pastas)."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any, Optional

from .client import DEFAULT_PORT
from .install import DBI_INSTALL_PORT
from .serve import DEFAULT_HTTP_PORT

CONFIG_DIR = Path.home() / ".cartucho"
# Versão do arquivo de configuração. Na 2 o "pular o que já foi instalado"
# passou a vir ligado para todo mundo, mesmo quem tinha desligado antes.
CONFIG_VERSION = 2
DEFAULTS: dict[str, Any] = {
    "config_version": CONFIG_VERSION,
    "host": "",
    "send_port": DEFAULT_PORT,
    "send_dest": "/",
    "install_port": DBI_INSTALL_PORT,
    "skip_installed": True,
    "wait_minutes": 30,
    "retries": 3,
    "http_port": DEFAULT_HTTP_PORT,
    "http_folder": "",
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
        data["config_version"] = CONFIG_VERSION
    return data


def save(values: dict[str, Any], path: Optional[Path] = None) -> None:
    path = path or CONFIG_DIR / "config.json"
    try:
        path.parent.mkdir(parents=True, exist_ok=True)
        clean = {key: values.get(key, default) for key, default in DEFAULTS.items()}
        path.write_text(json.dumps(clean, indent=2, ensure_ascii=False), encoding="utf-8")
    except OSError:
        pass  # Sem permissão para salvar não deve impedir o uso.
