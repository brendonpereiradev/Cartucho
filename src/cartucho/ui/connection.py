"""O painel da conexão: por onde os jogos vão e se dá para mandar.

* **Rede**: o IP do Switch, com Procurar e Testar.
* **Cabo USB**: olha o cabo sozinho e deixa escolher onde o DBI instala.
"""

from __future__ import annotations

from typing import TYPE_CHECKING, Optional

from PySide6.QtCore import QObject, Qt, Signal
from PySide6.QtWidgets import QHBoxLayout, QLineEdit, QVBoxLayout, QWidget

from .. import mtp
from ..client import PROBE_BAD_HOST, PROBE_CLOSED, PROBE_NO_ROUTE, PROBE_OK, clean_host, probe
from ..discover import different_networks
from ..ftp_transport import copy_warning, installs_here, only_copies
from ..install import OnSwitch
from ..settings import CABLE, NETWORK
from ..text import human_size
from .theme import font
from .widgets import Choice, Status, background, button, label

if TYPE_CHECKING:
    from .window import MainWindow

PROBE_COPIES = "so_copia"  # FTP ok, mas a porta de instalação mostra o SD
PROBE_OTHER = "outra_porta"  # a porta de instalação não abre, mas o DBI instala pela outra

OPEN_FTP = "No Switch, abra o DBI e escolha Run FTP server."

_PORT_WORDS = {
    PROBE_OK: "ok",
    PROBE_COPIES: "mostra o cartão SD",
    PROBE_OTHER: "fechada, mas o DBI instala pela outra",
    PROBE_CLOSED: "fechada",
    PROBE_NO_ROUTE: "sem resposta",
    PROBE_BAD_HOST: "IP inválido",
}


def diagnose(
    send_port: int, install_port: int, result: dict[int, tuple[str, str]], networks: str = ""
) -> tuple[str, str, str]:
    """Traduz o teste das portas em (situação, tipo, o que fazer).

    ``networks`` explica que o PC e o Switch estão em redes diferentes, se for o caso.
    """
    send, send_detail = result.get(send_port, (PROBE_NO_ROUTE, ""))
    inst, inst_detail = result.get(install_port, (PROBE_NO_ROUTE, ""))
    if inst in (PROBE_OK, PROBE_OTHER):
        return "DBI pronto", "ok", ""
    if inst == PROBE_COPIES:
        return "Porta só copia?", "bad", copy_warning(install_port)
    if send == PROBE_OK:
        return "FTP ok, DBI off", "off", (
            f"A porta {send_port} respondeu, mas a {install_port} não. "
            "Para instalar, abra o DBI e escolha Run FTP server (o ftpd sozinho não instala)."
        )
    if PROBE_BAD_HOST in (send, inst):
        return "IP inválido", "bad", "Esse IP não parece certo. Use só os números, ex: 192.168.0.50."
    if send == inst == PROBE_CLOSED:
        return "DBI fechado", "bad", (
            "O Switch respondeu, mas o FTP está desligado. Abra o DBI, escolha Run FTP server e deixe nessa tela."
        )
    if PROBE_NO_ROUTE in (send, inst) and PROBE_CLOSED not in (send, inst):
        if networks:
            return "Redes diferentes", "bad", networks
        return "Sem resposta", "bad", (
            "Nada respondeu nesse IP. Use Procurar, ou confira se o PC e o Switch estão no mesmo Wi-Fi "
            "e se o Switch não entrou em suspensão."
        )
    return "Sem resposta", "bad", (
        f"A porta respondeu, mas não aceitou a conexão FTP. Detalhe: {inst_detail or send_detail}"
    )


class _CableBridge(QObject):
    changed = Signal(object)


