"""Linha de comando do Cartucho.

Exemplos::

    cartucho --host 192.168.0.50 info
    cartucho --host 192.168.0.50 ls /
    cartucho --host 192.168.0.50 mkdir /jogos
    cartucho --host 192.168.0.50 put backup.zip --dest /backups
    cartucho --host 192.168.0.50 install ~/MeusJogos --wait 30
"""

from __future__ import annotations

import argparse
import os
import sys
from pathlib import Path
from typing import Optional, Sequence

from . import __version__

from .client import DEFAULT_PORT, CartuchoError, SwitchFTP, human_size, plan_uploads
from .install import (
    DBI_INSTALL_PORT,
    DEFAULT_STATE_FILE,
    InstallState,
    classify,
    find_installables,
    install_queue,
    wait_for_switch,
)
from .progress import ProgressBar
from .serve import DEFAULT_HTTP_PORT, serve_folder


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="cartucho",
        description="Envia arquivos do PC para o Nintendo Switch por FTP na rede local.",
    )
    parser.add_argument("--version", action="version", version=f"%(prog)s {__version__}")
    parser.add_argument(
        "--host",
        default=os.environ.get("CARTUCHO_HOST"),
        help="IP do Switch (ou variável de ambiente CARTUCHO_HOST)",
    )
    parser.add_argument(
        "--port",
        type=int,
        default=None,
        help=f"porta do servidor FTP (padrão {DEFAULT_PORT}; no comando install, {DBI_INSTALL_PORT})",
    )
    parser.add_argument(
        "--user", default=os.environ.get("CARTUCHO_USER", "anonymous"), help="usuário FTP"
    )
    parser.add_argument(
        "--password",
        default=os.environ.get("CARTUCHO_PASSWORD", ""),
        help="senha FTP (melhor usar CARTUCHO_PASSWORD)",
    )
    parser.add_argument("--timeout", type=float, default=30, help="tempo limite em segundos")
    parser.add_argument(
        "--active", action="store_true", help="usar modo ativo em vez do passivo"
    )

    sub = parser.add_subparsers(dest="command", required=True)

    sub.add_parser("info", help="testa a conexão e mostra a mensagem do servidor")

    ls = sub.add_parser("ls", help="lista uma pasta do Switch")
    ls.add_argument("path", nargs="?", default="/", help="pasta remota (padrão /)")

    mkdir = sub.add_parser("mkdir", help="cria uma pasta no Switch")
    mkdir.add_argument("path", help="pasta remota, por exemplo /jogos")

    rm = sub.add_parser("rm", help="apaga um arquivo no Switch")
    rm.add_argument("path", help="arquivo remoto")

    put = sub.add_parser("put", help="envia arquivos ou pastas para o Switch")
    put.add_argument("files", nargs="+", help="arquivos ou pastas locais")
    put.add_argument("--dest", "-d", default="/", help="pasta de destino no Switch (padrão /)")
    put.add_argument("--quiet", "-q", action="store_true", help="não mostrar barra de progresso")

    install = sub.add_parser(
        "install",
        help="envia jogos para a porta de instalação do DBI (6000), que instala sozinho",
    )
    install.add_argument("files", nargs="+", help="arquivos NSP/NSZ/XCI/XCZ ou pastas com eles")
    install.add_argument("--dest", "-d", default="/", help="pasta remota no FTP de instalação (padrão /)")
    install.add_argument("--retries", type=int, default=3, help="tentativas por arquivo (padrão 3)")
    install.add_argument(
        "--wait",
        type=float,
        default=0,
        metavar="MINUTOS",
        help="esperar até N minutos o DBI aparecer na rede antes de começar",
    )
    install.add_argument(
        "--state",
        default=str(DEFAULT_STATE_FILE),
        help="arquivo que guarda o que já foi instalado (padrão ~/.cartucho/instalados.json)",
    )
    install.add_argument(
        "--again", action="store_true", help="instalar de novo mesmo o que já foi instalado"
    )
    install.add_argument("--dry-run", action="store_true", help="só mostra a fila, sem enviar")
    install.add_argument("--quiet", "-q", action="store_true", help="não mostrar barra de progresso")

    serve = sub.add_parser(
        "serve", help="serve uma pasta por HTTP para o modo Home server do DBI"
    )
    serve.add_argument("folder", help="pasta com os jogos")
    serve.add_argument("--http-port", type=int, default=DEFAULT_HTTP_PORT, help="porta HTTP (padrão 8000)")

    sub.add_parser("gui", help="abre a interface gráfica")
    return parser


