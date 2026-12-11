"""Guarda as preferências da janela (último IP, portas, pastas)."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any, Optional

from .client import DEFAULT_PORT
from .install import DBI_INSTALL_PORT
from .serve import DEFAULT_HTTP_PORT

CONFIG_DIR = Path.home() / ".cartucho"
DEFAULTS: dict[str, Any] = {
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
            if isinstance(value, type(default)):
                data[key] = value
    return data


def save(values: dict[str, Any], path: Optional[Path] = None) -> None:
    path = path or CONFIG_DIR / "config.json"
    try:
        path.parent.mkdir(parents=True, exist_ok=True)
        clean = {key: values.get(key, default) for key, default in DEFAULTS.items()}
        path.write_text(json.dumps(clean, indent=2, ensure_ascii=False), encoding="utf-8")
    except OSError:
        pass  # Sem permissão para salvar não deve impedir o uso.
