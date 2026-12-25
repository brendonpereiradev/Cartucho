import json

import pytest

from cartucho.client import CartuchoError
from cartucho.install import InstallState, Pace, find_installables, install_queue, run_queue, wait_for_switch
from cartucho.transport import Transport


def make_games(tmp_path):
    pasta = tmp_path / "Jogos"
    (pasta / "sub").mkdir(parents=True)
    (pasta / "A.nsp").write_bytes(b"a" * 100)
    (pasta / "sub" / "B.NSZ").write_bytes(b"b" * 50)
    (pasta / "leia.txt").write_text("ignorado")
    return pasta


def test_find_installables_filtra_extensoes(tmp_path):
    pasta = make_games(tmp_path)
    found = find_installables([pasta, pasta / "A.nsp"])
    assert [f.name for f in found] == ["A.nsp", "B.NSZ"]


def test_find_installables_recusa_outro_formato(tmp_path):
    arquivo = tmp_path / "foto.jpg"
    arquivo.write_bytes(b"x")
    with pytest.raises(CartuchoError, match="não é NSP"):
        find_installables([arquivo])


def test_install_queue_envia_e_lembra(fake_switch, tmp_path):
    pasta = make_games(tmp_path)
    files = find_installables([pasta])
    state_file = tmp_path / "estado" / "instalados.json"
    logs = []

    report = install_queue(
        files,
        host=fake_switch.host,
        port=fake_switch.port,
        state=InstallState(state_file),
        timeout=5,
        log=logs.append,
    )

    assert report.ok and len(report.installed) == 2
    assert (fake_switch.root / "A.nsp").read_bytes() == b"a" * 100
    assert "B.nsz" in [sent.name for sent in fake_switch.root.iterdir()]  # a extensão vai em minúsculas
    saved = json.loads(state_file.read_text(encoding="utf-8"))
    assert set(saved) == {"A.nsp|100", "B.NSZ|50"}

    # Segunda rodada: tudo já instalado, nada é reenviado.
    (fake_switch.root / "A.nsp").unlink()
    report = install_queue(
        files,
        host=fake_switch.host,
        port=fake_switch.port,
        state=InstallState(state_file),
        timeout=5,
        log=logs.append,
    )
    assert len(report.skipped) == 2 and not report.installed
    assert not (fake_switch.root / "A.nsp").exists()


def test_install_queue_tenta_de_novo_e_registra_falha(tmp_path):
    pasta = make_games(tmp_path)
    files = find_installables([pasta])
    sleeps = []
    report = install_queue(
        files,
        host="127.0.0.1",
        port=1,
        retries=2,
        retry_delay=7,
        timeout=2,
        log=lambda _: None,
        sleep=sleeps.append,
    )
    assert len(report.failed) == 2 and not report.ok
    assert sleeps == [7, 7]


def test_wait_for_switch_desiste(tmp_path):
    with pytest.raises(CartuchoError, match="Run FTP server"):
        wait_for_switch("127.0.0.1", 1, max_wait=0, sleep=lambda _: None)


def test_wait_for_switch_conecta(fake_switch):
    wait_for_switch(fake_switch.host, fake_switch.port, max_wait=0)


def test_ordem_base_atualizacao_dlc_por_title_id(tmp_path):
    from cartucho.install import order_queue

    nomes = [
        "Jogo A [0100AAAA00001001][v0].nsp",  # DLC 1 do jogo A
        "Jogo A [0100AAAA00000800][v65536].nsp",  # atualização do A
        "Jogo B [0100BBBB00000000][v0].nsp",  # base do B
        "Jogo A [0100AAAA00001002][v0].nsp",  # DLC 2 do A
        "Jogo A [0100AAAA00000000][v0].nsp",  # base do A
        "Jogo B [0100BBBB00000800][v131072].nsp",  # atualização do B
    ]
    files = []
    for nome in nomes:
        f = tmp_path / nome
        f.write_bytes(b"x")
        files.append(f)

    ordem = [f.name for f in order_queue(files)]
    assert ordem == [
        "Jogo A [0100AAAA00000000][v0].nsp",
        "Jogo A [0100AAAA00000800][v65536].nsp",
        "Jogo A [0100AAAA00001001][v0].nsp",
        "Jogo A [0100AAAA00001002][v0].nsp",
        "Jogo B [0100BBBB00000000][v0].nsp",
        "Jogo B [0100BBBB00000800][v131072].nsp",
    ]


