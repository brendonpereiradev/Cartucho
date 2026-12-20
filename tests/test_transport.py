"""A fila funciona com qualquer meio de envio."""

from cartucho.client import CartuchoError, StoppedError
from cartucho.history import History
from cartucho.install import COPIED, FAILED, SENT, STOPPED, InstallState, run_queue
from cartucho.transport import Transport


class FakeTransport(Transport):
    host, port = "cabo", 0

    def __init__(self, answers=None, warning=None, back=True):
        self.answers = answers or {}  # nome -> lista do que acontece em cada tentativa
        self.warning = warning
        self.back = back
        self.calls = []

    def wait_ready(self, max_wait, should_stop=lambda: False, sleep=None, on_wait=None):
        self.calls.append("espera")
        if isinstance(self.back, Exception):
            raise self.back
        return self.back

    def check(self):
        self.calls.append("confere")
        return self.warning

    def send(self, file, progress, should_stop):
        self.calls.append(file.name)
        answer = self.answers.get(file.name, [None]).pop(0)
        if isinstance(answer, Exception):
            raise answer
        if progress:
            progress(file.stat().st_size, file.stat().st_size)
        return answer


def files(folder, *names):
    for name in names:
        (folder / name).write_bytes(b"x" * 10)
    return [folder / name for name in names]


def run(queue, transport, **options):
    seen = {}
    options.setdefault("log", lambda _: None)
    report = run_queue(queue, transport, retry_delay=0, sleep=lambda _: None,
                       on_status=lambda _i, f, text: seen.__setitem__(f.name, text), **options)
    return report, seen


def test_confere_uma_vez_e_manda_na_ordem(tmp_path):
    transport = FakeTransport(warning="cuidado")
    history, warnings = History(tmp_path / "h.jsonl"), []
    report, seen = run(files(tmp_path, "a.nsp", "b.nsp"), transport, history=history, on_warning=warnings.append)
    assert transport.calls == ["confere", "a.nsp", "b.nsp"] and warnings == ["cuidado"]
    assert report.ok and set(seen.values()) == {SENT}
    assert {e.host for e in history.load()} == {"cabo"}


def test_espera_voltar_e_repete(tmp_path):
    transport = FakeTransport({"a.nsp": [CartuchoError("caiu"), None]})
    report, seen = run(files(tmp_path, "a.nsp"), transport, reconnect_wait=5)
    assert transport.calls == ["confere", "a.nsp", "espera", "a.nsp"] and report.ok


def test_nao_voltou_falha_e_segue(tmp_path):
    transport = FakeTransport({"a.nsp": [CartuchoError("caiu")]}, back=CartuchoError("sumiu"))
    report, seen = run(files(tmp_path, "a.nsp", "b.nsp"), transport, reconnect_wait=5)
    assert seen == {"a.nsp": FAILED, "b.nsp": SENT}
    assert report.failed[0][1] == "sumiu"


def test_so_copiado_para_e_nao_anota(tmp_path):
    state = InstallState(tmp_path / "estado.json")
    transport = FakeTransport({"a.nsp": ["foi só copiado"]})
    report, seen = run(files(tmp_path, "a.nsp", "b.nsp"), transport, state=state)
    assert seen == {"a.nsp": COPIED, "b.nsp": STOPPED} and not state.done and not report.ok


def test_parar_no_meio(tmp_path):
    stop = []

    class Stopping(FakeTransport):
        def send(self, file, progress, should_stop):
            stop.append(True)
            raise StoppedError("parado")

    report, seen = run(files(tmp_path, "a.nsp", "b.nsp"), Stopping(), should_stop=lambda: bool(stop))
    assert set(seen.values()) == {STOPPED} and report.stopped
