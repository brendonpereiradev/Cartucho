"""O ritmo do envio pelo cabo, para o aviso de fim do DBI chegar ao PC.

O PC manda mais rápido do que o DBI instala. O que sobra fica na memória do
Switch, e depois do último byte o DBI passa um tempo calado, gravando. Medido
num Switch de verdade: se esse silêncio passa de uns 3 segundos, a resposta se
perde e o Windows ainda espera mais um minuto, mesmo com o jogo instalado.

Segurar os últimos bytes parado também derruba o envio. O que funciona é
mandar o começo na velocidade máxima e o final aos poucos, sem parar, durante o
tempo que o DBI precisa para alcançar.
"""

from __future__ import annotations

import time
from collections import deque
from pathlib import Path
from typing import Callable, Optional

MB = 1_000_000
# Quanto do arquivo o DBI instala por segundo, até ter medido. Os comprimidos
# (NSZ e XCZ) demoram mais porque ele ainda descompacta.
FIRST_GUESS = {False: 18.0 * MB, True: 6.0 * MB}
SLOWEST, FASTEST = 1.0 * MB, 40.0 * MB

FINAL_SPEED = 1.0 * MB  # por segundo, no final
FINAL_BLOCK = 64 * 1024  # blocos pequenos: o cabo nunca fica parado
LONGEST_FINAL = 90.0  # errar custa um minuto, então não vale segurar muito mais
LONGEST_PAUSE = 0.3

USUAL_ANSWER = 1.7  # segundos para responder quando não sobrou nada para gravar
LATE_ANSWER = 2.4  # daqui até os 3 segundos já é perto demais
WORTH_LEARNING = 30 * MB  # um arquivo menor não diz nada sobre a velocidade

# Quanto o DBI chega a guardar na memória sem ter gravado, com folga. Num
# arquivo bem maior que isso ela enche logo no começo e segue cheia até o fim.
MEMORY = 150 * MB
BIG = 2 * MEMORY
WINDOW = 5.0  # segundos de cada medida de velocidade


class Rhythm:
    """O que já se sabe da velocidade do DBI, de um arquivo para o outro."""

    def __init__(self, clock: Callable[[], float] = time.monotonic):
        self.clock = clock
        self.speeds = dict(FIRST_GUESS)
        self._found_limit = {False: False, True: False}

    def start(self, file: Path) -> FileRhythm:
        return FileRhythm(self, file.suffix.lower() in (".nsz", ".xcz"))

    def learn(self, sending: FileRhythm, answer: Optional[float]) -> None:
        """Ajusta a velocidade pela demora da resposta. None quando ela se perdeu."""
        kind = sending.compressed
        if not WORTH_LEARNING <= sending.total < BIG:
            return  # num arquivo grande, a velocidade vem do próprio envio
        speed = self.speeds[kind]
        if answer is None:
            speed *= 0.7
        elif answer > LATE_ANSWER:
            speed = min(speed * 0.95, sending.total / (sending.took + answer - USUAL_ANSWER))
        elif sending.slowed and not self._found_limit[kind]:
            speed *= 1.15  # sobrou folga: o próximo vai um pouco mais rápido
        if answer is None or answer > LATE_ANSWER:
            self._found_limit[kind] = True
        self.speeds[kind] = min(max(speed, SLOWEST), FASTEST)


class FileRhythm:
    """Diz, a cada bloco enviado, quanto esperar antes do próximo."""

    def __init__(self, owner: Rhythm, compressed: bool):
        self.owner = owner
        self.compressed = compressed
        self.total = 0
        self.took = 0.0  # segundos até o último bloco
        self._began: Optional[float] = None
        self._ready_at: Optional[float] = None  # quando o DBI deve alcançar o envio
        self._recent: deque[tuple[float, int]] = deque()

    @property
    def slowed(self) -> bool:
        return self._ready_at is not None

    def __call__(self, sent: int, total: int) -> float:
        now = self.owner.clock()
        if self._began is None:
            self._began = now
        self.total, self.took = total, now - self._began
        left = total - sent
        if left <= 0:
            return 0.0
        if self._ready_at is None:
            self._measure(self.took, sent)
            needs = min(self._needs(sent, total), LONGEST_FINAL)
            if left > needs * FINAL_SPEED:
                return 0.0
            self._ready_at = self.took + needs
        return min(max(self._ready_at - self.took, 0.0) * FINAL_BLOCK / left, LONGEST_PAUSE)

    def _needs(self, sent: int, total: int) -> float:
        """Segundos até o DBI terminar tudo."""
        if total < BIG:
            return total / self.owner.speeds[self.compressed] - self.took
        # Aqui o envio já anda na velocidade do DBI. Descobrir pelo tempo total
        # quanto está na memória erra feio: em 10 minutos, 3% já são 18 segundos.
        return (MEMORY + total - sent) / self._speed(sent)

    def _measure(self, now: float, sent: int) -> None:
        self._recent.append((now, sent))
        while len(self._recent) > 2 and now - self._recent[1][0] >= WINDOW:
            self._recent.popleft()

    def _speed(self, sent: int) -> float:
        """A menor entre a velocidade do envio todo e a dos últimos segundos."""
        since, had = self._recent[0]
        recent = (sent - had) / max(self.took - since, 0.001)
        return min(max(sent / max(self.took, 0.001), 1.0), max(recent, 1.0))