def test_classify_sem_title_id_usa_palavras(tmp_path):
    from cartucho.install import BASE, DLC, UPDATE, classify

    assert classify(tmp_path / "Meu Jogo.nsp").kind == BASE
    assert classify(tmp_path / "Meu Jogo [UPD].nsp").kind == UPDATE
    assert classify(tmp_path / "Meu_Jogo_Update_v2.nsp").kind == UPDATE
    assert classify(tmp_path / "Meu Jogo (DLC).nsp").kind == DLC
    item = classify(tmp_path / "X [01007EF00011F001].nsz")
    assert item.kind == DLC and item.base_id == 0x01007EF00011E000


def test_find_installables_ordena_pasta_do_jogo(tmp_path):
    pasta = tmp_path / "Meu Jogo"
    pasta.mkdir()
    for nome in ["Meu Jogo DLC.nsp", "Meu Jogo Update.nsp", "Meu Jogo.nsp"]:
        (pasta / nome).write_bytes(b"x")
    assert [f.name for f in find_installables([pasta])] == [
        "Meu Jogo.nsp",
        "Meu Jogo Update.nsp",
        "Meu Jogo DLC.nsp",
    ]


def test_registro_conta_inicio_e_fim_de_cada_envio(fake_switch, tmp_path):
    files = find_installables([make_games(tmp_path)])
    logs = []
    install_queue(files, host=fake_switch.host, port=fake_switch.port, state=InstallState(None), log=logs.append)
    assert f"[1/2] A.nsp: enviando 100 B ({fake_switch.host})." in logs
    assert any(line.startswith("[1/2] A.nsp: enviado para instalação em ") for line in logs)


def test_registro_mostra_o_ritmo():
    now, logs, seen = [100.0], [], []
    pace = Pace("[1/1] A.nsp", logs.append, lambda *args: seen.append(args), clock=lambda: now[0])
    mega = 1 << 20
    for second, sent in ((0, 0), (299, 900), (300, 1200), (301, 1204), (600, 1800)):
        now[0] = 100 + second
        pace(sent * mega, 2400 * mega)
    assert logs == [
        "[1/1] A.nsp: 1,2 GB de 2,3 GB, 4,0 MB/s.",  # 1200 MB em 300 s
        "[1/1] A.nsp: 1,8 GB de 2,3 GB, 2,0 MB/s.",  # só os 300 s seguintes
    ]
    assert pace.summary() == ""  # ainda não saiu tudo do PC
    now[0] = 900
    pace(2400 * mega, 2400 * mega)
    now[0] = 912
    assert pace.summary() == " em 13min 20s (3,0 MB/s), mais 12s gravando no Switch"
    assert len(seen) == 6


def test_registro_diz_por_que_caiu(tmp_path):
    class Falls(Transport):
        host = "cabo USB"
        tries = 0

        def wait_ready(self, *args, **kwargs):
            return True

        def send(self, file, progress, should_stop):
            self.tries += 1
            if self.tries == 1:
                raise CartuchoError("O Switch demorou demais.")

    logs = []
    files = find_installables([make_games(tmp_path)])[:1]
    run_queue(files, Falls(), state=InstallState(None), log=logs.append, sleep=lambda _: None, reconnect_wait=1)
    assert "[1/1] A.nsp: caiu na tentativa 1 de 3. O Switch demorou demais. Esperando o DBI voltar." in logs
