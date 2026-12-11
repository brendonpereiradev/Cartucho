"""Interface gráfica simples do Cartucho (Tkinter, já vem com o Python).

Abre com ``cartucho gui`` ou ``python -m cartucho gui``.
"""

from __future__ import annotations

import queue
import sys
import threading
from pathlib import Path

from .client import DEFAULT_PORT, CartuchoError, SwitchFTP, human_size, normalize_remote, plan_uploads


def run_gui(host: str = "", port: int = DEFAULT_PORT) -> int:
    try:
        import tkinter as tk
        from tkinter import filedialog, messagebox, ttk
    except ImportError:
        print(
            "Erro: o Tkinter não está instalado. No Linux, instale o pacote python3-tk. "
            "A linha de comando continua funcionando.",
            file=sys.stderr,
        )
        return 1

    root = tk.Tk()
    root.title("Cartucho")
    root.geometry("720x480")

    events: "queue.Queue[tuple]" = queue.Queue()
    files: list[Path] = []

    # --- Conexão ---------------------------------------------------------
    top = ttk.Frame(root, padding=8)
    top.pack(fill="x")
    ttk.Label(top, text="IP do Switch").pack(side="left")
    host_var = tk.StringVar(value=host)
    ttk.Entry(top, textvariable=host_var, width=16).pack(side="left", padx=4)
    ttk.Label(top, text="Porta").pack(side="left")
    port_var = tk.StringVar(value=str(port))
    ttk.Entry(top, textvariable=port_var, width=6).pack(side="left", padx=4)
    ttk.Label(top, text="Pasta").pack(side="left")
    dest_var = tk.StringVar(value="/")
    ttk.Entry(top, textvariable=dest_var, width=20).pack(side="left", padx=4)

    # --- Listas ------------------------------------------------------------
    middle = ttk.Frame(root, padding=8)
    middle.pack(fill="both", expand=True)

    left = ttk.LabelFrame(middle, text="Arquivos para enviar", padding=4)
    left.pack(side="left", fill="both", expand=True, padx=(0, 4))
    local_list = tk.Listbox(left)
    local_list.pack(fill="both", expand=True)

    right = ttk.LabelFrame(middle, text="Pasta no Switch", padding=4)
    right.pack(side="left", fill="both", expand=True, padx=(4, 0))
    remote_list = tk.Listbox(right)
    remote_list.pack(fill="both", expand=True)

    # --- Progresso -------------------------------------------------------
    bottom = ttk.Frame(root, padding=8)
    bottom.pack(fill="x")
    status_var = tk.StringVar(value="Pronto.")
    progress = ttk.Progressbar(bottom, maximum=100)
    progress.pack(fill="x")
    ttk.Label(bottom, textvariable=status_var).pack(anchor="w", pady=(4, 0))

    buttons = ttk.Frame(root, padding=(8, 0, 8, 8))
    buttons.pack(fill="x")

    def make_client() -> SwitchFTP:
        address = host_var.get().strip()
        if not address:
            raise CartuchoError("Informe o IP do Switch.")
        try:
            number = int(port_var.get())
        except ValueError as exc:
            raise CartuchoError("A porta precisa ser um número.") from exc
        return SwitchFTP(address, port=number)

    def in_background(work) -> None:
        def target():
            try:
                work()
            except CartuchoError as exc:
                events.put(("error", str(exc)))
            except Exception as exc:  # noqa: BLE001 - mostrar qualquer falha na tela
                events.put(("error", f"Erro inesperado: {exc}"))
            finally:
                events.put(("idle",))

        set_busy(True)
        threading.Thread(target=target, daemon=True).start()

    def refresh() -> None:
        dest = normalize_remote(dest_var.get())

        def work():
            with make_client() as sw:
                entries = sw.listdir(dest)
            events.put(("listing", entries))
            events.put(("status", f"{len(entries)} item(ns) em {dest}"))

        in_background(work)

    def add_files() -> None:
        for name in filedialog.askopenfilenames(title="Escolha os arquivos"):
            files.append(Path(name))
            local_list.insert("end", name)

    def add_folder() -> None:
        name = filedialog.askdirectory(title="Escolha a pasta")
        if name:
            files.append(Path(name))
            local_list.insert("end", name + "/")

    def clear_files() -> None:
        files.clear()
        local_list.delete(0, "end")

    def send() -> None:
        if not files:
            messagebox.showinfo("Cartucho", "Adicione arquivos primeiro.")
            return
        dest = normalize_remote(dest_var.get())
        chosen = list(files)

        def work():
            plan = plan_uploads(chosen, dest)
            with make_client() as sw:
                for index, (local, remote_dir) in enumerate(plan, start=1):
                    label = f"[{index}/{len(plan)}] {local.name}"

                    def on_progress(sent, total, label=label):
                        events.put(("progress", label, sent, total))

                    sw.upload(local, remote_dir, progress=on_progress)
                entries = sw.listdir(dest)
            events.put(("listing", entries))
            events.put(("status", f"Pronto: {len(plan)} arquivo(s) enviado(s)."))
            events.put(("done",))

        in_background(work)

    action_buttons = [
        ttk.Button(buttons, text="Adicionar arquivos", command=add_files),
        ttk.Button(buttons, text="Adicionar pasta", command=add_folder),
        ttk.Button(buttons, text="Limpar", command=clear_files),
        ttk.Button(buttons, text="Atualizar pasta", command=refresh),
        ttk.Button(buttons, text="Enviar", command=send),
    ]
    for button in action_buttons:
        button.pack(side="left", padx=(0, 6))

    def set_busy(busy: bool) -> None:
        for button in action_buttons:
            button.state(["disabled"] if busy else ["!disabled"])

    def poll_events() -> None:
        while True:
            try:
                event = events.get_nowait()
            except queue.Empty:
                break
            kind = event[0]
            if kind == "progress":
                _, label, sent, total = event
                percent = 100 if total == 0 else sent * 100 / total
                progress["value"] = percent
                status_var.set(f"{label}  {human_size(sent)} de {human_size(total)}")
            elif kind == "listing":
                remote_list.delete(0, "end")
                for entry in event[1]:
                    size = "" if entry.is_dir else f"  ({human_size(entry.size)})"
                    remote_list.insert("end", f"{entry}{size}")
            elif kind == "status":
                status_var.set(event[1])
            elif kind == "done":
                clear_files()
            elif kind == "error":
                status_var.set("Erro.")
                messagebox.showerror("Cartucho", event[1])
            elif kind == "idle":
                set_busy(False)
        root.after(100, poll_events)

    poll_events()
    root.mainloop()
    return 0
