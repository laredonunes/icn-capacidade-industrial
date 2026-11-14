"""Tela do conector (Tkinter). Vira .exe com PyInstaller.

Rodar: `uv run icn-connector-gui` ou `python -m icn_connector.gui`.

- Conta: liga o conector à conta da plataforma com um código.
- Impressoras: adicionar, editar e remover; status de cada uma.
- Detalhes: impressora selecionada, envio manual de G-code e controles.
- Recibos: provas de produção geradas aqui.
"""

import dataclasses
import logging
import logging.handlers
import os
import secrets
import subprocess
import sys
import tkinter as tk
import webbrowser
from collections.abc import Callable
from concurrent.futures import Future
from datetime import datetime
from pathlib import Path
from tkinter import filedialog, messagebox, ttk
from typing import Any

from icn_connector import __version__
from icn_connector.config import (
    APP_DIR,
    CONFIG_PATH,
    DEFAULT_PORTS,
    PrinterConfig,
    Settings,
    delete_credentials,
    load_credentials,
    save_credentials,
    slugify,
)
from icn_connector.models import MachineKind, MachineState, MachineStatus
from icn_connector.proof import Receipt, verify
from icn_connector.runtime import Runtime

# rótulo na tela -> (adapter, usa IP, usa API key)
CONNECTIONS: dict[str, tuple[str, bool, bool]] = {
    "Simulador (sem hardware)": ("simulator", False, False),
    "Klipper / Moonraker (K1 com root)": ("moonraker", True, True),
    "Creality K1 firmware de fábrica (experimental)": ("creality", True, False),
    "OctoPrint": ("octoprint", True, True),
}
LABEL_BY_ADAPTER = {adapter: label for label, (adapter, *_r) in CONNECTIONS.items()}
SHORT_ADAPTER = {"simulator": "Simulador", "moonraker": "Moonraker", "creality": "Creality", "octoprint": "OctoPrint"}
KINDS = {"Impressora 3D": MachineKind.PRINTER_3D, "CNC": MachineKind.CNC}

STATE_STYLE = {
    MachineState.IDLE: ("PRONTA", "#2e9d57"),
    MachineState.WORKING: ("TRABALHANDO", "#2f6fd6"),
    MachineState.PAUSED: ("PAUSADA", "#d99a1e"),
    MachineState.ERROR: ("ERRO", "#d0402b"),
    MachineState.OFFLINE: ("OFFLINE", "#7b8794"),
}
OUTCOME_TEXT = {"completed": "concluído", "cancelled": "cancelado", "failed": "falhou"}

log = logging.getLogger("icn_connector.gui")


def _setup_logging() -> Path:
    APP_DIR.mkdir(parents=True, exist_ok=True)
    log_file = APP_DIR / "connector.log"
    handlers: list[logging.Handler] = [
        logging.handlers.RotatingFileHandler(log_file, maxBytes=1_000_000, backupCount=2, encoding="utf-8")
    ]
    if sys.stderr is not None:  # no .exe --windowed não há console
        handlers.append(logging.StreamHandler())
    logging.basicConfig(
        level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s: %(message)s", handlers=handlers, force=True
    )
    return log_file


def _fmt_seconds(value: float | None) -> str:
    if value is None:
        return "—"
    value = int(value)
    h, rest = divmod(value, 3600)
    m, s = divmod(rest, 60)
    return f"{h}h{m:02d}m" if h else f"{m}m{s:02d}s"


def _fmt_temp(temp: Any) -> str:
    if temp is None or temp.actual is None:
        return "—"
    target = f" / {temp.target:.0f}" if temp.target else ""
    return f"{temp.actual:.0f}{target} °C"


# ---- diálogos -------------------------------------------------------------------


