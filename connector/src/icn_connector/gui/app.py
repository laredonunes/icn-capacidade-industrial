"""Tela de status do conector (Tkinter). Vira .exe com PyInstaller.

Rodar: `uv run icn-connector-gui` ou `python -m icn_connector.gui`.
"""

import dataclasses
import logging
import logging.handlers
import os
import secrets
import subprocess
import sys
import tkinter as tk
from collections.abc import Callable
from concurrent.futures import Future
from datetime import datetime
from pathlib import Path
from tkinter import filedialog, messagebox, ttk
from typing import Any
from urllib.parse import urlparse

from icn_connector import __version__
from icn_connector.config import APP_DIR, Settings
from icn_connector.models import MachineKind, MachineState, MachineStatus
from icn_connector.proof import Receipt, verify
from icn_connector.runtime import Runtime

CONFIG_PATH = APP_DIR / "config.json"

# rótulo na tela -> (adapter, porta padrão, usa IP, usa API key)
CONNECTIONS: dict[str, tuple[str, int, bool, bool]] = {
    "Simulador (sem hardware)": ("simulator", 0, False, False),
    "Klipper / Moonraker (K1 com root)": ("moonraker", 7125, True, True),
    "Creality K1 firmware de fábrica (experimental)": ("creality", 9999, True, False),
    "OctoPrint": ("octoprint", 80, True, True),
}
LABEL_BY_ADAPTER = {adapter: label for label, (adapter, *_rest) in CONNECTIONS.items()}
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
    return f"{temp.actual:.1f}{target} °C"


