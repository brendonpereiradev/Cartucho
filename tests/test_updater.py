"""Testes da atualização automática com um GitHub falso em 127.0.0.1."""

from __future__ import annotations

import hashlib
import json
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

import pytest

from cartucho import updater

LOCAL = frozenset({"127.0.0.1"})
NEW_EXE = b"MZ" + b"cartucho novo " * 5000


class FakeGitHub:
    def __init__(self):
        self.tag = "v9.0.0"
        self.exe = NEW_EXE
        self.sha = hashlib.sha256(NEW_EXE).hexdigest()
        self.status = 200
        self.with_assets = True
        self.rate_limited = False
        self.web_ok = True
        self.hits: list[str] = []
        fake = self

        class Handler(BaseHTTPRequestHandler):
            def log_message(self, *args):
                pass

            def do_GET(self):  # noqa: N802
                fake.hits.append(self.path)
                if self.path == "/api":
                    if fake.status != 200:
                        self.send_response(fake.status)
                        if fake.rate_limited:
                            self.send_header("X-RateLimit-Remaining", "0")
                        self.end_headers()
                        return
                    base = f"http://127.0.0.1:{fake.port}"
                    assets = []
                    if fake.with_assets:
                        assets = [
                            {"name": "Cartucho.exe", "browser_download_url": f"{base}/Cartucho.exe"},
                            {"name": "Cartucho.exe.sha256", "browser_download_url": f"{base}/Cartucho.exe.sha256"},
                        ]
                    body = json.dumps({"tag_name": fake.tag, "draft": False, "prerelease": False, "assets": assets})
                    self._send(body.encode())
                elif self.path == "/releases/latest" and fake.web_ok:
                    self.send_response(302)
                    self.send_header("Location", f"/releases/tag/{fake.tag}")
                    self.end_headers()
                elif self.path.startswith("/releases/tag/") and fake.web_ok:
                    self._send(b"<html>release</html>")
                elif self.path in ("/Cartucho.exe", f"/releases/download/{fake.tag}/Cartucho.exe"):
                    self._send(fake.exe)
                elif self.path in ("/Cartucho.exe.sha256", f"/releases/download/{fake.tag}/Cartucho.exe.sha256"):
                    self._send(f"{fake.sha}  Cartucho.exe\n".encode())
                else:
                    self.send_response(404)
                    self.end_headers()

            def _send(self, data: bytes):
                self.send_response(200)
                self.send_header("Content-Length", str(len(data)))
                self.end_headers()
                self.wfile.write(data)

        self.server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
        self.port = self.server.server_address[1]
        self.api = f"http://127.0.0.1:{self.port}/api"
        self.web = f"http://127.0.0.1:{self.port}/releases"
        threading.Thread(target=self.server.serve_forever, args=(0.02,), daemon=True).start()

    def close(self):
        self.server.shutdown()
        self.server.server_close()


@pytest.fixture
def github():
    fake = FakeGitHub()
    yield fake
    fake.close()


@pytest.fixture(autouse=True)
def quiet_log(tmp_path, monkeypatch):
    monkeypatch.setattr(updater, "LOG_FILE", tmp_path / "atualizacao.log")


def test_versions():
    assert updater.parse_version("v1.2.3") == (1, 2, 3)
    assert updater.parse_version("0.10.0") == (0, 10, 0)
    assert updater.parse_version("v1.2") is None
    assert updater.parse_version("latest") is None
    assert updater.is_newer((0, 10, 0), "0.9.9")
    assert not updater.is_newer((0, 3, 0), "0.3.0")
    assert not updater.is_newer((0, 2, 9), "0.3.0")


def test_check_finds_newer(github):
    release = updater.check(current="0.3.0", api_url=github.api, allowed_hosts=LOCAL)
    assert release is not None and release.version_text == "9.0.0"


def test_check_same_version_returns_none(github):
    github.tag = "v0.3.0"
    assert updater.check(current="0.3.0", api_url=github.api, allowed_hosts=LOCAL) is None


def test_private_repo_gives_clear_error(github):
    github.status = 404
    with pytest.raises(updater.UpdateError, match="privado"):
        updater.check(api_url=github.api, allowed_hosts=LOCAL)


def test_offline_gives_update_error():
    with pytest.raises(updater.UpdateError):
        updater.check(api_url="http://127.0.0.1:1/api", allowed_hosts=LOCAL, timeout=2)


def test_unknown_host_is_refused(github):
    with pytest.raises(updater.UpdateError, match="inesperado"):
        updater.check(api_url=github.api, allowed_hosts=frozenset({"api.github.com"}))


def test_download_checks_sha(github, tmp_path):
    release = updater.check(current="0.3.0", api_url=github.api, allowed_hosts=LOCAL)
    path = updater.download(release, tmp_path, allowed_hosts=LOCAL)
    assert path.read_bytes() == NEW_EXE
    assert not list(tmp_path.glob("*.part"))


def test_download_rejects_wrong_sha(github, tmp_path):
    github.sha = "0" * 64
    release = updater.check(current="0.3.0", api_url=github.api, allowed_hosts=LOCAL)
    with pytest.raises(updater.UpdateError, match="SHA-256"):
        updater.download(release, tmp_path, allowed_hosts=LOCAL)
    assert list(tmp_path.iterdir()) == []


def test_release_without_exe(github, tmp_path):
    github.with_assets = False
    release = updater.check(current="0.3.0", api_url=github.api, allowed_hosts=LOCAL)
    with pytest.raises(updater.UpdateError, match="Cartucho.exe"):
        updater.download(release, tmp_path, allowed_hosts=LOCAL)