class ConnectionPanel(QWidget):
    method_changed = Signal(str)
    ready_changed = Signal(bool)  # dá para mandar: a borda vermelha acende
    told = Signal()  # a situação ou o que fazer mudou
    games_read = Signal()  # agora dá para saber o que está instalado no Switch

    def __init__(self, window: "MainWindow"):
        super().__init__()
        self.main = window
        self.cable = mtp.CableStatus(mtp.NOTHING if mtp.AVAILABLE else mtp.UNSUPPORTED)
        self.locked = False  # a fila está rodando
        self.waiting = False  # ... mas o Switch ainda não apareceu
        self.dropped = False  # caiu no meio de um envio
        self.installing = True  # a tela Arquivos só mexe no cartão: não escolhe destino

        self.ready = False

        root = QVBoxLayout(self)
        root.setContentsMargins(0, 0, 0, 0)
        root.setSpacing(12)
        method = window.config["method"] if mtp.AVAILABLE else NETWORK
        self.method = Choice([(NETWORK, "Rede"), (CABLE, "Cabo USB")], method)
        self.method.changed.connect(self._on_method)
        if not mtp.AVAILABLE:
            self.method.buttons[CABLE].setEnabled(False)
            self.method.setToolTip("O cabo USB só funciona no Windows.")
        root.addWidget(self.method)

        self.network_view = self._network_view(window.config["host"])
        self.cable_view = self._cable_view(window.config["cable_destination"])
        root.addWidget(self.network_view)
        root.addWidget(self.cable_view)

        for status in (self.pill, self.cable_pill):
            status.changed.connect(self._tell_ready)
        self.show_untested()

        self._bridge = _CableBridge()
        self._bridge.changed.connect(self._on_cable, Qt.QueuedConnection)
        self.watcher: Optional[mtp.CableWatcher] = None
        self._refresh()

    # --- Montagem --------------------------------------------------------
    @staticmethod
    def _view(status: Status, hint: QWidget) -> tuple[QWidget, QVBoxLayout]:
        view = QWidget()
        layout = QVBoxLayout(view)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(0)
        layout.addWidget(status)
        layout.addSpacing(2)
        layout.addWidget(hint)
        layout.addSpacing(10)
        return view, layout

    def _network_view(self, host: str) -> QWidget:
        self.pill = Status("headline", wrap=True)
        self.hint = label("", "sheetText", wrap=True)
        view, layout = self._view(self.pill, self.hint)
        self.host_edit = QLineEdit(host)
        self.host_edit.setPlaceholderText("192.168.0.50")
        self.host_edit.setAccessibleName("IP do Switch")
        self.host_edit.setToolTip("O IP aparece na tela do DBI")
        self.host_edit.setFont(font(13, 500, mono=True))
        self.host_edit.editingFinished.connect(self.main.save_config)
        self.host_edit.returnPressed.connect(lambda: self.test())
        self.host_edit.textChanged.connect(self.show_untested)
        layout.addWidget(self.host_edit)
        layout.addSpacing(8)
        row = QHBoxLayout()
        row.setSpacing(8)
        self.btn_find = button("Procurar", tip="Acha o Switch na rede (o DBI precisa estar em Run FTP server)")
        self.btn_find.clicked.connect(self.find)
        self.btn_test = button("Testar", tip="Testa as portas de arquivos e de instalação do DBI")
        self.btn_test.clicked.connect(lambda: self.test())
        row.addWidget(self.btn_find, 1)
        row.addWidget(self.btn_test, 1)
        layout.addLayout(row)
        return view

    def _cable_view(self, destination: str) -> QWidget:
        self.cable_pill = Status("headline", wrap=True)
        self.cable_hint = label("", "sheetText", wrap=True)
        view, layout = self._view(self.cable_pill, self.cable_hint)
        self.destination_box = QWidget()
        box = QVBoxLayout(self.destination_box)
        box.setContentsMargins(0, 0, 0, 8)
        box.setSpacing(6)
        box.addWidget(label("Instalar em", "sheetText"))
        self.destination = Choice([(mtp.SD, "Cartão SD"), (mtp.NAND, "Memória")], destination)
        self.destination.setToolTip("Memória é a memória interna do Switch (NAND)")
        self.destination.changed.connect(self._on_destination)
        box.addWidget(self.destination)
        layout.addWidget(self.destination_box)
        self.free_label = label("", "sheetText")
        layout.addWidget(self.free_label)
        return view

    def _tell_ready(self) -> None:
        status = self.cable_pill if self.uses_cable else self.pill
        ready = status.kind == "ok"
        if ready != self.ready:
            self.ready = ready
            self.ready_changed.emit(ready)
        self.told.emit()

    def situation(self) -> tuple[str, str, str]:
        """(situação, tipo, o que fazer), para mostrar sem abrir o painel."""
        status, hint = (self.cable_pill, self.cable_hint) if self.uses_cable else (self.pill, self.hint)
        return status.text(), status.kind, hint.text()

    # --- Escolha do caminho ----------------------------------------------
    @property
    def uses_cable(self) -> bool:
        return self.method.value() == CABLE

    def _on_method(self, method: str) -> None:
        self._refresh()
        self.main.save_config()
        self.method_changed.emit(method)

    def _on_destination(self, _destination: str) -> None:
        self._show_cable()
        self.main.save_config()

    @property
    def on_switch(self) -> Optional[OnSwitch]:
        """O que está instalado no Switch. Só o cabo conta isso."""
        return self.cable.games if self.uses_cable else None

    @property
    def system(self) -> str:
        """A versão do sistema do Switch, como "22.5.0". Só o cabo conta isso."""
        return self.cable.system if self.uses_cable else ""

    @property
    def cable_open(self) -> bool:
        """O DBI está no cabo, mesmo que o destino de instalar esteja desligado."""
        return self.uses_cable and self.cable.kind in (mtp.READY, mtp.HIDDEN)

    @property
    def free_space(self) -> Optional[int]:
        """Quanto cabe no destino escolhido. Pela rede o DBI não conta."""
        return self.cable.free(self.destination.value()) if self.uses_cable and self.ready else None

    def set_installing(self, installing: bool) -> None:
        """Só nas telas de instalar dá para escolher onde o DBI instala."""
        self.installing = installing
        self.destination_box.setVisible(installing)

    def set_locked(self, locked: bool) -> None:
        """Com a fila rodando, nada aqui pode abrir outra conexão com o DBI."""
        self.locked, self.waiting, self.dropped = locked, False, False
        self.method.setEnabled(not locked)
        self.destination.setEnabled(not locked)
        self.host_edit.setEnabled(not locked)
        self.btn_test.setEnabled(not locked)
        self.btn_find.setEnabled(not locked)
        if not locked and self.pill.kind != "ok":
            self.show_untested()  # a fila acabou sem achar o Switch
        self._refresh()

    def set_waiting(self, waiting: bool, dropped: bool = False) -> None:
        """A fila está rodando, mas espera o Switch aparecer.

        Com ``dropped``, ele já estava recebendo e parou: o cabo continua
        ligado, então a dica é olhar o DBI.
        """
        if (waiting, dropped) != (self.waiting, self.dropped):
            self.waiting, self.dropped = waiting, dropped
            self._show_cable()
            if waiting and not self.uses_cable:
                self.pill.tell("Esperando o Switch")
                self.show_hint(OPEN_FTP)

    def _refresh(self) -> None:
        show_cable = self.uses_cable
        self.network_view.setVisible(not show_cable)
        self.cable_view.setVisible(show_cable)
        self._show_cable()
        self._tell_ready()
        if show_cable and not self.locked:
            self._watch()
        elif self.watcher:
            self.watcher.pause()

    # --- Cabo ------------------------------------------------------------
    def _watch(self) -> None:
        if not mtp.AVAILABLE:
            return
        if self.watcher is None:
            self.watcher = mtp.CableWatcher(self._bridge.changed.emit)
            self.watcher.start()
        self.watcher.resume()

    def _on_cable(self, status: mtp.CableStatus) -> None:
        before, self.cable = self.cable, status
        if status.kind != before.kind:
            name = f" ({status.device.name})" if status.device else ""
            self.main.log(f"Cabo USB: {status.kind}{name} {status.detail}".rstrip())
        self._show_cable()
        if status.system != before.system and status.system:
            self.main.log(f"Cabo USB: o sistema do Switch é o {status.system}.")
        if (status.games, status.system) != (before.games, before.system):
            if status.games and status.games != before.games:
                self.main.log(f"Cabo USB: o Switch tem {len(status.games.versions)} conteúdos instalados.")
            self.games_read.emit()

    def _show_cable(self) -> None:
        destination = self.destination.value()
        problem = mtp.explain(self.cable, destination)
        if self.locked and self.waiting:
            self.cable_pill.tell("Esperando o Switch", "off")
            problem = mtp.HOW_TO_REOPEN if self.dropped else mtp.HOW_TO_OPEN
        elif self.locked and self.uses_cable:
            self.cable_pill.tell("Enviando pelo cabo", "ok")
            problem = "Não tire o cabo até a fila terminar."
        elif not problem:
            self.cable_pill.tell("DBI pronto", "ok")
        elif self.cable.kind == mtp.NOTHING:
            self.cable_pill.tell("Nada no cabo", "off")
        else:
            text = "Destino desligado" if self.cable.kind in (mtp.READY, mtp.HIDDEN) else "DBI não achado"
            self.cable_pill.tell(text, "bad")
        self.cable_hint.setText(problem)
        self.cable_hint.setVisible(bool(problem))
        free = self.cable.free(destination)
        self.free_label.setText(f"{human_size(free)} livres" if free else "")
        self.free_label.setVisible(bool(free))
        self.told.emit()

    def close_watcher(self) -> None:
        if self.watcher:
            self.watcher.close()
            self.watcher.join(2)

    # --- Rede ------------------------------------------------------------
    def host(self) -> str:
        host = clean_host(self.host_edit.text())
        if host != self.host_edit.text():
            self.host_edit.setText(host)
        return host

    def show_untested(self, *_: object) -> None:
        """O último teste não vale mais (ou ainda não teve nenhum)."""
        self.pill.tell("Falta testar" if self.host_edit.text().strip() else "Falta o IP")
        self.pill.setToolTip("")
        self.show_hint(OPEN_FTP)

    def show_hint(self, text: str) -> None:
        self.hint.setText(text)
        self.hint.setVisible(bool(text))
        self.told.emit()

    def _busy(self, text: str) -> None:
        self.pill.tell(text, "off")
        self.show_hint("")
        self.btn_find.setEnabled(False)
        self.btn_test.setEnabled(False)

    def _idle(self) -> None:
        self.btn_find.setEnabled(not self.locked)
        self.btn_test.setEnabled(not self.locked)

    def find(self) -> None:
        if self.locked:
            return
        self._busy("Procurando...")
        ports = (self.main.install_page.port.value(), self.main.files_page.port.value())
        discover = self.main.discover
        background(self, lambda: discover(ports), self._on_found)

    def _on_found(self, found: Optional[list], error: Optional[Exception]) -> None:
        self._idle()
        if error:
            self.main.log(f"Procurar: {error!r}")
        if not found:
            self.pill.tell("Não achei", "bad")
            self.show_hint(
                "Nenhum Switch com o DBI aberto nessa rede. Abra o DBI, escolha Run FTP server "
                "e confira se os dois estão no mesmo Wi-Fi."
            )
            return
        host = found[0][0]
        others = sorted({other for other, _ in found if other != host})
        self.host_edit.setText(host)
        self.main.save_config()
        self.main.log(f"Procurar: achei {', '.join(f'{h}:{p}' for h, p in found)}")
        self.test(also=f"Também respondeu: {', '.join(others)}." if others else "")

    def on_host_found(self, host: str) -> None:
        """A fila achou o Switch em outro IP."""
        self.host_edit.setText(host)
        self.main.save_config()
        self.pill.tell("DBI pronto", "ok")
        self.show_hint(f"O IP do Switch mudou. Achei o DBI em {host} e já troquei.")

    def mark_connected(self) -> None:
        if self.pill.kind != "ok":
            self.pill.tell("Conectado", "ok")
            self.show_hint("")

    def test_at_start(self) -> None:
        """Se o DBI já está aberto, a borda acende sem ninguém pedir."""
        if self.host() and not self.uses_cable:
            self.test()

    def test(self, also: str = "") -> None:
        if self.locked:
            return
        host = self.host()
        if not host:
            self.pill.tell("Sem IP", "bad")
            self.show_hint("Coloque o IP que aparece na tela do DBI, ou use Procurar.")
            return
        self.main.save_config()
        self._busy("Testando...")
        send_port, install_port = self.main.files_page.port.value(), self.main.install_page.port.value()

        def work() -> dict[int, tuple[str, str]]:
            result = {port: probe(host, port) for port in {send_port, install_port}}
            if result[install_port][0] == PROBE_OK and only_copies(host, install_port):
                result[install_port] = (PROBE_COPIES, "a raiz é o cartão SD")
            elif result[install_port][0] != PROBE_OK and result[send_port][0] == PROBE_OK:
                if installs_here(host, send_port):
                    result[install_port] = (PROBE_OTHER, f"o DBI instala pela {send_port}")
            return result

        def done(result: Optional[dict], error: Optional[Exception]) -> None:
            self._idle()
            if result is None:
                self.main.log(f"Testar: {error!r}")
                result = {}
            for port, (kind, detail) in sorted(result.items()):
                self.main.log(f"Teste porta {port}: {kind} ({detail})")
            text, look, hint = diagnose(send_port, install_port, result, different_networks(host))
            self.pill.tell(text, look)
            self.show_hint(hint or also)
            words = {port: _PORT_WORDS.get(kind, "não é FTP") for port, (kind, _) in result.items()}
            self.pill.setToolTip(
                f"Porta {send_port} (arquivos): {words.get(send_port, 'sem resposta')}\n"
                f"Porta {install_port} (instalação do DBI): {words.get(install_port, 'sem resposta')}"
            )

        background(self, work, done)
