# -*- coding: utf-8 -*-
"""
ArcMap MCP Studio - panel kendali server MCP "arcmap" (Python 3 + tkinter).

Tab:
  1. Sinkron Klien  : daftarkan server ke Claude Desktop, Claude Code, Codex, Antigravity
  2. Server & Log   : tes server MCP (handshake + ping ArcMap), cek dependensi,
                      proses server yang sedang jalan, dan log job latar belakang
  3. Pengaturan     : jalur Python, skrip server, ArcGIS Python 2.7, ArcMap.exe, env tambahan

Jalankan:  C:\\arcmap-mcp\\.venv\\Scripts\\pythonw.exe C:\\arcmap-mcp\\studio\\mcp_studio.py [--tab sync|server|settings]
Biasanya dibuka dari toolbar "AI AGENT (MCP)" di ArcMap.
"""
from __future__ import annotations

import json
import os
import queue
import subprocess
import sys
import tempfile
import threading
import time
import tkinter as tk
import webbrowser
from tkinter import filedialog, messagebox, ttk

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import mcp_clients as mc  # noqa: E402

VERSION = "1.0"
AUTHOR = "Muhammad Iqbal Maulana"
LINKEDIN = "https://www.linkedin.com/in/muhammad-iqbal-maulana-80939234a/"
NO_WINDOW = getattr(subprocess, "CREATE_NO_WINDOW", 0)
JOBS_DIR = os.environ.get("ARCMAP_MCP_JOBS_DIR",
                          os.path.join(tempfile.gettempdir(), "arcmap_mcp_jobs"))

# warna (gelap, mirip panel ArcGIS Pro AI Agent)
BG = "#0f1720"
PANEL = "#16212c"
CARD = "#1c2a37"
FG = "#e6edf3"
MUTED = "#8b9bab"
ACCENT = "#22c55e"
BLUE = "#3b82f6"
WARN = "#f59e0b"
ERR = "#ef4444"
STATE_COLOR = {"ok": ACCENT, "diff": WARN, "absent": MUTED, "missing": "#55606b", "error": ERR}
STATE_ICON = {"ok": "●", "diff": "◐", "absent": "○", "missing": "–", "error": "✕"}


# =============================================================================== helpers
def open_path(path: str) -> None:
    try:
        if os.path.isdir(path) or os.path.isfile(path):
            os.startfile(path)  # type: ignore[attr-defined]
        else:
            os.startfile(os.path.dirname(path))  # type: ignore[attr-defined]
    except Exception as exc:
        messagebox.showerror("Gagal membuka", "%s\n\n%s" % (path, exc))


def clean_env(extra: dict) -> dict:
    env = dict(os.environ)
    for k in ("PYTHONHOME", "PYTHONPATH", "VIRTUAL_ENV"):
        env.pop(k, None)
    env.update(extra or {})
    env["PYTHONIOENCODING"] = "utf-8"
    env["PYTHONUNBUFFERED"] = "1"
    return env