def test_apply_and_cleanup(tmp_path):
    target = tmp_path / "Cartucho.exe"
    target.write_bytes(b"velho")
    new = tmp_path / "Cartucho-9.0.0.novo"
    new.write_bytes(b"novo")
    updater.apply(new, target)
    assert target.read_bytes() == b"novo"
    assert updater.old_path(target).read_bytes() == b"velho"
    assert not new.exists()
    updater.cleanup_old(target)
    assert not updater.old_path(target).exists()


def test_apply_rolls_back(tmp_path):
    target = tmp_path / "Cartucho.exe"
    target.write_bytes(b"velho")
    with pytest.raises(updater.UpdateError):
        updater.apply(tmp_path / "nao-existe.novo", target)
    assert target.read_bytes() == b"velho"


def test_window_updates_exe_and_relaunches(qtbot, github, tmp_path, monkeypatch):
    from cartucho.gui import MainWindow

    exe = tmp_path / "Cartucho.exe"
    exe.write_bytes(b"velho")
    launched: list[Path] = []
    quits: list[bool] = []
    monkeypatch.setattr(updater, "relaunch", lambda target: launched.append(target))
    window = MainWindow(tmp_path / "config.json")
    qtbot.addWidget(window)
    monkeypatch.setattr("cartucho.gui.QApplication.quit", lambda *_: quits.append(True))
    window.start_update_check(api_url=github.api, allowed_hosts=LOCAL, executable=exe)
    qtbot.waitUntil(lambda: bool(launched), timeout=10000)
    assert exe.read_bytes() == NEW_EXE
    assert launched == [exe] and quits == [True]


def test_window_waits_for_queue_before_updating(qtbot, github, tmp_path, monkeypatch):
    from cartucho.gui import MainWindow

    exe = tmp_path / "Cartucho.exe"
    exe.write_bytes(b"velho")
    monkeypatch.setattr(updater, "relaunch", lambda target: pytest.fail("não devia reabrir"))
    window = MainWindow(tmp_path / "config.json")
    qtbot.addWidget(window)
    window.install_page.running = True
    window.start_update_check(api_url=github.api, allowed_hosts=LOCAL, executable=exe)
    qtbot.waitUntil(lambda: window.pending_update is not None, timeout=10000)
    assert "quando você fechar" in window.update_line.text()
    assert exe.read_bytes() == b"velho"
    window.install_page.running = False
    window.close()
    assert exe.read_bytes() == NEW_EXE


def test_window_offline_opens_normally(qtbot, tmp_path):
    from cartucho.gui import MainWindow

    window = MainWindow(tmp_path / "config.json")
    qtbot.addWidget(window)
    window.start_update_check(api_url="http://127.0.0.1:1/api", allowed_hosts=LOCAL, executable=None)
    qtbot.waitUntil(lambda: window.update_line.isVisibleTo(window), timeout=10000)
    assert "Não deu" in window.update_line.text()


def test_window_from_source_only_warns(qtbot, github, tmp_path):
    from cartucho.gui import MainWindow

    window = MainWindow(tmp_path / "config.json")
    qtbot.addWidget(window)
    window.start_update_check(api_url=github.api, allowed_hosts=LOCAL, executable=None)
    qtbot.waitUntil(lambda: "9.0.0" in window.update_line.text(), timeout=10000)
    assert window.pending_update is None


def test_api_rate_limit_falls_back_to_releases_page(github, tmp_path):
    github.status = 403
    github.rate_limited = True
    release = updater.check(current="0.3.0", api_url=github.api, allowed_hosts=LOCAL, web_url=github.web)
    assert release is not None and release.version_text == "9.0.0"
    assert release.exe_url.endswith("/releases/download/v9.0.0/Cartucho.exe")
    path = updater.download(release, tmp_path, allowed_hosts=LOCAL)
    assert path.read_bytes() == NEW_EXE
    assert "limite" in updater.LOG_FILE.read_text(encoding="utf-8")


def test_fallback_same_version_returns_none(github):
    github.status = 403
    github.tag = "v0.3.0"
    assert updater.check(current="0.3.0", api_url=github.api, allowed_hosts=LOCAL, web_url=github.web) is None


def test_both_ways_failing_explains_both(github):
    github.status = 403
    github.rate_limited = True
    github.web_ok = False
    with pytest.raises(updater.UpdateError, match="limite.*página de releases"):
        updater.check(api_url=github.api, allowed_hosts=LOCAL, web_url=github.web)


def test_window_updates_even_with_api_blocked(qtbot, github, tmp_path, monkeypatch):
    from cartucho.gui import MainWindow

    github.status = 403
    github.rate_limited = True
    exe = tmp_path / "Cartucho.exe"
    exe.write_bytes(b"velho")
    launched: list[Path] = []
    monkeypatch.setattr(updater, "relaunch", lambda target: launched.append(target))
    window = MainWindow(tmp_path / "config.json")
    qtbot.addWidget(window)
    monkeypatch.setattr("cartucho.gui.QApplication.quit", lambda *_: None)
    window.start_update_check(api_url=github.api, allowed_hosts=LOCAL, executable=exe, web_url=github.web)
    qtbot.waitUntil(lambda: bool(launched), timeout=10000)
    assert exe.read_bytes() == NEW_EXE


def test_window_failure_links_to_releases(qtbot, tmp_path):
    from cartucho.gui import MainWindow

    window = MainWindow(tmp_path / "config.json")
    qtbot.addWidget(window)
    window.start_update_check(api_url="http://127.0.0.1:1/api", allowed_hosts=LOCAL, executable=None)
    qtbot.waitUntil(lambda: window.update_line.isVisibleTo(window), timeout=10000)
    assert updater.RELEASES_PAGE in window.update_line.text()
    assert window.update_line.openExternalLinks()