def main(argv: Optional[Sequence[str]] = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)

    if args.port is None:
        if args.command == "install":
            args.port = int(os.environ.get("CARTUCHO_INSTALL_PORT", DBI_INSTALL_PORT))
        else:
            args.port = int(os.environ.get("CARTUCHO_PORT", DEFAULT_PORT))

    try:
        if args.command == "gui":
            from .gui import run_gui

            return run_gui(host=args.host or "", port=args.port)
        if args.command == "serve":
            serve_folder(Path(args.folder), port=args.http_port)
            return 0
        if args.command == "install":
            return run_install(args, parser)
    except CartuchoError as exc:
        print(f"Erro: {exc}", file=sys.stderr)
        return 1
    except KeyboardInterrupt:
        print("\nCancelado.", file=sys.stderr)
        return 130

    if not args.host:
        parser.error("informe o IP do Switch com --host ou CARTUCHO_HOST")

    client = SwitchFTP(
        args.host,
        port=args.port,
        user=args.user,
        password=args.password,
        timeout=args.timeout,
        passive=not args.active,
    )
    try:
        with client as sw:
            return run_command(sw, args)
    except CartuchoError as exc:
        print(f"Erro: {exc}", file=sys.stderr)
        return 1
    except KeyboardInterrupt:
        print("\nCancelado.", file=sys.stderr)
        return 130


def run_install(args: argparse.Namespace, parser: argparse.ArgumentParser) -> int:
    files = find_installables(args.files)
    if not files:
        print("Nenhum NSP, NSZ, XCI ou XCZ encontrado.", file=sys.stderr)
        return 1
    state = InstallState(None if args.again else Path(args.state).expanduser())
    pending = [f for f in files if not state.is_done(f)]
    print(f"Fila: {len(files)} arquivo(s), {len(pending)} para instalar.")

    if args.dry_run:
        for position, file in enumerate(files, start=1):
            item = classify(file)
            mark = "já instalado" if state.is_done(file) else human_size(file.stat().st_size)
            print(f"  {position:>3}. [{item.kind}] {file.name}  ({mark})")
        return 0

    if not args.host:
        parser.error("informe o IP do Switch com --host ou CARTUCHO_HOST")

    if args.wait > 0:
        print(f"Esperando o DBI em {args.host}:{args.port} por até {args.wait:.0f} min...")
        wait_for_switch(args.host, args.port, max_wait=args.wait * 60)

    def progress_factory(index, total, file):
        if args.quiet:
            return None
        return ProgressBar(f"[{index}/{total}] {file.name}")

    report = install_queue(
        files,
        host=args.host,
        port=args.port,
        remote_dir=args.dest,
        state=state,
        retries=max(1, args.retries),
        user=args.user,
        password=args.password,
        progress_factory=progress_factory,
        log=lambda line: print(line, file=sys.stderr),
    )
    print(
        f"Resumo: {len(report.installed)} enviado(s), {len(report.skipped)} pulado(s), "
        f"{len(report.failed)} com erro."
    )
    for file, error in report.failed:
        print(f"  Falhou: {file.name}: {error}", file=sys.stderr)
    return 0 if report.ok else 1


def run_command(sw: SwitchFTP, args: argparse.Namespace) -> int:
    if args.command == "info":
        print(f"Conectado em {sw.host}:{sw.port}")
        welcome = sw.welcome()
        if welcome:
            print(welcome)
        return 0

    if args.command == "ls":
        for entry in sw.listdir(args.path):
            size = "" if entry.is_dir else human_size(entry.size)
            print(f"{size:>10}  {entry}")
        return 0

    if args.command == "mkdir":
        sw.mkdir(args.path)
        print(f"Pasta pronta: {args.path}")
        return 0

    if args.command == "rm":
        sw.remove(args.path)
        print(f"Apagado: {args.path}")
        return 0

    if args.command == "put":
        plan = plan_uploads(args.files, args.dest)
        total = len(plan)
        for index, (local, remote_dir) in enumerate(plan, start=1):
            progress = None
            if not args.quiet:
                progress = ProgressBar(f"[{index}/{total}] {local.name}")
            remote = sw.upload(local, remote_dir, progress=progress)
            if args.quiet:
                print(remote)
        print(f"Pronto: {total} arquivo(s) enviado(s).", file=sys.stderr)
        return 0

    raise CartuchoError(f"Comando desconhecido: {args.command}")


if __name__ == "__main__":  # pragma: no cover
    sys.exit(main())
