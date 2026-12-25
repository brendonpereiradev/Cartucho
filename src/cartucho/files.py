"""Leitura e gravação de arquivos usadas em mais de um lugar."""

from __future__ import annotations

import json
import time
from pathlib import Path
from typing import Any, Callable, Optional


def file_size(path: Path) -> Optional[int]:
    """Tamanho do arquivo, ou None se ele sumiu do PC."""
    try:
        return path.stat().st_size
    except OSError:
        return None


def _insist(work: Callable[[], Any]) -> Any:
    """Tenta de novo por meio segundo quando o Windows recusa o acesso.

    Ele recusa trocar um arquivo que alguém está lendo (outra parte do
    Cartucho, o antivírus) e ler um que está sendo trocado. Dura milissegundos.
    """
    for _ in range(25):
        try:
            return work()
        except PermissionError:
            time.sleep(0.02)
    return work()


def read_json(path: Path) -> Any:
    return json.loads(_insist(lambda: path.read_text(encoding="utf-8")))


def write_json(path: Path, data: Any) -> bool:
    """Grava um JSON inteiro ou não grava nada.

    Escreve num arquivo ao lado e troca no final: se o PC desligar no meio,
    o arquivo antigo continua valendo. Devolve False se não deu para gravar,
    porque falta de permissão não pode parar a fila nem a janela.
    """
    try:
        path.parent.mkdir(parents=True, exist_ok=True)
        tmp = path.with_suffix(".tmp")
        tmp.write_text(json.dumps(data, indent=2, ensure_ascii=False), encoding="utf-8")
        _insist(lambda: tmp.replace(path))
        return True
    except OSError:
        return False
