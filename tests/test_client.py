import pytest

from cartucho.client import (
    CartuchoError,
    SwitchFTP,
    human_size,
    normalize_remote,
    parse_list_line,
    plan_uploads,
)


def connect(fake):
    return SwitchFTP(fake.host, port=fake.port, timeout=5)


def test_upload_um_arquivo_com_progresso(fake_switch, tmp_path):
    local = tmp_path / "homebrew.nro"
    data = b"x" * (3 * 1024 * 1024 + 17)
    local.write_bytes(data)
    calls = []

    with connect(fake_switch) as sw:
        remote = sw.upload(local, "/switch/apps", progress=lambda s, t: calls.append((s, t)))

    assert remote == "/switch/apps/homebrew.nro"
    assert (fake_switch.root / "switch" / "apps" / "homebrew.nro").read_bytes() == data
    assert calls[0] == (0, len(data))
    assert calls[-1] == (len(data), len(data))


def test_mkdir_cria_pastas_maes(fake_switch):
    with connect(fake_switch) as sw:
        sw.mkdir("/a/b/c")
        sw.mkdir("/a/b/c")  # de novo não dá erro
    assert (fake_switch.root / "a" / "b" / "c").is_dir()


def test_listdir_pastas_primeiro(fake_switch):
    (fake_switch.root / "Zeta").mkdir()
    (fake_switch.root / "alfa.txt").write_text("oi")
    (fake_switch.root / "beta").mkdir()
    with connect(fake_switch) as sw:
        entries = sw.listdir("/")
    assert [str(e) for e in entries] == ["beta/", "Zeta/", "alfa.txt"]
    assert entries[-1].size == 2


def test_listdir_sem_mlsd_usa_list(fake_switch):
    (fake_switch.root / "pasta").mkdir()
    (fake_switch.root / "arquivo.bin").write_bytes(b"123")
    with connect(fake_switch) as sw:
        entries = sw._list_list("/")
    names = {e.name: e for e in entries}
    assert names["pasta"].is_dir
    assert names["arquivo.bin"].size == 3


def test_upload_many_mantem_estrutura_de_pasta(fake_switch, tmp_path):
    pasta = tmp_path / "Mods"
    (pasta / "romfs").mkdir(parents=True)
    (pasta / "romfs" / "a.bin").write_bytes(b"a")
    (pasta / "b.bin").write_bytes(b"b")
    solto = tmp_path / "solto.txt"
    solto.write_text("s")

    with connect(fake_switch) as sw:
        sent = sw.upload_many([pasta, solto], "/destino")

    assert sorted(sent) == [
        "/destino/Mods/b.bin",
        "/destino/Mods/romfs/a.bin",
        "/destino/solto.txt",
    ]
    assert (fake_switch.root / "destino" / "Mods" / "romfs" / "a.bin").read_bytes() == b"a"


def test_remove(fake_switch):
    (fake_switch.root / "lixo.txt").write_text("x")
    with connect(fake_switch) as sw:
        sw.remove("/lixo.txt")
    assert not (fake_switch.root / "lixo.txt").exists()


def test_erro_de_conexao_amigavel():
    with pytest.raises(CartuchoError, match="Não consegui conectar"):
        SwitchFTP("127.0.0.1", port=1, timeout=2).connect()


def test_arquivo_local_inexistente(fake_switch, tmp_path):
    with connect(fake_switch) as sw:
        with pytest.raises(CartuchoError, match="não encontrado"):
            sw.upload(tmp_path / "nao_existe.nsp", "/")


@pytest.mark.parametrize(
    "entrada, esperado",
    [("", "/"), ("/", "/"), ("jogos", "/jogos"), ("\\jogos\\sub\\", "/jogos/sub"), ("/a/../b", "/b")],
)
def test_normalize_remote(entrada, esperado):
    assert normalize_remote(entrada) == esperado


def test_parse_list_line():
    entry = parse_list_line("drwxrwxrwx 1 owner group 0 Jan 1 00:00 Nintendo")
    assert entry.is_dir and entry.name == "Nintendo"
    entry = parse_list_line("-rw-rw-rw- 1 owner group 4096 Jan 1 00:00 nome com espaço.txt")
    assert not entry.is_dir and entry.size == 4096 and entry.name == "nome com espaço.txt"
    assert parse_list_line("total 0") is None


def test_plan_uploads_inexistente(tmp_path):
    with pytest.raises(CartuchoError):
        plan_uploads([tmp_path / "nada"], "/")


def test_human_size():
    assert human_size(512) == "512 B"
    assert human_size(1536) == "1.5 KB"
    assert human_size(5 * 1024**3) == "5.0 GB"
    assert human_size(None) == "-"
