"""Tamanhos, tempos e plurais do jeito que aparecem na janela (pt-BR)."""

from __future__ import annotations

from typing import Optional


def human_size(num: Optional[float]) -> str:
    """1536 -> '1,5 KB'."""
    if num is None:
        return "-"
    for unit in ("B", "KB", "MB", "GB"):
        if abs(num) < 1024 or unit == "GB":
            break
        num /= 1024
    return f"{num:.0f} B" if unit == "B" else f"{num:.1f} {unit}".replace(".", ",")


def human_duration(seconds: float) -> str:
    """125 -> '2min 05s'."""
    seconds = int(round(seconds))
    if seconds < 60:
        return f"{seconds}s"
    minutes, seconds = divmod(seconds, 60)
    if minutes < 60:
        return f"{minutes}min {seconds:02d}s"
    hours, minutes = divmod(minutes, 60)
    return f"{hours}h {minutes:02d}min"


def plural(count: int, one: str, many: Optional[str] = None) -> str:
    """plural(1, 'arquivo') -> '1 arquivo'; plural(3, 'arquivo') -> '3 arquivos'."""
    return f"{count} {one if count == 1 else many or one + 's'}"
