"""Barra de progresso simples para o terminal, sem dependências."""

from __future__ import annotations

import shutil
import sys
import time
from typing import TextIO

from .client import human_size


class ProgressBar:
    """Mostra ``nome [#####.....] 50%  12.3 MB/24.6 MB  5.1 MB/s``."""

    def __init__(self, label: str, stream: TextIO = sys.stderr, min_interval: float = 0.1):
        self.label = label
        self.stream = stream
        self.min_interval = min_interval
        self.start = time.monotonic()
        self._last_draw = 0.0
        self._done = False

    def __call__(self, sent: int, total: int) -> None:
        now = time.monotonic()
        finished = total == 0 or sent >= total
        if not finished and now - self._last_draw < self.min_interval:
            return
        self._last_draw = now
        self._draw(sent, total, now)
        if finished and not self._done:
            self._done = True
            self.stream.write("\n")
            self.stream.flush()

    def _draw(self, sent: int, total: int, now: float) -> None:
        fraction = 1.0 if total == 0 else min(sent / total, 1.0)
        elapsed = max(now - self.start, 1e-6)
        speed = sent / elapsed
        info = f" {fraction * 100:5.1f}%  {human_size(sent)}/{human_size(total)}  {human_size(speed)}/s"
        width = shutil.get_terminal_size((80, 20)).columns
        label = self.label if len(self.label) <= 30 else self.label[:27] + "..."
        bar_width = max(10, width - len(label) - len(info) - 4)
        filled = int(bar_width * fraction)
        bar = "#" * filled + "." * (bar_width - filled)
        self.stream.write(f"\r{label} [{bar}]{info}")
        self.stream.flush()