class ConnectorApp:
    def __init__(self, root: tk.Tk) -> None:
        self.root = root
        self.runtime = Runtime()
        self.settings = self._load_settings()
        self._receipts_mtime: float | None = None
        self._connected_label = ""

        root.title(f"ICN Conector {__version__}")
        root.minsize(760, 620)
        root.protocol("WM_DELETE_WINDOW", self._on_close)
        self._build_styles()
        self._build_ui()
        self._load_form(self.settings)
        self.connect()
        self.root.after(500, self._refresh)

    # ---- configuração ------------------------------------------------------

    def _load_settings(self) -> Settings:
        settings = Settings.load(CONFIG_PATH)
        if not settings.receipt_secret:  # segredo próprio desta instalação
            settings = dataclasses.replace(settings, receipt_secret=secrets.token_hex(32))
            settings.save(CONFIG_PATH)
        return settings

    def _form_settings(self) -> Settings:
        label = self.var_conn.get()
        adapter, default_port, uses_ip, _ = CONNECTIONS[label]
        ip = self.var_ip.get().strip()
        if uses_ip and not ip:
            raise ValueError("informe o IP da impressora")
        port_text = self.var_port.get().strip()
        port = int(port_text) if port_text else default_port
        api_port = int(self.var_api_port.get())
        values = {**self.settings.__dict__}
        values.update(
            adapter=adapter,
            machine_id=self.var_machine_id.get().strip() or "maquina-01",
            machine_kind=KINDS[self.var_kind.get()],
            serve_api=self.var_serve_api.get(),
            port=api_port,
        )
        key = self.var_key.get().strip()
        if adapter == "moonraker":
            values.update(moonraker_url=f"http://{ip}:{port}", moonraker_api_key=key)
        elif adapter == "octoprint":
            values.update(octoprint_url=f"http://{ip}:{port}", octoprint_api_key=key)
        elif adapter == "creality":
            values.update(creality_host=ip, creality_port=port)
        return Settings(**values)

    def _load_form(self, s: Settings) -> None:
        self.var_conn.set(LABEL_BY_ADAPTER.get(s.adapter, next(iter(CONNECTIONS))))
        ip, port, key = "", "", ""
        if s.adapter in ("moonraker", "octoprint"):
            url = urlparse(s.moonraker_url if s.adapter == "moonraker" else s.octoprint_url)
            ip, port = url.hostname or "", str(url.port or CONNECTIONS[self.var_conn.get()][1])
            key = s.moonraker_api_key if s.adapter == "moonraker" else s.octoprint_api_key
        elif s.adapter == "creality":
            ip, port = s.creality_host, str(s.creality_port)
        self.var_ip.set(ip)
        self.var_port.set(port)
        self.var_key.set(key)
        self.var_machine_id.set(s.machine_id)
        self.var_kind.set(next(k for k, v in KINDS.items() if v == s.machine_kind))
        self.var_serve_api.set(s.serve_api)
        self.var_api_port.set(str(s.port))
        self._on_conn_changed()

    # ---- interface ---------------------------------------------------------

    def _build_styles(self) -> None:
        style = ttk.Style(self.root)
        if sys.platform != "win32" and "clam" in style.theme_names():
            style.theme_use("clam")
        style.configure("State.TLabel", font=("TkDefaultFont", 20, "bold"))
        style.configure("Big.TLabel", font=("TkDefaultFont", 12))
        style.configure("Muted.TLabel", foreground="#6b7280")

    def _build_ui(self) -> None:
        pad = {"padx": 8, "pady": 4}
        main = ttk.Frame(self.root, padding=10)
        main.pack(fill="both", expand=True)

        # Conexão
        conn = ttk.LabelFrame(main, text="Conexão com a máquina", padding=8)
        conn.pack(fill="x")
        self.var_conn = tk.StringVar()
        self.var_ip = tk.StringVar()
        self.var_port = tk.StringVar()
        self.var_key = tk.StringVar()
        self.var_machine_id = tk.StringVar()
        self.var_kind = tk.StringVar()
        self.var_serve_api = tk.BooleanVar(value=True)
        self.var_api_port = tk.StringVar(value="8080")

        ttk.Label(conn, text="Tipo").grid(row=0, column=0, sticky="w", **pad)
        combo = ttk.Combobox(conn, textvariable=self.var_conn, values=list(CONNECTIONS), state="readonly", width=44)
        combo.grid(row=0, column=1, columnspan=3, sticky="we", **pad)
        combo.bind("<<ComboboxSelected>>", lambda _e: self._on_conn_changed(reset_port=True))

        ttk.Label(conn, text="IP da impressora").grid(row=1, column=0, sticky="w", **pad)
        self.entry_ip = ttk.Entry(conn, textvariable=self.var_ip, width=22)
        self.entry_ip.grid(row=1, column=1, sticky="we", **pad)
        ttk.Label(conn, text="Porta").grid(row=1, column=2, sticky="e", **pad)
        self.entry_port = ttk.Entry(conn, textvariable=self.var_port, width=8)
        self.entry_port.grid(row=1, column=3, sticky="w", **pad)
        self.btn_detect = ttk.Button(conn, text="Detectar", command=self.detect)
        self.btn_detect.grid(row=1, column=4, sticky="we", **pad)

        ttk.Label(conn, text="API key").grid(row=2, column=0, sticky="w", **pad)
        self.entry_key = ttk.Entry(conn, textvariable=self.var_key, show="•", width=22)
        self.entry_key.grid(row=2, column=1, sticky="we", **pad)
        ttk.Label(conn, text="(opcional no Moonraker)", style="Muted.TLabel").grid(
            row=2, column=2, columnspan=3, sticky="w", **pad
        )

        ttk.Label(conn, text="ID da máquina").grid(row=3, column=0, sticky="w", **pad)
        ttk.Entry(conn, textvariable=self.var_machine_id, width=22).grid(row=3, column=1, sticky="we", **pad)
        ttk.Combobox(conn, textvariable=self.var_kind, values=list(KINDS), state="readonly", width=14).grid(
            row=3, column=2, columnspan=2, sticky="w", **pad
        )

        ttk.Checkbutton(conn, text="Expor API para a plataforma na porta", variable=self.var_serve_api).grid(
            row=4, column=0, columnspan=2, sticky="w", **pad
        )
        ttk.Entry(conn, textvariable=self.var_api_port, width=8).grid(row=4, column=2, sticky="w", **pad)
        self.btn_connect = ttk.Button(conn, text="Conectar", command=self.connect)
        self.btn_connect.grid(row=4, column=4, sticky="we", **pad)
        conn.columnconfigure(1, weight=1)

        # Status
        status = ttk.LabelFrame(main, text="Status", padding=10)
        status.pack(fill="x", pady=(10, 0))
        head = ttk.Frame(status)
        head.pack(fill="x")
        self.dot = tk.Canvas(head, width=22, height=22, highlightthickness=0)
        self.dot.pack(side="left", padx=(0, 8))
        self.dot_id = self.dot.create_oval(3, 3, 19, 19, fill="#7b8794", outline="")
        self.lbl_state = ttk.Label(head, text="—", style="State.TLabel")
        self.lbl_state.pack(side="left")
        self.lbl_state_text = ttk.Label(head, text="", style="Muted.TLabel")
        self.lbl_state_text.pack(side="left", padx=12)
        self.lbl_machine = ttk.Label(head, text="", style="Muted.TLabel")
        self.lbl_machine.pack(side="right")

        grid = ttk.Frame(status)
        grid.pack(fill="x", pady=(8, 0))
        self.values: dict[str, ttk.Label] = {}
        fields = [("tool0", "Bico"), ("bed", "Mesa"), ("chamber", "Câmara"), ("metrics", "Spindle / avanço")]
        for i, (key, label) in enumerate(fields):
            ttk.Label(grid, text=label, style="Muted.TLabel").grid(row=0, column=i, sticky="w", padx=8)
            self.values[key] = ttk.Label(grid, text="—", style="Big.TLabel")
            self.values[key].grid(row=1, column=i, sticky="w", padx=8)
            grid.columnconfigure(i, weight=1)

        job = ttk.Frame(status)
        job.pack(fill="x", pady=(12, 0))
        self.lbl_file = ttk.Label(job, text="Nenhum trabalho", style="Big.TLabel")
        self.lbl_file.pack(anchor="w")
        bar = ttk.Frame(job)
        bar.pack(fill="x", pady=4)
        self.progress = ttk.Progressbar(bar, maximum=100)
        self.progress.pack(side="left", fill="x", expand=True)
        self.lbl_pct = ttk.Label(bar, text="0%", width=6, anchor="e")
        self.lbl_pct.pack(side="left", padx=(8, 0))
        self.lbl_times = ttk.Label(job, text="", style="Muted.TLabel")
        self.lbl_times.pack(anchor="w")

        actions = ttk.Frame(status)
        actions.pack(fill="x", pady=(10, 0))
        self.btn_send = ttk.Button(actions, text="Enviar G-code…", command=self.send_file)
        self.btn_pause = ttk.Button(actions, text="Pausar", command=lambda: self._command("pause"))
        self.btn_resume = ttk.Button(actions, text="Retomar", command=lambda: self._command("resume"))
        self.btn_cancel = ttk.Button(actions, text="Cancelar", command=self._confirm_cancel)
        for b in (self.btn_send, self.btn_pause, self.btn_resume, self.btn_cancel):
            b.pack(side="left", padx=(0, 6))

        # Recibos
        rec = ttk.LabelFrame(main, text="Recibos de produção", padding=8)
        rec.pack(fill="both", expand=True, pady=(10, 0))
        cols = ("data", "arquivo", "resultado", "duracao", "hash")
        self.tree = ttk.Treeview(rec, columns=cols, show="headings", height=6)
        for col, title, width in (
            ("data", "Data", 140),
            ("arquivo", "Arquivo", 180),
            ("resultado", "Resultado", 90),
            ("duracao", "Duração", 80),
            ("hash", "Hash do recibo", 220),
        ):
            self.tree.heading(col, text=title)
            self.tree.column(col, width=width, anchor="w")
        scroll = ttk.Scrollbar(rec, orient="vertical", command=self.tree.yview)
        self.tree.configure(yscrollcommand=scroll.set)
        self.tree.grid(row=0, column=0, sticky="nsew")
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

    def _on_conn_changed(self, reset_port: bool = False) -> None:
        _, default_port, uses_ip, uses_key = CONNECTIONS[self.var_conn.get()]
        for widget in (self.entry_ip, self.entry_port, self.btn_detect):
            widget.configure(state="normal" if uses_ip else "disabled")
        self.entry_key.configure(state="normal" if uses_key else "disabled")
        if reset_port:
            self.var_port.set(str(default_port) if default_port else "")

    # ---- ações -------------------------------------------------------------

    def _await(
        self,
        future: Future,
        on_ok: Callable[[Any], None] | None = None,
        title: str = "Erro",
        always: Callable[[], None] | None = None,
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
                messagebox.showerror(title, str(exc), parent=self.root)
            elif on_ok is not None:
                on_ok(future.result())

        check()

    def connect(self) -> None:
        try:
            settings = self._form_settings()
        except ValueError as exc:
            messagebox.showerror("Configuração", str(exc), parent=self.root)
            return
        self.settings = settings
        settings.save(CONFIG_PATH)
        self._connected_label = self.var_conn.get()
        self._receipts_mtime = None
        self.btn_connect.configure(state="disabled")

        def done(_: Any) -> None:
            if self.runtime.api_error:
                messagebox.showwarning("API", self.runtime.api_error, parent=self.root)

        self._await(
            self.runtime.start(settings),
            done,
            "Falha ao conectar",
            always=lambda: self.btn_connect.configure(state="normal"),
        )

    def detect(self) -> None:
        ip = self.var_ip.get().strip()
        if not ip:
            messagebox.showinfo("Detectar", "Digite o IP da impressora.", parent=self.root)
            return
        self.btn_detect.configure(state="disabled", text="Procurando…")

        def done(found: list) -> None:
            if not found:
                messagebox.showwarning(
                    "Detectar",
                    f"Nada encontrado em {ip}.\nConfira se a impressora está ligada e na mesma rede.",
                    parent=self.root,
                )
                return
            best = found[0]
            self.var_conn.set(LABEL_BY_ADAPTER[best.adapter])
            self._on_conn_changed()
            self.var_port.set(str(best.port))
            lines = "\n".join(f"• {d.detail} (porta {d.port})" for d in found)
            messagebox.showinfo("Detectar", f"Encontrado em {ip}:\n{lines}\n\nClique em Conectar.", parent=self.root)

        self._await(
            self.runtime.detect(ip),
            done,
            "Detectar",
            always=lambda: self.btn_detect.configure(state="normal", text="Detectar"),
        )

    def send_file(self) -> None:
        tracker = self.runtime.tracker
        if tracker is None:
            return
        path = filedialog.askopenfilename(
            parent=self.root,
            title="Escolha o arquivo G-code",
            filetypes=[("G-code", "*.gcode *.gco *.g *.nc *.ngc *.tap"), ("Todos", "*.*")],
        )
        if not path:
            return
        file = Path(path)
        self._await(self.runtime.call(tracker.submit(file.name, file.read_bytes())), title="Enviar G-code")

    def _command(self, action: str) -> None:
        tracker = self.runtime.tracker
        if tracker is not None:
            self._await(self.runtime.call(getattr(tracker, action)()), title=action.capitalize())

    def _confirm_cancel(self) -> None:
        if messagebox.askyesno("Cancelar", "Cancelar o trabalho em andamento?", parent=self.root):
            self._command("cancel")

    def _selected_receipt(self) -> Receipt | None:
        tracker = self.runtime.tracker
        selection = self.tree.selection()
        if tracker is None or not selection:
            messagebox.showinfo("Recibos", "Selecione um recibo na lista.", parent=self.root)
            return None
        return tracker.get_receipt(selection[0])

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
            opener = "open" if sys.platform == "darwin" else "xdg-open"
            subprocess.Popen([opener, str(folder)])  # noqa: S603

    # ---- atualização periódica ---------------------------------------------

    def _refresh(self) -> None:
        try:
            tracker = self.runtime.tracker
            self._show_status(tracker.last_status if tracker else None, tracker is not None and tracker.current is not None)
            self._refresh_receipts()
            self._refresh_footer()
        except Exception:
            log.exception("falha ao atualizar a tela")
        self.root.after(500, self._refresh)

    def _show_status(self, status: MachineStatus | None, tracking: bool) -> None:
        if status is None:
            self.lbl_state.configure(text="CONECTANDO…")
            self.dot.itemconfigure(self.dot_id, fill="#7b8794")
            self._set_buttons(None, tracking)
            return
        text, color = STATE_STYLE[status.state]
        self.lbl_state.configure(text=text)
        self.dot.itemconfigure(self.dot_id, fill=color)
        self.lbl_state_text.configure(text=status.state_text[:80])
        self.lbl_machine.configure(text=f"{status.machine_id} · {status.adapter}")

        for key in ("tool0", "bed", "chamber"):
            self.values[key].configure(text=_fmt_temp(status.temperatures.get(key)))
        if status.metrics:
            rpm = status.metrics.get("spindle_rpm", 0)
            feed = status.metrics.get("feed_mm_min", 0)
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
            suffix = "  (acompanhando, gera recibo)" if tracking else ""
            self.lbl_file.configure(text=f"{job.file_name}{suffix}")
            self.progress["value"] = job.progress * 100
            self.lbl_pct.configure(text=f"{job.progress:.0%}")
            self.lbl_times.configure(
                text=f"Decorrido {_fmt_seconds(job.elapsed_s)}   ·   Restante {_fmt_seconds(job.remaining_s)}"
            )
        self._set_buttons(status.state, tracking)

    def _set_buttons(self, state: MachineState | None, tracking: bool) -> None:
        def enable(button: ttk.Button, on: bool) -> None:
            button.configure(state="normal" if on else "disabled")

        enable(self.btn_send, state is MachineState.IDLE and not tracking)
        enable(self.btn_pause, state is MachineState.WORKING)
        enable(self.btn_resume, state is MachineState.PAUSED)
        enable(self.btn_cancel, state in (MachineState.WORKING, MachineState.PAUSED))

    def _refresh_receipts(self) -> None:
        tracker = self.runtime.tracker
        folder = self.settings.receipts_dir
        if tracker is None or not folder.exists():
            return
        mtime = folder.stat().st_mtime
        if mtime == self._receipts_mtime:
            return
        self._receipts_mtime = mtime
        self.tree.delete(*self.tree.get_children())
        for r in tracker.list_receipts()[:200]:
            when = r.finished_at.astimezone().strftime("%d/%m %H:%M:%S")
            self.tree.insert(
                "",
                "end",
                iid=r.receipt_id,
                values=(when, r.file_name, OUTCOME_TEXT.get(r.outcome, r.outcome), _fmt_seconds(r.duration_s),
                        r.receipt_sha256[:24] + "…"),
            )

    def _refresh_footer(self) -> None:
        rt = self.runtime
        if rt.api_url:
            api = f"API: {rt.api_url}/docs"
        elif rt.api_error:
            api = f"API: {rt.api_error}"
        else:
            api = "API desligada"
        now = datetime.now().strftime("%H:%M:%S")
        self.footer.configure(text=f"{api}   ·   recibos em {self.settings.receipts_dir}   ·   {now}")

    def _on_close(self) -> None:
        tracker = self.runtime.tracker
        if tracker is not None and tracker.current is not None and not messagebox.askyesno(
            "Sair",
            "Há um trabalho sendo acompanhado. Se fechar agora, o recibo dele não será gerado.\nSair mesmo assim?",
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