def mcp_selftest(s: dict, log, timeout: float = 60.0) -> dict:
    """Jalankan server lewat stdio persis seperti klien AI, lalu:
    initialize -> tools/list -> tools/call ping. Kembalikan ringkasan."""
    cmd = [s["python_exe"], s["server_script"]]
    log("$ " + " ".join('"%s"' % c if " " in c else c for c in cmd))
    if not os.path.isfile(s["python_exe"]):
        return {"ok": False, "error": "Python tidak ditemukan: " + s["python_exe"]}
    if not os.path.isfile(s["server_script"]):
        return {"ok": False, "error": "Skrip server tidak ditemukan: " + s["server_script"]}
    t0 = time.time()
    proc = subprocess.Popen(cmd, stdin=subprocess.PIPE, stdout=subprocess.PIPE,
                            stderr=subprocess.PIPE, env=clean_env(s.get("env", {})),
                            cwd=os.path.dirname(os.path.abspath(s["server_script"])), creationflags=NO_WINDOW)
    lines: "queue.Queue[str]" = queue.Queue()
    errs: list = []

    def rd_out():
        for raw in proc.stdout:
            lines.put(raw.decode("utf-8", "replace"))

    def rd_err():
        for raw in proc.stderr:
            errs.append(raw.decode("utf-8", "replace").rstrip())

    threading.Thread(target=rd_out, daemon=True).start()
    threading.Thread(target=rd_err, daemon=True).start()

    def send(obj):
        proc.stdin.write((json.dumps(obj) + "\n").encode("utf-8"))
        proc.stdin.flush()

    def recv(want_id, limit):
        end = time.time() + limit
        while time.time() < end:
            if proc.poll() is not None and lines.empty():
                raise RuntimeError("Server berhenti (exit %s).\n%s" % (proc.returncode, "\n".join(errs[-15:])))
            try:
                ln = lines.get(timeout=0.3)
            except queue.Empty:
                continue
            try:
                msg = json.loads(ln)
            except ValueError:
                continue
            if msg.get("id") == want_id:
                return msg
        raise TimeoutError("Tidak ada jawaban dari server dalam %d detik." % limit)

    out = {"ok": False}
    try:
        send({"jsonrpc": "2.0", "id": 1, "method": "initialize",
              "params": {"protocolVersion": "2025-06-18", "capabilities": {},
                         "clientInfo": {"name": "arcmap-mcp-studio", "version": VERSION}}})
        init = recv(1, timeout)
        info = init.get("result", {}).get("serverInfo", {})
        log("✓ initialize: %s %s (%.1f dtk)" % (info.get("name", "?"), info.get("version", ""), time.time() - t0))
        send({"jsonrpc": "2.0", "method": "notifications/initialized"})
        send({"jsonrpc": "2.0", "id": 2, "method": "tools/list", "params": {}})
        tools = recv(2, 30).get("result", {}).get("tools", [])
        log("✓ tools/list: %d tool" % len(tools))
        out["tools"] = [t.get("name") for t in tools]
        send({"jsonrpc": "2.0", "id": 3, "method": "tools/call",
              "params": {"name": "ping", "arguments": {}}})
        res = recv(3, 45).get("result", {})
        txt = "".join(c.get("text", "") for c in res.get("content", []) if c.get("type") == "text")
        try:
            data = json.loads(txt)
        except ValueError:
            data = {"raw": txt}
        d = data.get("data", data)
        if d.get("connected"):
            insts = d.get("instances") or []
            log("✓ ping: ArcMap terhubung (%d jendela)" % len(insts))
            for i in insts:
                log("    • %s | data frame: %s | %s layer" % (i.get("caption"), i.get("active_data_frame"), i.get("layer_count")))
        else:
            log("! ping: server jalan, tapi ArcMap tidak terdeteksi. Buka ArcMap lalu tes lagi.")
        out.update(ok=True, arcmap_connected=bool(d.get("connected")))
    except Exception as exc:
        out["error"] = str(exc)
    finally:
        try:
            proc.stdin.close()
            proc.terminate()
            proc.wait(5)
        except Exception:
            try:
                proc.kill()
            except Exception:
                pass
    out["elapsed_s"] = round(time.time() - t0, 1)
    return out


def check_deps(s: dict, log) -> None:
    for label, p in (("Python 3 (venv)", s["python_exe"]), ("Skrip server", s["server_script"]),
                     ("ArcGIS Python 2.7", s["env"].get("ARCGIS_PYTHON27", "")),
                     ("ArcMap.exe", s["env"].get("ARCMAP_EXE", ""))):
        log("%s %-18s %s" % ("✓" if p and os.path.isfile(p) else "✕", label, p or "(kosong)"))
    if not os.path.isfile(s["python_exe"]):
        return
    code = ("import importlib,sys;print('Python',sys.version.split()[0])\n"
            "for m in ['mcp','geopandas','pyogrio','shapely','pyproj','rasterio','whitebox','duckdb']:\n"
            "  try:\n    x=importlib.import_module(m);print('✓',m,getattr(x,'__version__',''))\n"
            "  except Exception as e:\n    print('✕',m,'-',str(e)[:80])")
    try:
        r = subprocess.run([s["python_exe"], "-c", code], capture_output=True, timeout=120,
                           env=clean_env({}), creationflags=NO_WINDOW)
        for ln in (r.stdout + r.stderr).decode("utf-8", "replace").splitlines():
            log("   " + ln)
    except Exception as exc:
        log("✕ Gagal cek paket: %s" % exc)
    log("Jika ada ✕ pada paket: buka CMD di C:\\arcmap-mcp lalu jalankan "
        "\".venv\\Scripts\\pip install -r requirements.txt\"")


def list_server_processes() -> list:
    ps = ("Get-CimInstance Win32_Process | Where-Object { $_.CommandLine -like '*arcmap_mcp_server.py*' } | "
          "ForEach-Object { $p = Get-CimInstance Win32_Process -Filter (\"ProcessId=\" + $_.ParentProcessId) "
          "-ErrorAction SilentlyContinue; [pscustomobject]@{pid=$_.ProcessId; name=$_.Name; "
          "parent=$(if($p){$p.Name}else{''}); started=$_.CreationDate.ToString('HH:mm:ss'); "
          "mem=[math]::Round($_.WorkingSetSize/1MB)} } | ConvertTo-Json -Compress")
    r = subprocess.run(["powershell", "-NoProfile", "-Command", ps], capture_output=True,
                       timeout=30, creationflags=NO_WINDOW)
    txt = r.stdout.decode("utf-8", "replace").strip()
    if not txt:
        return []
    data = json.loads(txt)
    return data if isinstance(data, list) else [data]


