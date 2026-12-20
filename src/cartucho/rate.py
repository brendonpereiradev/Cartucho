"""Velocidade recente do envio e tempo que falta."""

from __future__ import annotations

from collections import deque
from typing import Optional


class RateMeter:
    """Média dos últimos segundos.

    A média desde o começo demora a reagir quando o Wi-Fi piora ou melhora;
    a janela curta acompanha a velocidade de agora sem ficar pulando.
    """

    def __init__(self, window: float = 10, minimum: float = 1):
        self.window = window
        self.minimum = minimum
        self._samples: deque[tuple[float, int]] = deque()

    def reset(self) -> None:
        self._samples.clear()

    def add(self, now: float, sent: int) -> None:
        # Um arquivo novo (ou repetido) recomeça do zero.
        if self._samples and sent < self._samples[-1][1]:
            self.reset()
        self._samples.append((now, sent))
        while len(self._samples) > 2 and now - self._samples[0][0] > self.window:
            self._samples.popleft()

    @property
    def speed(self) -> Optional[float]:
        """Bytes por segundo, ou None enquanto há pouco para medir."""
        if len(self._samples) < 2:
            return None
        (start, first), (end, last) = self._samples[0], self._samples[-1]
        if end - start < self.minimum or last <= first:
            return None
        return (last - first) / (end - start)

    def eta(self, remaining: int) -> Optional[float]:
        speed = self.speed
        return max(remaining, 0) / speed if speed else None
