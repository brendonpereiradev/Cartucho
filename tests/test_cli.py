from cartucho.cli import main
from cartucho.serve import dbi_config_line, make_server


def args(fake, *rest):
    return ["--host", fake.host, "--port", str(fake.port), "--timeout", "5", *rest]


def test_cli_put_ls_mkdir_rm(fake_switch, tmp_path, capsys):
    arquivo = tmp_path / "save.bin"
    arquivo.write_bytes(b"123")

    assert main(args(fake_switch, "mkdir", "/backups")) == 0
    assert main(args(fake_switch, "put", str(arquivo), "--dest", "/backups", "-q")) == 0
    assert (fake_switch.root / "backups" / "save.bin").read_bytes() == b"123"

    capsys.readouterr()
    assert main(args(fake_switch, "ls", "/backups")) == 0
    assert "save.bin" in capsys.readouterr().out

    assert main(args(fake_switch, "rm", "/backups/save.bin")) == 0
    assert not (fake_switch.root / "backups" / "save.bin").exists()


def test_cli_info(fake_switch, capsys):
    assert main(args(fake_switch, "info")) == 0
    assert "Conectado" in capsys.readouterr().out


def test_cli_install(fake_switch, tmp_path, capsys):
    jogo = tmp_path / "Jogo.nsp"
    jogo.write_bytes(b"n" * 10)
    state = tmp_path / "estado.json"
    code = main(args(fake_switch, "install", str(jogo), "--state", str(state), "-q"))
    assert code == 0
    assert (fake_switch.root / "Jogo.nsp").exists()
    assert "1 enviado" in capsys.readouterr().out


def test_cli_install_dry_run_nao_precisa_de_host(tmp_path, capsys, monkeypatch):
    monkeypatch.delenv("CARTUCHO_HOST", raising=False)
    jogo = tmp_path / "Jogo.xci"
    jogo.write_bytes(b"x")
    assert main(["install", str(jogo), "--dry-run", "--state", str(tmp_path / "s.json")]) == 0
    assert "Jogo.xci" in capsys.readouterr().out


def test_cli_erro_de_conexao(capsys):
    assert main(["--host", "127.0.0.1", "--port", "1", "--timeout", "2", "info"]) == 1
    assert "Erro" in capsys.readouterr().err


def test_serve_lista_pasta(tmp_path):
    import threading
    import urllib.request

    (tmp_path / "Jogo.nsp").write_bytes(b"x")
    server = make_server(tmp_path, port=0, bind="127.0.0.1")
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    try:
        port = server.server_address[1]
        html = urllib.request.urlopen(f"http://127.0.0.1:{port}/", timeout=5).read().decode()
        assert "Jogo.nsp" in html
    finally:
        server.shutdown()
        server.server_close()


def test_dbi_config_line():
    assert dbi_config_line("192.168.0.10", 8000) == "Cartucho=ApacheHTTP|http://192.168.0.10:8000/"
