"""Histórico de envios para o DBI.

Cada arquivo mandado vira uma linha em ``~/.cartucho/historico.jsonl``:
quando foi, o arquivo, o tamanho, quanto tempo levou, quantas tentativas e
se terminou bem. Uma linha por envio (JSON Lines), fácil de abrir num
editor de texto e de ler depois para achar o que falhou.
"""

from __future__ import annotations

import json
import time
from dataclasses import asdict, dataclass
from pathlib import Path
from typing import Optional

DEFAULT_HISTORY_FILE = Path.home() / ".cartucho" / "historico.jsonl"

OK = "enviado"
FAILED = "falhou"


@dataclass
class Entry:
    quando: str  # data e hora local, AAAA-MM-DD HH:MM:SS
    arquivo: str  # só o nome
    caminho: str
    tamanho: int  # bytes
    segundos: float
    resultado: str  # "enviado" ou "falhou"
    tentativas: int = 1
    host: str = ""
    porta: int = 0
    erro: str = ""

    @property
    def ok(self) -> bool:
        return self.resultado == OK

    @property
    def speed(self) -> Optional[float]:
        """Bytes por segundo, só quando o envio terminou bem."""
        if not self.ok or self.segundos <= 0:
            return None
        return self.tamanho / self.segundos


class History:
    def __init__(self, path: Optional[Path] = DEFAULT_HISTORY_FILE):
        self.path = path

    def add(self, entry: Entry) -> None:
        if not self.path:
            return
        try:
            self.path.parent.mkdir(parents=True, exist_ok=True)
            with self.path.open("a", encoding="utf-8") as fh:
                fh.write(json.dumps(asdict(entry), ensure_ascii=False) + "\n")
        except OSError:
            pass  # Sem permissão para gravar não deve parar a fila.

    def record(
        self,
        file: Path,
        size: int,
        seconds: float,
        ok: bool,
        attempts: int,
        host: str,
        port: int,
        error: str = "",
    ) -> Entry:
        entry = Entry(
            quando=time.strftime("%Y-%m-%d %H:%M:%S"),
            arquivo=file.name,
            caminho=str(file),
            tamanho=size,
            segundos=round(seconds, 1),
            resultado=OK if ok else FAILED,
            tentativas=attempts,
            host=host,
            porta=port,
            erro=error,
        )
        self.add(entry)
        return entry

    def load(self, limit: int = 1000) -> list[Entry]:
        """Envios mais recentes primeiro. Linhas quebradas são ignoradas."""
        if not self.path or not self.path.exists():
            return []
        entries: list[Entry] = []
        fields = set(Entry.__dataclass_fields__)
        try:
            lines = self.path.read_text(encoding="utf-8").splitlines()
        except OSError:
            return []
        for line in reversed(lines):
            if len(entries) >= limit:
                break
            try:
                data = json.loads(line)
                if not isinstance(data, dict):
                    continue
                entry = Entry(**{k: v for k, v in data.items() if k in fields})
            except (ValueError, TypeError):
                continue
            # Linha editada na mão com tipos errados quebraria a tela.
            if not (
                isinstance(entry.quando, str)
                and isinstance(entry.arquivo, str)
                and isinstance(entry.caminho, str)
                and isinstance(entry.tamanho, int)
                and isinstance(entry.segundos, (int, float))
                and isinstance(entry.resultado, str)
            ):
                continue
            entries.append(entry)
        return entries


def human_duration(seconds: float) -> str:
    seconds = int(round(seconds))
    if seconds < 60:
        return f"{seconds}s"
    minutes, seconds = divmod(seconds, 60)
    if minutes < 60:
        return f"{minutes}min {seconds:02d}s"
    hours, minutes = divmod(minutes, 60)
    return f"{hours}h {minutes:02d}min"
