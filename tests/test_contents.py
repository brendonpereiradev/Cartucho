"""Leitura do índice dos arquivos de jogo."""

import pytest

from cartucho.contents import content_ids, registered_folder
from packages import nsp, xci

A, B = "502a8bd9921d8a1322888518c49711e4", "29632fd62c7863bb616d8d0ea7e1aec9"
FILES = {
    f"{'1' * 32}.nca": b"jogo",
    f"{'2' * 32}.ncz": b"comprimido",
    f"{A}.cnmt.nca": b"indice",
    f"{A}.cnmt.xml": b"<xml/>",
    f"{B.upper()}.cnmt.nca": b"outro",
    "0100.tik": b"t",
}


@pytest.mark.parametrize("build", [nsp, xci])
def test_acha_os_indices_do_jogo(tmp_path, build):
    file = tmp_path / "Jogo.bin"
    file.write_bytes(build(FILES))
    assert content_ids(file) == ([A, B], ["1" * 32, "2" * 32])


@pytest.mark.parametrize("data", [
    b"", b"PFS0", b"PFS0" + b"\xff" * 40, b"x" * 0x200, nsp(FILES)[:60], xci(FILES)[:0xF010], xci({})[:0x134],
])
def test_arquivo_estranho_nao_quebra(tmp_path, data):
    file = tmp_path / "Jogo.nsp"
    file.write_bytes(data)
    assert content_ids(file) == ([], [])
    assert content_ids(tmp_path / "sumiu.nsp") == ([], [])


def test_pasta_onde_o_switch_guarda():
    # Conferido num Switch de verdade: Undertale, atualização 131072.
    assert registered_folder(A) == "000000c9"