class PrinterDialog(tk.Toplevel):
    """Adicionar ou editar uma impressora."""

    def __init__(self, app: "ConnectorApp", printer: PrinterConfig | None, taken_ids: set[str]) -> None:
        super().__init__(app.root)
        self.app, self.original, self.taken_ids = app, printer, taken_ids
        self.result: PrinterConfig | None = None
        self.title("Editar impressora" if printer else "Adicionar impressora")
        self.transient(app.root)
        self.resizable(False, False)

        p = printer or PrinterConfig(local_id="", name="", adapter="moonraker")
        self.var_name = tk.StringVar(value=p.name)
        self.var_conn = tk.StringVar(value=LABEL_BY_ADAPTER.get(p.adapter, next(iter(CONNECTIONS))))
        self.var_ip = tk.StringVar(value=p.host)
        self.var_port = tk.StringVar(value=str(p.port) if p.port else "")
        self.var_key = tk.StringVar(value=p.api_key)
        self.var_kind = tk.StringVar(value=next(k for k, v in KINDS.items() if v == p.kind))

        pad = {"padx": 8, "pady": 4}
        frame = ttk.Frame(self, padding=12)
        frame.pack(fill="both", expand=True)
        ttk.Label(frame, text="Nome").grid(row=0, column=0, sticky="w", **pad)
        ttk.Entry(frame, textvariable=self.var_name, width=32).grid(row=0, column=1, columnspan=3, sticky="we", **pad)
        ttk.Label(frame, text="Conexão").grid(row=1, column=0, sticky="w", **pad)
        combo = ttk.Combobox(frame, textvariable=self.var_conn, values=list(CONNECTIONS), state="readonly", width=44)
        combo.grid(row=1, column=1, columnspan=3, sticky="we", **pad)
        combo.bind("<<ComboboxSelected>>", lambda _e: self._on_conn_changed())
        ttk.Label(frame, text="IP").grid(row=2, column=0, sticky="w", **pad)
        self.entry_ip = ttk.Entry(frame, textvariable=self.var_ip, width=20)
        self.entry_ip.grid(row=2, column=1, sticky="we", **pad)
        ttk.Label(frame, text="Porta").grid(row=2, column=2, sticky="e", **pad)
        self.entry_port = ttk.Entry(frame, textvariable=self.var_port, width=7)
        self.entry_port.grid(row=2, column=3, sticky="w", **pad)
        self.btn_detect = ttk.Button(frame, text="Detectar", command=self._detect)
        self.btn_detect.grid(row=3, column=1, sticky="w", **pad)
        ttk.Label(frame, text="API key").grid(row=4, column=0, sticky="w", **pad)
        self.entry_key = ttk.Entry(frame, textvariable=self.var_key, show="•", width=20)
        self.entry_key.grid(row=4, column=1, sticky="we", **pad)
        ttk.Label(frame, text="Tipo").grid(row=5, column=0, sticky="w", **pad)
        ttk.Combobox(frame, textvariable=self.var_kind, values=list(KINDS), state="readonly", width=16).grid(
            row=5, column=1, sticky="w", **pad
        )
        buttons = ttk.Frame(frame)
        buttons.grid(row=6, column=0, columnspan=4, sticky="e", pady=(10, 0))
        ttk.Button(buttons, text="Cancelar", command=self.destroy).pack(side="right", padx=4)
        ttk.Button(buttons, text="Salvar", command=self._save).pack(side="right", padx=4)
        self._on_conn_changed(reset_port=False)
        self.grab_set()

    def _on_conn_changed(self, reset_port: bool = True) -> None:
        adapter, uses_ip, uses_key = CONNECTIONS[self.var_conn.get()]
        for widget in (self.entry_ip, self.entry_port, self.btn_detect):
            widget.configure(state="normal" if uses_ip else "disabled")
        self.entry_key.configure(state="normal" if uses_key else "disabled")
        if reset_port:
            self.var_port.set(str(DEFAULT_PORTS[adapter]) if uses_ip else "")

    def _detect(self) -> None:
        ip = self.var_ip.get().strip()
        if not ip:
            messagebox.showinfo("Detectar", "Digite o IP da impressora.", parent=self)
            return
        self.btn_detect.configure(state="disabled", text="Procurando…")

        def done(found: list) -> None:
            if not found:
                messagebox.showwarning("Detectar", f"Nada encontrado em {ip}.", parent=self)
                return
            best = found[0]
            self.var_conn.set(LABEL_BY_ADAPTER[best.adapter])
            self._on_conn_changed(reset_port=False)
            self.var_port.set(str(best.port))
            lines = "\n".join(f"• {d.detail} (porta {d.port})" for d in found)
            messagebox.showinfo("Detectar", f"Encontrado em {ip}:\n{lines}", parent=self)

        self.app.await_future(
            self.app.runtime.detect(ip),
            done,
            "Detectar",
            always=lambda: self.btn_detect.configure(state="normal", text="Detectar"),
            parent=self,
        )

    def _save(self) -> None:
        name = self.var_name.get().strip()
        adapter, uses_ip, uses_key = CONNECTIONS[self.var_conn.get()]
        ip = self.var_ip.get().strip()
        if not name:
            messagebox.showerror("Impressora", "Dê um nome à impressora.", parent=self)
            return
        if uses_ip and not ip:
            messagebox.showerror("Impressora", "Informe o IP da impressora.", parent=self)
            return
        try:
            port = int(self.var_port.get()) if uses_ip and self.var_port.get().strip() else 0
        except ValueError:
            messagebox.showerror("Impressora", "Porta inválida.", parent=self)
            return
        local_id = self.original.local_id if self.original else self._new_id(name)
        base = self.original or PrinterConfig(local_id=local_id, name=name)
        self.result = dataclasses.replace(
            base,
            name=name,
            adapter=adapter,
            kind=KINDS[self.var_kind.get()],
            host=ip if uses_ip else "",
            port=port,
            api_key=self.var_key.get().strip() if uses_key else "",
        )
        self.destroy()

    def _new_id(self, name: str) -> str:
        base, n = slugify(name), 2
        candidate = base
        while candidate in self.taken_ids:
            candidate, n = f"{base}-{n}", n + 1
        return candidate