def list_jobs(limit: int = 60) -> list:
    if not os.path.isdir(JOBS_DIR):
        return []
    items = []
    for name in os.listdir(JOBS_DIR):
        d = os.path.join(JOBS_DIR, name)
        if not os.path.isdir(d):
            continue
        res_p = os.path.join(d, "result.json")
        st, label = "berjalan?", ""
        if os.path.isfile(res_p):
            try:
                with open(res_p, "r", encoding="utf-8") as f:
                    r = json.load(f)
                st = r.get("status") or ("selesai" if r.get("ok") else "gagal")
                label = r.get("label", "")
            except Exception:
                st = "?"
        mt = max((os.path.getmtime(os.path.join(d, f)) for f in os.listdir(d)), default=os.path.getmtime(d))
        items.append({"id": name, "dir": d, "status": st, "label": label, "mtime": mt})
    items.sort(key=lambda x: x["mtime"], reverse=True)
    return items[:limit]


def tail(path: str, max_bytes: int = 60_000) -> str:
    try:
        with open(path, "rb") as f:
            f.seek(0, 2)
            n = f.tell()
            f.seek(max(0, n - max_bytes))
            return f.read().decode("utf-8", "replace")
    except OSError:
        return ""


# =============================================================================== UI
class Studio(tk.Tk):
    def __init__(self, start_tab: str = "sync"):
        super().__init__()
        self.title("ArcMap MCP Studio \u2014 by " + AUTHOR)
        self.geometry("900x690")
        self.minsize(760, 520)
        self.configure(bg=BG)
        try:
            self.iconbitmap(default="")
        except Exception:
            pass
        self.settings = mc.load_settings()
        self.ui_q: "queue.Queue" = queue.Queue()
        self._style()
        self._header()
        self._footer()
        self.nb = ttk.Notebook(self)
        self.nb.pack(fill="both", expand=True, padx=10, pady=(0, 10))
        self.tab_sync = ttk.Frame(self.nb, style="Panel.TFrame")
        self.tab_server = ttk.Frame(self.nb, style="Panel.TFrame")
        self.tab_settings = ttk.Frame(self.nb, style="Panel.TFrame")
        self.nb.add(self.tab_sync, text="  ⇄  Sinkron Klien  ")
        self.nb.add(self.tab_server, text="  ▤  Server & Log  ")
        self.nb.add(self.tab_settings, text="  ⚙  Pengaturan  ")
        self._build_sync()
        self._build_server()
        self._build_settings()
        self.nb.select({"server": 1, "settings": 2}.get(start_tab, 0))
        self.nb.bind("<<NotebookTabChanged>>",
                     lambda e: self.refresh_procs() if self.nb.index(self.nb.select()) == 1 else None)
        self.after(100, self._pump)
        self.refresh_sync()
        self.refresh_jobs()
        self.after(3000, self._auto_refresh)

    # ------------------------------------------------------------------ style
    def _style(self):
        st = ttk.Style(self)
        st.theme_use("clam")
        f = ("Segoe UI", 10)
        st.configure(".", background=PANEL, foreground=FG, fieldbackground=CARD, font=f,
                     bordercolor="#26384a", lightcolor=PANEL, darkcolor=PANEL)
        st.configure("Panel.TFrame", background=PANEL)
        st.configure("Card.TFrame", background=CARD)
        st.configure("Head.TFrame", background=BG)
        st.configure("TLabel", background=PANEL, foreground=FG)
        st.configure("Card.TLabel", background=CARD)
        st.configure("Muted.TLabel", background=PANEL, foreground=MUTED, font=("Segoe UI", 9))
        st.configure("CardMuted.TLabel", background=CARD, foreground=MUTED, font=("Segoe UI", 9))
        st.configure("H.TLabel", background=PANEL, font=("Segoe UI Semibold", 11))
        st.configure("TNotebook", background=BG, borderwidth=0)
        st.configure("TNotebook.Tab", background=BG, foreground=MUTED, padding=(10, 6))
        st.map("TNotebook.Tab", background=[("selected", PANEL)], foreground=[("selected", FG)])
        st.configure("TButton", background="#24364a", foreground=FG, padding=(10, 5), borderwidth=0)
        st.map("TButton", background=[("active", "#2e4560"), ("disabled", "#1b2632")],
               foreground=[("disabled", "#5b6875")])
        st.configure("Accent.TButton", background="#15803d", foreground="white")
        st.map("Accent.TButton", background=[("active", ACCENT)])
        st.configure("TCheckbutton", background=CARD, foreground=FG)
        st.map("TCheckbutton", background=[("active", CARD)])
        st.configure("TEntry", fieldbackground=CARD, foreground=FG, insertcolor=FG)
        st.configure("Treeview", background=CARD, fieldbackground=CARD, foreground=FG, rowheight=24,
                     borderwidth=0)
        st.configure("Treeview.Heading", background="#203041", foreground=MUTED)
        st.map("Treeview", background=[("selected", "#1e3a5f")])
        st.configure("Vertical.TScrollbar", background="#24364a", troughcolor="#0b131b",
                     arrowcolor=MUTED, borderwidth=0)

    def _header(self):
        h = ttk.Frame(self, style="Head.TFrame")
        h.pack(fill="x", padx=12, pady=(10, 8))
        c = tk.Canvas(h, width=14, height=14, bg=BG, highlightthickness=0)
        c.create_oval(2, 2, 12, 12, fill=ACCENT, outline="")
        c.pack(side="left", padx=(0, 8))
        tk.Label(h, text="ArcMap MCP Studio", bg=BG, fg=FG, font=("Segoe UI Semibold", 13)).pack(side="left")
        tk.Label(h, text=" v" + VERSION, bg=BG, fg=MUTED, font=("Segoe UI", 9)).pack(side="left", pady=(4, 0))
        self.lbl_head = tk.Label(h, text="", bg=BG, fg=MUTED, font=("Segoe UI", 9))
        self.lbl_head.pack(side="right")
        self.lbl_head.configure(text="server: %s  •  %s" % (self.settings["server_name"], mc.BASE_DIR))

    def _footer(self):
        f = tk.Frame(self, bg=BG)
        f.pack(side="bottom", fill="x", padx=12, pady=(0, 8))
        tk.Label(f, text="\u00a9 2026 dibuat oleh ", bg=BG, fg=MUTED, font=("Segoe UI", 9)).pack(side="left")
        tk.Label(f, text=AUTHOR, bg=BG, fg=FG, font=("Segoe UI Semibold", 9)).pack(side="left")
        lk = tk.Label(f, text="in  Support: Follow LinkedIn  \u2197", bg="#0a66c2", fg="white",
                      font=("Segoe UI Semibold", 9), padx=10, pady=3, cursor="hand2")
        lk.pack(side="right")
        lk.bind("<Button-1>", lambda e: webbrowser.open(LINKEDIN))
        lk.bind("<Enter>", lambda e: lk.configure(bg="#004182"))
        lk.bind("<Leave>", lambda e: lk.configure(bg="#0a66c2"))
        tk.Label(f, text="Suka tool ini? ", bg=BG, fg=MUTED, font=("Segoe UI", 9)).pack(side="right", padx=(0, 6))

    # ------------------------------------------------------------------ thread helpers
    def run_bg(self, fn, done=None):
        def wrap():
            try:
                r = fn()
            except Exception as exc:
                r = exc
            if done:
                self.ui_q.put(lambda: done(r))
        threading.Thread(target=wrap, daemon=True).start()

    def _pump(self):
        try:
            while True:
                self.ui_q.get_nowait()()
        except queue.Empty:
            pass
        self.after(100, self._pump)

    def log_to(self, widget):
        def log(msg):
            def put():
                widget.configure(state="normal")
                widget.insert("end", msg + "\n")
                widget.see("end")
                widget.configure(state="disabled")
            self.ui_q.put(put)
        return log

    def _textbox(self, parent, height=10):
        fr = ttk.Frame(parent, style="Panel.TFrame")
        t = tk.Text(fr, height=height, bg="#0b131b", fg="#cfd8e3", insertbackground=FG,
                    font=("Consolas", 9), relief="flat", wrap="word", state="disabled",
                    padx=8, pady=6)
        sb = ttk.Scrollbar(fr, command=t.yview)
        t.configure(yscrollcommand=sb.set)
        sb.pack(side="right", fill="y")
        t.pack(side="left", fill="both", expand=True)
        return fr, t

    # ================================================================== TAB 1: SINKRON
    def _build_sync(self):
        p = self.tab_sync
        top = ttk.Frame(p, style="Panel.TFrame")
        top.pack(fill="x", padx=14, pady=(12, 4))
        ttk.Label(top, text="Daftarkan server MCP 'arcmap' ke aplikasi AI", style="H.TLabel").pack(anchor="w")
        ttk.Label(top, style="Muted.TLabel",
                  text="Sekali klik, entri server ditulis ke file config tiap aplikasi. File lama "
                       "otomatis dicadangkan (.bak-tanggal). Server MCP lain tidak diubah.").pack(anchor="w")

        self.cards = ttk.Frame(p, style="Panel.TFrame")
        self.cards.pack(fill="x", padx=14, pady=8)
        self.sync_vars = {}

        bar = ttk.Frame(p, style="Panel.TFrame")
        bar.pack(fill="x", padx=14, pady=4)
        ttk.Button(bar, text="⇄  Sinkronkan yang dicentang", style="Accent.TButton",
                   command=self.do_sync).pack(side="left")
        ttk.Button(bar, text="Hapus dari yang dicentang", command=self.do_remove).pack(side="left", padx=6)
        ttk.Button(bar, text="↻ Muat ulang status", command=self.refresh_sync).pack(side="left")
        ttk.Button(bar, text="Salin JSON config", command=self.copy_json).pack(side="right")

        fr, self.sync_log = self._textbox(p, 8)
        fr.pack(fill="both", expand=True, padx=14, pady=(6, 12))

    def refresh_sync(self):
        for w in self.cards.winfo_children():
            w.destroy()
        rows = mc.status_all(self.settings)
        for i, st in enumerate(rows):
            card = ttk.Frame(self.cards, style="Card.TFrame", padding=(10, 7))
            card.grid(row=i // 2, column=i % 2, sticky="nsew", padx=4, pady=4)
            self.cards.columnconfigure(i % 2, weight=1)
            var = self.sync_vars.get(st["key"])
            if var is None:
                var = tk.BooleanVar(value=st["state"] != "missing")
                self.sync_vars[st["key"]] = var
            line = ttk.Frame(card, style="Card.TFrame")
            line.pack(fill="x")
            cb = ttk.Checkbutton(line, text=st["label"], variable=var)
            cb.pack(side="left")
            if st["state"] == "missing":
                var.set(False)
                cb.state(["disabled"])
            tk.Label(line, text="%s %s" % (STATE_ICON[st["state"]], st["text"]), bg=CARD,
                     fg=STATE_COLOR[st["state"]], font=("Segoe UI", 9)).pack(side="right")
            pl = ttk.Frame(card, style="Card.TFrame")
            pl.pack(fill="x", pady=(3, 0))
            lk = tk.Label(pl, text="buka", bg=CARD, fg=BLUE, cursor="hand2", font=("Segoe UI", 9, "underline"))
            lk.pack(side="right")
            path_txt = st["path"] if len(st["path"]) <= 52 else "…" + st["path"][-51:]
            ttk.Label(pl, text=path_txt, style="CardMuted.TLabel").pack(side="left")
            lk.bind("<Button-1>", lambda e, path=st["path"]: open_path(path))
            if st.get("note"):
                ttk.Label(card, text=st["note"], style="CardMuted.TLabel", wraplength=380).pack(anchor="w")

    def _checked(self):
        return [k for k, v in self.sync_vars.items() if v.get()]

    def do_sync(self):
        keys = self._checked()
        if not keys:
            messagebox.showinfo("Sinkron", "Centang minimal satu aplikasi.")
            return
        log = self.log_to(self.sync_log)
        log("— Sinkron %s —" % time.strftime("%H:%M:%S"))

        def done(res):
            if isinstance(res, Exception):
                log("✕ %s" % res)
            else:
                for r in res:
                    if r.get("ok"):
                        log("✓ %-26s %s" % (r["label"], r.get("path", "")))
                        if r.get("backup"):
                            log("    cadangan: %s" % r["backup"])
                    else:
                        log("✕ %-26s %s" % (r["label"], r.get("error") or r.get("message")))
                log("Selesai. Restart / refresh aplikasi AI agar server terbaca.")
            self.refresh_sync()
        self.run_bg(lambda: mc.sync_all(self.settings, keys), done)

    def do_remove(self):
        keys = self._checked()
        if not keys or not messagebox.askyesno(
                "Hapus", "Hapus server '%s' dari config aplikasi yang dicentang?\n(File lama tetap dicadangkan.)"
                % self.settings["server_name"]):
            return
        log = self.log_to(self.sync_log)

        def done(res):
            for r in (res if not isinstance(res, Exception) else []):
                log("%s %-26s %s" % ("✓" if r.get("ok") else "✕", r["label"],
                                     r.get("message") or r.get("error") or "dihapus"))
            self.refresh_sync()
        self.run_bg(lambda: mc.remove_all(self.settings, keys), done)

    def copy_json(self):
        txt = json.dumps({"mcpServers": {self.settings["server_name"]: mc.server_entry(self.settings)}},
                         indent=2, ensure_ascii=False)
        self.clipboard_clear()
        self.clipboard_append(txt)
        self.log_to(self.sync_log)("JSON config disalin ke clipboard (untuk Cursor, VS Code, dll.).")

    # ================================================================== TAB 2: SERVER & LOG
    def _build_server(self):
        p = self.tab_server
        pw = ttk.PanedWindow(p, orient="vertical")
        pw.pack(fill="both", expand=True, padx=10, pady=10)

        # -- pemeriksaan
        a = ttk.Frame(pw, style="Panel.TFrame")
        bar = ttk.Frame(a, style="Panel.TFrame")
        bar.pack(fill="x")
        ttk.Label(bar, text="Pemeriksaan server", style="H.TLabel").pack(side="left")
        self.btn_test = ttk.Button(bar, text="▶ Tes Server + Ping ArcMap", style="Accent.TButton",
                                   command=self.do_selftest)
        self.btn_test.pack(side="right")
        ttk.Button(bar, text="Cek Dependensi", command=self.do_deps).pack(side="right", padx=6)
        fr, self.srv_log = self._textbox(a, 7)
        fr.pack(fill="both", expand=True, pady=(6, 0))
        pw.add(a, weight=2)

        # -- proses aktif
        b = ttk.Frame(pw, style="Panel.TFrame")
        bar = ttk.Frame(b, style="Panel.TFrame")
        bar.pack(fill="x", pady=(8, 0))
        ttk.Label(bar, text="Proses server yang sedang jalan", style="H.TLabel").pack(side="left")
        ttk.Label(bar, text="  (dijalankan otomatis oleh Claude/Codex/Antigravity)",
                  style="Muted.TLabel").pack(side="left")
        ttk.Button(bar, text="Hentikan terpilih", command=self.kill_proc).pack(side="right")
        ttk.Button(bar, text="↻", width=3, command=self.refresh_procs).pack(side="right", padx=6)
        self.tv_proc = ttk.Treeview(b, columns=("pid", "parent", "started", "mem"), show="headings", height=3)
        for c, t, w in (("pid", "PID", 80), ("parent", "Dijalankan oleh", 260), ("started", "Mulai", 90),
                        ("mem", "Memori (MB)", 100)):
            self.tv_proc.heading(c, text=t)
            self.tv_proc.column(c, width=w, anchor="w")
        self.tv_proc.pack(fill="both", expand=True, pady=(6, 0))
        pw.add(b, weight=1)

        # -- log job
        c = ttk.Frame(pw, style="Panel.TFrame")
        bar = ttk.Frame(c, style="Panel.TFrame")
        bar.pack(fill="x", pady=(8, 0))
        ttk.Label(bar, text="Log job (geoprocessing & turbo)", style="H.TLabel").pack(side="left")
        ttk.Button(bar, text="Buka folder log", command=lambda: open_path(JOBS_DIR)).pack(side="right")
        self.auto_var = tk.BooleanVar(value=True)
        tk.Checkbutton(bar, text="auto-refresh", variable=self.auto_var, bg=PANEL, fg=MUTED,
                       selectcolor=CARD, activebackground=PANEL, activeforeground=FG,
                       font=("Segoe UI", 9)).pack(side="right", padx=6)
        body = ttk.Frame(c, style="Panel.TFrame")
        body.pack(fill="both", expand=True, pady=(6, 0))
        self.tv_jobs = ttk.Treeview(body, columns=("time", "status"), show="tree headings", height=6)
        self.tv_jobs.heading("#0", text="Job ID")
        self.tv_jobs.column("#0", width=130)
        self.tv_jobs.heading("time", text="Waktu")
        self.tv_jobs.column("time", width=120)
        self.tv_jobs.heading("status", text="Status")
        self.tv_jobs.column("status", width=80)
        self.tv_jobs.pack(side="left", fill="y")
        self.tv_jobs.bind("<<TreeviewSelect>>", lambda e: self.show_job())
        fr, self.job_text = self._textbox(body, 8)
        fr.pack(side="left", fill="both", expand=True, padx=(6, 0))
        pw.add(c, weight=3)
        self._jobs_cache = {}

    def do_selftest(self):
        self.btn_test.state(["disabled"])
        log = self.log_to(self.srv_log)
        log("— Tes server %s —" % time.strftime("%H:%M:%S"))

        def done(r):
            self.btn_test.state(["!disabled"])
            if isinstance(r, Exception):
                log("✕ %s" % r)
            elif r.get("ok"):
                log("✓ Server MCP sehat (%s dtk). Siap dipakai Claude / Codex / Antigravity." % r["elapsed_s"])
            else:
                log("✕ Gagal: %s" % r.get("error"))
            self.refresh_procs()
        self.run_bg(lambda: mcp_selftest(self.settings, log), done)

    def do_deps(self):
        log = self.log_to(self.srv_log)
        log("— Cek dependensi —")
        self.run_bg(lambda: check_deps(self.settings, log))

    def refresh_procs(self):
        def done(r):
            self.tv_proc.delete(*self.tv_proc.get_children())
            if isinstance(r, Exception):
                return
            for pr in r:
                self.tv_proc.insert("", "end", iid=str(pr.get("pid")),
                                    values=(pr.get("pid"), pr.get("parent"), pr.get("started"), pr.get("mem")))
        self.run_bg(list_server_processes, done)

    def kill_proc(self):
        sel = self.tv_proc.selection()
        if not sel:
            return
        if not messagebox.askyesno("Hentikan", "Hentikan proses server PID %s?\nAplikasi AI yang memakainya "
                                   "akan memulai ulang server saat dibutuhkan." % ", ".join(sel)):
            return
        for pid in sel:
            subprocess.run(["taskkill", "/PID", pid, "/T", "/F"], capture_output=True, creationflags=NO_WINDOW)
        self.after(800, self.refresh_procs)

    def refresh_jobs(self):
        jobs = list_jobs()
        sel = self.tv_jobs.selection()
        self.tv_jobs.delete(*self.tv_jobs.get_children())
        self._jobs_cache = {j["id"]: j for j in jobs}
        for j in jobs:
            self.tv_jobs.insert("", "end", iid=j["id"], text=j["id"],
                                values=(time.strftime("%d/%m %H:%M:%S", time.localtime(j["mtime"])), j["status"]))
        if sel and sel[0] in self._jobs_cache:
            self.tv_jobs.selection_set(sel[0])
        elif not sel and jobs:
            self.tv_jobs.selection_set(jobs[0]["id"])

    def show_job(self):
        sel = self.tv_jobs.selection()
        if not sel or sel[0] not in self._jobs_cache:
            return
        d = self._jobs_cache[sel[0]]["dir"]
        txt = tail(os.path.join(d, "stdout.txt"))
        lines = [ln for ln in txt.splitlines() if not ln.startswith("__ARCMAP_MCP_JSON__:")]
        parts = ["\n".join(lines[-200:])]
        err = tail(os.path.join(d, "stderr.txt"), 8000).strip()
        if err:
            parts.append("── stderr ──\n" + err)
        res = tail(os.path.join(d, "result.json"), 8000).strip()
        if res:
            parts.append("── hasil ──\n" + res)
        body = "\n\n".join(p for p in parts if p.strip()) or "(log kosong)"
        t = self.job_text
        at_end = t.yview()[1] > 0.98
        t.configure(state="normal")
        t.delete("1.0", "end")
        t.insert("end", body)
        if at_end:
            t.see("end")
        t.configure(state="disabled")

    def _auto_refresh(self):
        try:
            if self.auto_var.get() and self.nb.index(self.nb.select()) == 1:
                self.refresh_jobs()
                self.show_job()
        finally:
            self.after(3000, self._auto_refresh)

    # ================================================================== TAB 3: PENGATURAN
    def _build_settings(self):
        p = self.tab_settings
        frm = ttk.Frame(p, style="Panel.TFrame")
        frm.pack(fill="both", expand=True, padx=16, pady=12)
        ttk.Label(frm, text="Pengaturan server yang didaftarkan ke klien", style="H.TLabel").grid(
            row=0, column=0, columnspan=3, sticky="w", pady=(0, 8))
        self.ent = {}
        fields = [("server_name", "Nama server", None),
                  ("python_exe", "Python 3 (venv)", "file"),
                  ("server_script", "Skrip server", "file"),
                  ("ARCGIS_PYTHON27", "ArcGIS Python 2.7", "file"),
                  ("ARCMAP_EXE", "ArcMap.exe", "file")]
        for i, (k, label, kind) in enumerate(fields, start=1):
            ttk.Label(frm, text=label).grid(row=i, column=0, sticky="w", pady=4, padx=(0, 10))
            v = tk.StringVar(value=self.settings["env"].get(k, "") if k.isupper() else self.settings.get(k, ""))
            ttk.Entry(frm, textvariable=v).grid(row=i, column=1, sticky="ew", pady=4)
            if kind:
                ttk.Button(frm, text="…", width=3, command=lambda var=v: self._browse(var)).grid(
                    row=i, column=2, padx=(6, 0))
            self.ent[k] = v
        frm.columnconfigure(1, weight=1)

        r = len(fields) + 1
        ttk.Label(frm, text="Env tambahan").grid(row=r, column=0, sticky="nw", pady=4)
        ttk.Label(frm, style="Muted.TLabel",
                  text="Satu per baris: NAMA=nilai  (mis. ARCMAP_MCP_MAX_JOB_S=21600, "
                       "ARCMAP_MCP_WAIT_S=25)").grid(row=r, column=1, sticky="w")
        self.extra_env = tk.Text(frm, height=5, bg=CARD, fg=FG, insertbackground=FG, relief="flat",
                                 font=("Consolas", 9), padx=6, pady=4)
        self.extra_env.grid(row=r + 1, column=1, sticky="ew")
        extras = {k: v for k, v in self.settings["env"].items() if k not in ("ARCGIS_PYTHON27", "ARCMAP_EXE")}
        self.extra_env.insert("1.0", "\n".join("%s=%s" % kv for kv in extras.items()))

        r += 2
        ttk.Label(frm, text="Timeout Codex (dtk)").grid(row=r, column=0, sticky="w", pady=(10, 4))
        tf = ttk.Frame(frm, style="Panel.TFrame")
        tf.grid(row=r, column=1, sticky="w", pady=(10, 4))
        self.v_start = tk.StringVar(value=str(self.settings.get("codex_startup_timeout_sec", 40)))
        self.v_tool = tk.StringVar(value=str(self.settings.get("codex_tool_timeout_sec", 120)))
        ttk.Label(tf, text="startup").pack(side="left")
        ttk.Entry(tf, textvariable=self.v_start, width=6).pack(side="left", padx=(4, 14))
        ttk.Label(tf, text="tool").pack(side="left")
        ttk.Entry(tf, textvariable=self.v_tool, width=6).pack(side="left", padx=4)

        bar = ttk.Frame(frm, style="Panel.TFrame")
        bar.grid(row=r + 1, column=0, columnspan=3, sticky="w", pady=(16, 0))
        ttk.Button(bar, text="Simpan", style="Accent.TButton", command=self.save_settings).pack(side="left")
        ttk.Button(bar, text="Simpan + Sinkron semua", command=lambda: (self.save_settings(), self.nb.select(0),
                                                                     self.do_sync())).pack(side="left", padx=6)
        ttk.Button(bar, text="Buka folder arcmap-mcp", command=lambda: open_path(mc.BASE_DIR)).pack(side="left")
        ttk.Label(frm, style="Muted.TLabel", text="Disimpan di: " + mc.SETTINGS_PATH).grid(
            row=r + 2, column=0, columnspan=3, sticky="w", pady=(10, 0))

    def _browse(self, var):
        p = filedialog.askopenfilename(initialdir=os.path.dirname(var.get()) or mc.BASE_DIR)
        if p:
            var.set(os.path.normpath(p))

    def save_settings(self):
        s = dict(self.settings)
        s["server_name"] = self.ent["server_name"].get().strip() or "arcmap"
        s["python_exe"] = self.ent["python_exe"].get().strip()
        s["server_script"] = self.ent["server_script"].get().strip()
        env = {"ARCGIS_PYTHON27": self.ent["ARCGIS_PYTHON27"].get().strip(),
               "ARCMAP_EXE": self.ent["ARCMAP_EXE"].get().strip()}
        for ln in self.extra_env.get("1.0", "end").splitlines():
            if "=" in ln and ln.strip() and not ln.strip().startswith("#"):
                k, v = ln.split("=", 1)
                env[k.strip()] = v.strip()
        s["env"] = env
        try:
            s["codex_startup_timeout_sec"] = int(self.v_start.get())
            s["codex_tool_timeout_sec"] = int(self.v_tool.get())
        except ValueError:
            messagebox.showerror("Pengaturan", "Timeout harus angka.")
            return
        mc.save_settings(s)
        self.settings = s
        self.lbl_head.configure(text="server: %s  •  %s" % (s["server_name"], mc.BASE_DIR))
        self.refresh_sync()
        self.log_to(self.sync_log)("Pengaturan disimpan. Status di atas sekarang dibandingkan dengan pengaturan baru.")


def main():
    tab = "sync"
    if "--tab" in sys.argv:
        i = sys.argv.index("--tab")
        if i + 1 < len(sys.argv):
            tab = sys.argv[i + 1]
    if "--sync-all" in sys.argv:  # mode tanpa jendela (dipakai tombol cepat)
        print(json.dumps(mc.sync_all(), indent=2, ensure_ascii=False))
        return
    app = Studio(tab)
    if tab == "server":
        app.after(300, app.refresh_procs)
    app.mainloop()


if __name__ == "__main__":
    main()
