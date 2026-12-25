"""Arquivos de jogo de mentira, com o índice igual ao dos de verdade."""

import struct


def _index(magic, files, entry):
    names, rows, offset = b"", b"", 0
    for name, data in files.items():
        rows += entry(offset, len(data), len(names))
        names += name.encode() + b"\0"
        offset += len(data)
    names += b"\0" * (-len(names) % 16)
    return struct.pack("<4sIII", magic, len(files), len(names), 0) + rows + names + b"".join(files.values())


def nsp(files):
    return _index(b"PFS0", files, lambda offset, size, name: struct.pack("<QQII", offset, size, name, 0))


def hfs0(files):
    return _index(b"HFS0", files, lambda offset, size, name: struct.pack("<QQII40x", offset, size, name, 0))


def xci(files):
    card = bytearray(0xF000)
    card[0x100:0x104] = b"HEAD"
    card[0x130:0x138] = struct.pack("<Q", 0xF000)
    return bytes(card) + hfs0({"update": hfs0({}), "normal": hfs0({"x.nca": b"1"}), "secure": hfs0(files)})