class PairDialog(tk.Toplevel):
    """Mostra o código e espera a confirmação no site."""

    def __init__(self, app: "ConnectorApp", cloud_url: str) -> None:
        super().__init__(app.root)
        self.app = app
        self.cancelled = False
        self.url = ""
        self.title("Conectar à conta")
        self.transient(app.root)
        self.resizable(False, False)
        frame = ttk.Frame(self, padding=16)
        frame.pack(fill="both", expand=True)
        ttk.Label(frame, text="Abra o link abaixo, entre na sua conta e confirme este código:").pack(anchor="w")
        self.lbl_code = ttk.Label(frame, text="…", font=("TkFixedFont", 28, "bold"))
        self.lbl_code.pack(pady=12)
        self.lbl_url = ttk.Label(frame, text="", foreground="#2f6fd6", cursor="hand2")
        self.lbl_url.pack()
        self.lbl_url.bind("<Button-1>", lambda _e: self.url and webbrowser.open(self.url))
        self.lbl_status = ttk.Label(frame, text="Gerando código…", foreground="#6b7280")
        self.lbl_status.pack(pady=(12, 0))
        buttons = ttk.Frame(frame)
        buttons.pack(fill="x", pady=(12, 0))
        self.btn_open = ttk.Button(buttons, text="Abrir no navegador", state="disabled", command=lambda: webbrowser.open(self.url))
        self.btn_open.pack(side="left")
        ttk.Button(buttons, text="Cancelar", command=self._cancel).pack(side="right")
        self.protocol("WM_DELETE_WINDOW", self._cancel)
        self.grab_set()

        future = app.runtime.pair(cloud_url, lambda start: app.root.after(0, self._show, start), lambda: self.cancelled)
        app.await_future(future, self._paired, "Conectar à conta", parent=self, on_error=lambda: self._close())

    def _show(self, start: dict) -> None:
        self.url = start["verification_url"]
        self.lbl_code.configure(text=start["user_code"])
        self.lbl_url.configure(text=self.url)
        self.lbl_status.configure(text="Aguardando confirmação no site…")
        self.btn_open.configure(state="normal")
        webbrowser.open(self.url)

    def _paired(self, creds) -> None:
        self._close()
        self.app.on_paired(creds)

    def _cancel(self) -> None:
        self.cancelled = True
        self._close()

    def _close(self) -> None:
        if self.winfo_exists():
            self.grab_release()
            self.destroy()


# ---- janela principal --------------------------------------------------------------


