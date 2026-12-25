"""O que um jogo instala, lido só do índice do arquivo.

Todo NSP, NSZ, XCI ou XCZ traz pelo menos um conteúdo ``.cnmt.nca``, a lista
do que faz parte daquele jogo, atualização ou DLC. O Switch só guarda esse
conteúdo na pasta ``registered`` quando a instalação termina. Então achar ele
lá é a prova de que o jogo entrou, mesmo que o DBI não tenha respondido.

O nome do ticket (``.tik``) termina com a geração da chave que abre o jogo, e
cada geração nasceu com uma versão do sistema do Switch. Num sistema mais antigo
o console não tem a chave, e o DBI recusa o jogo depois de receber tudo.
"""

from __future__ import annotations

import hashlib
import re
import struct
from pathlib import Path
from typing import BinaryIO

_CONTENT = re.compile(r"([0-9a-f]{32})(\.cnmt)?\.nc[az]", re.IGNORECASE)
_TICKET = re.compile(r"[0-9a-f]{30}([0-9a-f]{2})\.tik", re.IGNORECASE)
_MAX_ENTRIES = 20_000
_MAX_NAMES = 4 << 20
# Tamanho de cada linha do índice: nos NSP é o PFS0, nos XCI é o HFS0.
_ENTRY_SIZE = {b"PFS0": 24, b"HFS0": 64}

# Geração da chave -> sistema em que ela apareceu (switchbrew.org/wiki/NCA). As
# mais antigas ficam de fora: praticamente todo Switch já passou delas.
SYSTEMS = {
    0x10: "16.0.0", 0x11: "17.0.0", 0x12: "18.0.0", 0x13: "19.0.0",
    0x14: "20.0.0", 0x15: "21.0.0", 0x16: "22.0.0", 0x17: "23.0.0",
}


def content_ids(file: Path) -> tuple[list[str], list[str]]:
    """Os ids dos índices (``.cnmt.nca``) e os dos outros conteúdos do arquivo.

    Vazios se não deu para ler. Entre os outros pode haver pedaços que o DBI
    não instala (os deltas de uma atualização), então a falta deles não prova
    nada; a do índice, sim.
    """
    found = [match for match in map(_CONTENT.fullmatch, _names(file)) if match]
    return [m[1].lower() for m in found if m[2]], [m[1].lower() for m in found if not m[2]]


def key_generation(file: Path) -> int:
    """A geração da chave que o jogo pede, ou 0 se o arquivo não diz."""
    return max((int(match[1], 16) for match in map(_TICKET.fullmatch, _names(file)) if match), default=0)


def system_needed(generation: int, current: str = "") -> str:
    """O sistema que falta para o jogo: "23.0.0 ou mais novo". Vazio quando não há o que avisar.

    ``current`` é o do Switch, quando se sabe. Se ele já basta, não há aviso.
    """
    newest = max(SYSTEMS)
    if generation not in SYSTEMS and generation <= newest:
        return ""
    known, wanted = _numbers(current), _numbers(SYSTEMS[min(generation, newest)])
    if known and (known >= wanted if generation <= newest else known[0] > wanted[0]):
        return ""
    return f"{SYSTEMS[generation]} ou mais novo" if generation in SYSTEMS else f"mais novo que o {SYSTEMS[newest]}"


def _numbers(version: str) -> tuple[int, ...]:
    """"22.5.0" -> (22, 5, 0). Vazio se não parece uma versão."""
    return tuple(map(int, version.split("."))) if re.fullmatch(r"\d+\.\d+\.\d+", version) else ()


def _names(file: Path) -> list[str]:
    """Os nomes do que há dentro do arquivo. Nenhum se não deu para ler."""
    try:
        with open(file, "rb") as handle:
            return list(_index(handle, 0)[0] if handle.read(4) == b"PFS0" else _card_names(handle))
    except (OSError, ValueError, struct.error):
        return []


def registered_folder(content_id: str) -> str:
    """A pasta de ``registered`` onde o Switch guarda esse conteúdo."""
    return f"000000{hashlib.sha256(bytes.fromhex(content_id)).hexdigest()[:2]}"


def _card_names(handle: BinaryIO) -> dict[str, int]:
    """Os nomes da partição ``secure`` de um cartucho (XCI)."""
    handle.seek(0x100)
    if handle.read(4) != b"HEAD":
        raise ValueError("não é um XCI")
    handle.seek(0x130)
    partitions, data = _index(handle, struct.unpack("<Q", handle.read(8))[0])
    return _index(handle, data + partitions["secure"])[0] if "secure" in partitions else {}


def _index(handle: BinaryIO, start: int) -> tuple[dict[str, int], int]:
    """Os nomes de um PFS0 ou HFS0, com a posição de cada um, e onde os dados começam."""
    handle.seek(start)
    magic, count, names_size = struct.unpack("<4sII", handle.read(12))
    if magic not in _ENTRY_SIZE or count > _MAX_ENTRIES or names_size > _MAX_NAMES:
        raise ValueError("índice inválido")
    handle.seek(start + 16)
    entry_size = _ENTRY_SIZE[magic]
    entries, names = handle.read(count * entry_size), handle.read(names_size)
    found = {}
    for position in range(0, count * entry_size, entry_size):
        offset, _, name_at = struct.unpack_from("<QQI", entries, position)
        name = names[name_at:].split(b"\0", 1)[0].decode("utf-8", "replace")
        found[name] = offset
    return found, start + 16 + len(entries) + len(names)
