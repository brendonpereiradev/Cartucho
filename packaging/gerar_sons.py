"""Gera os sons do Cartucho em src/cartucho/sounds: python packaging/gerar_sons.py

São feitos aqui, nota por nota, só com a biblioteca do Python. Todos são curtos
e baixos: avisam sem assustar. As notas saem da mesma escala (ré maior), para
soarem como uma família.
"""

from __future__ import annotations

import math
import random
import struct
import wave
from pathlib import Path

RATE = 44_100
FOLDER = Path(__file__).resolve().parent.parent / "src" / "cartucho" / "sounds"
D4, A4, D5, FS5, A5, D6 = 293.66, 440.0, 587.33, 739.99, 880.0, 1174.66
# As partes de uma tecla de madeira: (vezes a nota, volume, quanto dura)
WOOD = ((1.0, 1.0, 1.0), (3.93, 0.22, 0.35), (9.2, 0.06, 0.15))


def note(pitch: float, length: float, volume: float) -> list[float]:
    """Uma nota batida, que some sozinha. ``length`` é o tempo até quase sumir."""
    result = []
    for index in range(int(length * RATE)):
        at = index / RATE
        attack = min(at / 0.003, 1.0)
        value = sum(
            part * math.exp(-at * 5.5 / (length * lasts)) * math.sin(2 * math.pi * pitch * times * at)
            for times, part, lasts in WOOD
        )
        result.append(value * attack * volume)
    return result


def click(length: float, volume: float, dull: float) -> list[float]:
    """Um estalo seco. ``dull`` de 0 (agudo) a 1 (abafado)."""
    noise, soft, result = random.Random(7), 0.0, []
    for index in range(int(length * RATE)):
        soft += (noise.uniform(-1, 1) - soft) * (1 - dull)
        result.append(soft * volume * math.exp(-index / RATE * 6 / length))
    return result


def mix(*parts: tuple[float, list[float]]) -> list[float]:
    """Junta os sons, cada um começando no seu tempo (segundos)."""
    result = [0.0] * max(int(start * RATE) + len(sound) for start, sound in parts)
    for start, sound in parts:
        offset = int(start * RATE)
        for index, value in enumerate(sound):
            result[offset + index] += value
    fade = int(0.01 * RATE)  # termina em zero, sem estalo
    for index in range(fade):
        result[-1 - index] *= index / fade
    return result


SOUNDS = {
    "tap": mix((0, click(0.012, 0.10, 0.6)), (0, note(D6, 0.05, 0.035))),
    "add": mix((0, note(D5, 0.12, 0.10)), (0.06, note(A5, 0.16, 0.10))),
    "start": mix((0, note(A4, 0.16, 0.13)), (0.08, note(D5, 0.26, 0.13))),
    # Dois estalos e uma nota: algo encaixou.
    "connect": mix(
        (0, click(0.014, 0.20, 0.45)), (0.055, click(0.022, 0.30, 0.25)), (0.055, note(D4 / 2, 0.09, 0.20)),
        (0.07, note(A5, 0.34, 0.12)),
    ),
    "disconnect": mix((0, click(0.02, 0.22, 0.5)), (0, note(D4 / 2, 0.08, 0.16)), (0.03, note(D5, 0.24, 0.10))),
    "done": mix(
        (0, note(D5, 0.34, 0.13)), (0.11, note(FS5, 0.36, 0.13)), (0.22, note(A5, 0.4, 0.13)), (0.33, note(D6, 0.75, 0.13)),
    ),
    "attention": mix((0, note(FS5, 0.28, 0.15)), (0.16, note(A4, 0.5, 0.17))),
}


def save(name: str, sound: list[float]) -> Path:
    path = FOLDER / f"{name}.wav"
    with wave.open(str(path), "wb") as file:
        file.setnchannels(1)
        file.setsampwidth(2)
        file.setframerate(RATE)
        file.writeframes(b"".join(struct.pack("<h", round(max(-1.0, min(1.0, value)) * 32767)) for value in sound))
    return path


if __name__ == "__main__":
    FOLDER.mkdir(exist_ok=True)
    for name, sound in SOUNDS.items():
        path = save(name, sound)
        peak = max(abs(value) for value in sound)
        print(f"{path.name:16} {len(sound) / RATE:.2f} s  pico {peak:.2f}  {path.stat().st_size // 1024} KB")