class ConnectorApp:
    def __init__(self, root: tk.Tk) -> None:
        self.root = root
        self.runtime = Runtime()
        self.settings = self._load_settings()
        self.credentials = load_credentials()
        self._receipts_mtime: float | None = None

        root.title(f"ICN Conector {__version__}")
        root.minsize(900, 700)
        root.protocol("WM_DELETE_WINDOW", self._on_close)
        self._build_styles()
        self._build_ui()
        self.restart()
        self.root.after(500, self._refresh)

    # ---- configuração ------------------------------------------------------

    def _load_settings(self) -> Settings:
        settings = Settings.load(CONFIG_PATH)
        changed = False
        if not settings.receipt_secret:  # segredo próprio desta instalação
            settings, changed = dataclasses.replace(settings, receipt_secret=secrets.token_hex(32)), True
        if not settings.printers:  # primeira vez: começa com um simulador
            demo = PrinterConfig(local_id="simulador", name="Simulador", adapter="simulator")
            settings, changed = dataclasses.replace(settings, printers=(demo,)), True
        if changed:
            settings.save(CONFIG_PATH)
        return settings

    def _save_settings(self, **changes: Any) -> None:
        self.settings = dataclasses.replace(self.settings, **changes)
        self.settings.save(CONFIG_PATH)

    def restart(self) -> None:
        self._receipts_mtime = None
        self.await_future(self.runtime.start(self.settings, self.credentials), title="Falha ao iniciar")

    # ---- interface ---------------------------------------------------------

    def _build_styles(self) -> None:
        style = ttk.Style(self.root)
        if sys.platform != "win32" and "clam" in style.theme_names():
            style.theme_use("clam")
        style.configure("State.TLabel", font=("TkDefaultFont", 18, "bold"))
        style.configure("Big.TLabel", font=("TkDefaultFont", 12))
        style.configure("Muted.TLabel", foreground="#6b7280")

    def _build_ui(self) -> None:
        main = ttk.Frame(self.root, padding=10)
        main.pack(fill="both", expand=True)

        # Conta
        account = ttk.LabelFrame(main, text="Conta na plataforma", padding=8)
        account.pack(fill="x")
        self.account_dot = tk.Canvas(account, width=16, height=16, highlightthickness=0)
        self.account_dot.grid(row=0, column=0, padx=(0, 6))
        self.account_dot_id = self.account_dot.create_oval(2, 2, 14, 14, fill="#7b8794", outline="")
        self.lbl_account = ttk.Label(account, text="")
        self.lbl_account.grid(row=0, column=1, sticky="w")
        self.btn_pair = ttk.Button(account, text="Conectar à conta", command=self.start_pairing)
        self.btn_pair.grid(row=0, column=3, padx=4)
        self.btn_unpair = ttk.Button(account, text="Desconectar", command=self.unpair)
        self.btn_unpair.grid(row=0, column=4, padx=4)
        ttk.Label(account, text="Endereço da plataforma", style="Muted.TLabel").grid(row=1, column=0, columnspan=2, sticky="w", pady=(6, 0))
        self.var_cloud = tk.StringVar(value=self.settings.cloud_url)
        ttk.Entry(account, textvariable=self.var_cloud, width=60).grid(row=1, column=2, columnspan=3, sticky="we", pady=(6, 0))
        account.columnconfigure(2, weight=1)

        # Impressoras
        printers = ttk.LabelFrame(main, text="Impressoras", padding=8)
        printers.pack(fill="x", pady=(10, 0))
        cols = ("nome", "conexao", "endereco", "estado", "temp", "progresso")
        self.ptree = ttk.Treeview(printers, columns=cols, show="headings", height=4, selectmode="browse")
        for col, title, width in (
            ("nome", "Nome", 170),
            ("conexao", "Conexão", 100),
            ("endereco", "Endereço", 150),
            ("estado", "Estado", 110),
            ("temp", "Bico / Mesa", 150),
            ("progresso", "Trabalho", 200),
        ):
            self.ptree.heading(col, text=title)
            self.ptree.column(col, width=width, anchor="w")
        self.ptree.pack(fill="x")
        self.ptree.bind("<<TreeviewSelect>>", lambda _e: self._refresh())
        self.ptree.bind("<Double-1>", lambda _e: self.edit_printer())
        pb = ttk.Frame(printers)
        pb.pack(fill="x", pady=(6, 0))
        ttk.Button(pb, text="Adicionar…", command=self.add_printer).pack(side="left", padx=(0, 6))
        ttk.Button(pb, text="Editar…", command=self.edit_printer).pack(side="left", padx=(0, 6))
        ttk.Button(pb, text="Remover", command=self.remove_printer).pack(side="left")

        # Detalhes
        details = ttk.LabelFrame(main, text="Impressora selecionada", padding=10)
        details.pack(fill="x", pady=(10, 0))
        head = ttk.Frame(details)
        head.pack(fill="x")
        self.dot = tk.Canvas(head, width=22, height=22, highlightthickness=0)
        self.dot.pack(side="left", padx=(0, 8))
        self.dot_id = self.dot.create_oval(3, 3, 19, 19, fill="#7b8794", outline="")
        self.lbl_state = ttk.Label(head, text="—", style="State.TLabel")
        self.lbl_state.pack(side="left")
        self.lbl_state_text = ttk.Label(head, text="", style="Muted.TLabel")
        self.lbl_state_text.pack(side="left", padx=12)
        self.lbl_printer = ttk.Label(head, text="", style="Muted.TLabel")
        self.lbl_printer.pack(side="right")
        grid = ttk.Frame(details)
        grid.pack(fill="x", pady=(8, 0))
        self.values: dict[str, ttk.Label] = {}
        for i, (key, label) in enumerate(
            [("tool0", "Bico"), ("bed", "Mesa"), ("chamber", "Câmara"), ("metrics", "Spindle / avanço")]
        ):
            ttk.Label(grid, text=label, style="Muted.TLabel").grid(row=0, column=i, sticky="w", padx=8)
            self.values[key] = ttk.Label(grid, text="—", style="Big.TLabel")
            self.values[key].grid(row=1, column=i, sticky="w", padx=8)
            grid.columnconfigure(i, weight=1)
        job = ttk.Frame(details)
        job.pack(fill="x", pady=(10, 0))
        self.lbl_file = ttk.Label(job, text="Nenhum trabalho", style="Big.TLabel")
        self.lbl_file.pack(anchor="w")
        bar = ttk.Frame(job)
        bar.pack(fill="x", pady=4)
        self.progress = ttk.Progressbar(bar, maximum=100)
        self.progress.pack(side="left", fill="x", expand=True)
        self.lbl_pct = ttk.Label(bar, text="", width=6, anchor="e")
        self.lbl_pct.pack(side="left", padx=(8, 0))
        self.lbl_times = ttk.Label(job, text="", style="Muted.TLabel")
        self.lbl_times.pack(anchor="w")
        actions = ttk.Frame(details)
        actions.pack(fill="x", pady=(8, 0))
        self.btn_send = ttk.Button(actions, text="Enviar G-code…", command=self.send_file)
        self.btn_pause = ttk.Button(actions, text="Pausar", command=lambda: self._command("pause"))
        self.btn_resume = ttk.Button(actions, text="Retomar", command=lambda: self._command("resume"))
        self.btn_cancel = ttk.Button(actions, text="Cancelar", command=self._confirm_cancel)
        for b in (self.btn_send, self.btn_pause, self.btn_resume, self.btn_cancel):
            b.pack(side="left", padx=(0, 6))

        # Recibos
        rec = ttk.LabelFrame(main, text="Recibos de produção", padding=8)
        rec.pack(fill="both", expand=True, pady=(10, 0))
        cols = ("data", "impressora", "arquivo", "resultado", "duracao", "hash")
        self.rtree = ttk.Treeview(rec, columns=cols, show="headings", height=5)
        for col, title, width in (
            ("data", "Data", 120),
            ("impressora", "Impressora", 140),
            ("arquivo", "Arquivo", 160),
            ("resultado", "Resultado", 90),
            ("duracao", "Duração", 80),
            ("hash", "Hash do recibo", 220),
        ):
            self.rtree.heading(col, text=title)
            self.rtree.column(col, width=width, anchor="w")
        scroll = ttk.Scrollbar(rec, orient="vertical", command=self.rtree.yview)
        self.rtree.configure(yscrollcommand=scroll.set)
        self.rtree.grid(row=0, column=0, sticky="nsew")
        scroll.grid(row=0, column=1, sticky="ns")
        rec.columnconfigure(0, weight=1)
        rec.rowconfigure(0, weight=1)
        rb = ttk.Frame(rec)
        rb.grid(row=1, column=0, columnspan=2, sticky="w", pady=(6, 0))
        ttk.Button(rb, text="Verificar", command=self.verify_selected).pack(side="left", padx=(0, 6))
        ttk.Button(rb, text="Copiar hash", command=self.copy_hash).pack(side="left", padx=(0, 6))
        ttk.Button(rb, text="Abrir pasta", command=self.open_receipts_dir).pack(side="left")

        self.footer = ttk.Label(main, text="", style="Muted.TLabel")
        self.footer.pack(fill="x", pady=(8, 0))

    # ---- utilidades --------------------------------------------------------

    def await_future(
        self,
        future: Future,
        on_ok: Callable[[Any], None] | None = None,
        title: str = "Erro",
        always: Callable[[], None] | None = None,
        parent: tk.Misc | None = None,
        on_error: Callable[[], None] | None = None,
    ) -> None:
        """Espera um Future do runtime sem travar a tela."""

        def check() -> None:
            if not future.done():
                self.root.after(100, check)
                return
            if always is not None:
                always()
            exc = future.exception()
            if exc is not None:
                log.warning("%s: %s", title, exc)
                if on_error is not None:
                    on_error()
                target = parent if parent is not None and parent.winfo_exists() else self.root
                messagebox.showerror(title, str(exc), parent=target)
            elif on_ok is not None:
                on_ok(future.result())

        check()

    def _selected_id(self) -> str | None:
        selection = self.ptree.selection()
        return selection[0] if selection else None

    # ---- conta -------------------------------------------------------------

    def start_pairing(self) -> None:
        url = self.var_cloud.get().strip().rstrip("/")
        if not url.startswith(("http://", "https://")):
            messagebox.showerror("Conectar à conta", "Informe o endereço da plataforma (https://...).", parent=self.root)
            return
        self._save_settings(cloud_url=url)
        PairDialog(self, url)

    def on_paired(self, creds) -> None:
        save_credentials(creds)
        self.credentials = creds
        self.restart()
        messagebox.showinfo(
            "Conectar à conta",
            "Conector ligado à sua conta. As impressoras aparecem no site, na área do fornecedor, "
            "onde você completa preço, região e agenda.",
            parent=self.root,
        )

    def unpair(self) -> None:
        if self.credentials is None:
            return
        if not messagebox.askyesno(
            "Desconectar", "Desligar este conector da conta? Ele para de receber reservas.", parent=self.root
        ):
            return
        delete_credentials()
        self.credentials = None
        self.restart()

    # ---- impressoras -------------------------------------------------------

    def add_printer(self) -> None:
        dialog = PrinterDialog(self, None, {p.local_id for p in self.settings.printers})
        self.root.wait_window(dialog)
        if dialog.result is not None:
            self._save_settings(printers=(*self.settings.printers, dialog.result))
            self.restart()

    def edit_printer(self) -> None:
        local_id = self._selected_id()
        current = next((p for p in self.settings.printers if p.local_id == local_id), None)
        if current is None:
            messagebox.showinfo("Impressoras", "Selecione uma impressora na lista.", parent=self.root)
            return
        tracker = self.runtime.tracker(current.local_id)
        if tracker is not None and tracker.current is not None:
            messagebox.showwarning("Impressoras", "Espere o trabalho atual terminar para editar.", parent=self.root)
            return
        dialog = PrinterDialog(self, current, set())
        self.root.wait_window(dialog)
        if dialog.result is not None:
            self._save_settings(
                printers=tuple(dialog.result if p.local_id == current.local_id else p for p in self.settings.printers)
            )
            self.restart()

    def remove_printer(self) -> None:
        local_id = self._selected_id()
        current = next((p for p in self.settings.printers if p.local_id == local_id), None)
        if current is None:
            messagebox.showinfo("Impressoras", "Selecione uma impressora na lista.", parent=self.root)
            return
        tracker = self.runtime.tracker(current.local_id)
        if tracker is not None and tracker.current is not None:
            messagebox.showwarning("Impressoras", "A impressora está trabalhando.", parent=self.root)
            return
        if messagebox.askyesno("Remover", f"Remover '{current.name}' deste conector?", parent=self.root):
            self._save_settings(printers=tuple(p for p in self.settings.printers if p.local_id != current.local_id))
            self.restart()

    def send_file(self) -> None:
        local_id = self._selected_id()
        tracker = self.runtime.tracker(local_id) if local_id else None
        if tracker is None:
            return
        path = filedialog.askopenfilename(
            parent=self.root,
            title="Escolha o arquivo G-code",
            filetypes=[("G-code", "*.gcode *.gco *.g *.nc *.ngc *.tap"), ("Todos", "*.*")],
        )
        if path:
            file = Path(path)
            self.await_future(self.runtime.call(tracker.submit(file.name, file.read_bytes())), title="Enviar G-code")

    def _command(self, action: str) -> None:
        local_id = self._selected_id()
        tracker = self.runtime.tracker(local_id) if local_id else None
        if tracker is not None:
            self.await_future(self.runtime.call(getattr(tracker, action)()), title=action.capitalize())

    def _confirm_cancel(self) -> None:
        if messagebox.askyesno("Cancelar", "Cancelar o trabalho em andamento?", parent=self.root):
            self._command("cancel")

    # ---- recibos -----------------------------------------------------------

    def _receipts(self) -> list[Receipt]:
        folder = self.settings.receipts_dir
        receipts = []
        for path in folder.glob("*.json"):
            try:
                receipts.append(Receipt.model_validate_json(path.read_text()))
            except ValueError:
                continue
        return sorted(receipts, key=lambda r: r.finished_at, reverse=True)

    def _selected_receipt(self) -> Receipt | None:
        selection = self.rtree.selection()
        if not selection:
            messagebox.showinfo("Recibos", "Selecione um recibo na lista.", parent=self.root)
            return None
        path = self.settings.receipts_dir / f"{selection[0]}.json"
        return Receipt.model_validate_json(path.read_text()) if path.exists() else None

    def verify_selected(self) -> None:
        receipt = self._selected_receipt()
        if receipt is None:
            return
        if verify(receipt, self.settings.receipt_secret):
            messagebox.showinfo("Verificação", f"Recibo VÁLIDO\n\n{receipt.receipt_sha256}", parent=self.root)
        else:
            messagebox.showerror("Verificação", "Recibo INVÁLIDO: conteúdo ou assinatura não conferem.", parent=self.root)

    def copy_hash(self) -> None:
        receipt = self._selected_receipt()
        if receipt is not None:
            self.root.clipboard_clear()
            self.root.clipboard_append(receipt.receipt_sha256)

    def open_receipts_dir(self) -> None:
        folder = self.settings.receipts_dir
        folder.mkdir(parents=True, exist_ok=True)
        if sys.platform == "win32":
            os.startfile(folder)  # noqa: S606
        else:
            subprocess.Popen(["open" if sys.platform == "darwin" else "xdg-open", str(folder)])  # noqa: S603

    # ---- atualização periódica ---------------------------------------------

    def _refresh(self) -> None:
        try:
            self._refresh_account()
            self._refresh_printers()
            self._refresh_details()
            self._refresh_receipts()
            self.footer.configure(
                text=f"recibos e log em {APP_DIR}   ·   {datetime.now():%H:%M:%S}"
            )
        except Exception:
            log.exception("falha ao atualizar a tela")
        self.root.after(500, self._refresh)

    def _refresh_account(self) -> None:
        cloud, creds = self.runtime.cloud, self.credentials
        if creds is None:
            text, color = "Não conectado: as impressoras funcionam só aqui, sem receber reservas.", "#7b8794"
        elif cloud is None or (not cloud.online and cloud.last_error is None):
            text, color = f"Conector {creds.connector_id}: conectando…", "#d99a1e"
        elif cloud.online:
            pending = f" · {len(cloud.pending)} recibo(s) na fila" if cloud.pending else ""
            text, color = f"Conector {creds.connector_id} online · sincronizado {cloud.last_ok.astimezone():%H:%M:%S}{pending}", "#2e9d57"
        else:
            text, color = f"Conector {creds.connector_id}: {cloud.last_error}", "#d0402b"
        self.lbl_account.configure(text=text[:140])
        self.account_dot.itemconfigure(self.account_dot_id, fill=color)
        self.btn_pair.configure(text="Reconectar…" if creds else "Conectar à conta")
        self.btn_unpair.configure(state="normal" if creds else "disabled")

    def _refresh_printers(self) -> None:
        existing = set(self.ptree.get_children())
        wanted = []
        for config in self.settings.printers:
            runtime = self.runtime.printers.get(config.local_id)
            status = runtime.tracker.last_status if runtime and runtime.tracker else None
            if runtime and runtime.error:
                state, temp, work = "configuração", "—", runtime.error
            elif status is None:
                state, temp, work = "conectando…", "—", ""
            else:
                state = STATE_STYLE[status.state][0].lower()
                temp = f"{_fmt_temp(status.temperatures.get('tool0'))} · {_fmt_temp(status.temperatures.get('bed'))}"
                if not status.temperatures:
                    temp = "—"
                work = f"{status.job.file_name} {status.job.progress:.0%}" if status.job and status.state in (MachineState.WORKING, MachineState.PAUSED) else ""
                if runtime.tracker.current and runtime.tracker.current.job_id in (self.runtime.cloud.jobs if self.runtime.cloud else {}):
                    work = f"[reserva] {work}"
            values = (config.name, SHORT_ADAPTER.get(config.adapter, config.adapter), config.address, state, temp, work)
            wanted.append(config.local_id)
            if config.local_id in existing:
                self.ptree.item(config.local_id, values=values)
            else:
                self.ptree.insert("", "end", iid=config.local_id, values=values)
        for iid in existing - set(wanted):
            self.ptree.delete(iid)
        if not self.ptree.selection() and wanted:
            self.ptree.selection_set(wanted[0])

    def _refresh_details(self) -> None:
        local_id = self._selected_id()
        runtime = self.runtime.printers.get(local_id or "")
        tracker = runtime.tracker if runtime else None
        status: MachineStatus | None = tracker.last_status if tracker else None
        config = runtime.config if runtime else None
        self.lbl_printer.configure(text=f"{config.name} · {config.address}" if config else "")
        if status is None:
            self.lbl_state.configure(text="—" if runtime is None else ("CONFIGURAÇÃO" if runtime.error else "CONECTANDO…"))
            self.lbl_state_text.configure(text=runtime.error if runtime and runtime.error else "")
            self.dot.itemconfigure(self.dot_id, fill="#7b8794")
            for label in self.values.values():
                label.configure(text="—")
            self.lbl_file.configure(text="Nenhum trabalho")
            self.progress["value"] = 0
            self.lbl_pct.configure(text="")
            self.lbl_times.configure(text="")
            self._set_buttons(None, False)
            return
        text, color = STATE_STYLE[status.state]
        self.lbl_state.configure(text=text)
        self.dot.itemconfigure(self.dot_id, fill=color)
        self.lbl_state_text.configure(text=status.state_text[:80])
        for key in ("tool0", "bed", "chamber"):
            self.values[key].configure(text=_fmt_temp(status.temperatures.get(key)))
        if status.metrics:
            rpm, feed = status.metrics.get("spindle_rpm", 0), status.metrics.get("feed_mm_min", 0)
            self.values["metrics"].configure(text=f"{rpm:.0f} rpm · {feed:.0f} mm/min")
        else:
            self.values["metrics"].configure(text="—")
        job = status.job
        if job is None:
            self.lbl_file.configure(text="Nenhum trabalho")
            self.progress["value"] = 0
            self.lbl_pct.configure(text="")
            self.lbl_times.configure(text="")
        else:
            tracking = tracker.current is not None
            suffix = "  (acompanhando, gera recibo)" if tracking else ""
            self.lbl_file.configure(text=f"{job.file_name}{suffix}")
            self.progress["value"] = job.progress * 100
            self.lbl_pct.configure(text=f"{job.progress:.0%}")
            self.lbl_times.configure(
                text=f"Decorrido {_fmt_seconds(job.elapsed_s)}   ·   Restante {_fmt_seconds(job.remaining_s)}"
            )
        self._set_buttons(status.state, tracker.current is not None)

    def _set_buttons(self, state: MachineState | None, tracking: bool) -> None:
        def enable(button: ttk.Button, on: bool) -> None:
            button.configure(state="normal" if on else "disabled")

        enable(self.btn_send, state is MachineState.IDLE and not tracking)
        enable(self.btn_pause, state is MachineState.WORKING)
        enable(self.btn_resume, state is MachineState.PAUSED)
        enable(self.btn_cancel, state in (MachineState.WORKING, MachineState.PAUSED))

    def _refresh_receipts(self) -> None:
        folder = self.settings.receipts_dir
        if not folder.exists():
            return
        mtime = folder.stat().st_mtime
        if mtime == self._receipts_mtime:
            return
        self._receipts_mtime = mtime
        names = {p.local_id: p.name for p in self.settings.printers}
        if self.runtime.cloud:
            names |= {cp.printer_id: cp.config.name for cp in self.runtime.cloud.printers.values() if cp.printer_id}
        self.rtree.delete(*self.rtree.get_children())
        for r in self._receipts()[:200]:
            self.rtree.insert(
                "",
                "end",
                iid=r.receipt_id,
                values=(
                    r.finished_at.astimezone().strftime("%d/%m %H:%M"),
                    names.get(r.machine_id, r.machine_id),
                    r.file_name,
                    OUTCOME_TEXT.get(r.outcome, r.outcome),
                    _fmt_seconds(r.duration_s),
                    r.receipt_sha256[:24] + "…",
                ),
            )

    def _on_close(self) -> None:
        busy = [p.config.name for p in self.runtime.printers.values() if p.tracker and p.tracker.current]
        if busy and not messagebox.askyesno(
            "Sair",
            f"Trabalhos em andamento em: {', '.join(busy)}.\nSe fechar agora, os recibos deles não serão gerados.\n"
            "Sair mesmo assim?",
            parent=self.root,
        ):
            return
        self.runtime.shutdown()
        self.root.destroy()


def main() -> None:
    log_file = _setup_logging()
    log.info("iniciando ICN Conector %s (log: %s)", __version__, log_file)
    if sys.platform == "win32":
        try:
            import ctypes

            ctypes.windll.shcore.SetProcessDpiAwareness(1)
        except Exception:  # noqa: S110 - só melhora a nitidez em telas HiDPI
            pass
    root = tk.Tk()
    app = ConnectorApp(root)
    close_after = os.environ.get("ICN_GUI_AUTOCLOSE")  # usado em teste automatizado
    if close_after:
        root.after(int(float(close_after) * 1000), app._on_close)
    root.mainloop()
