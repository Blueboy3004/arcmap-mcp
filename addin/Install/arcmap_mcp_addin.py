# -*- coding: utf-8 -*-
"""
Toolbar "AI AGENT (MCP)" untuk ArcMap 10.x (Python Add-in, Python 2.7).

Tombol membuka ArcMap MCP Studio (Python 3 di C:\\arcmap-mcp\\.venv) di proses terpisah,
sehingga ArcMap tidak ikut berat/hang.
Lokasi folder bisa diubah dengan variabel lingkungan ARCMAP_MCP_DIR.
"""
import json
import os
import subprocess

import pythonaddins

BASE_DIR = os.environ.get("ARCMAP_MCP_DIR", r"C:\arcmap-mcp")
STUDIO = os.path.join(BASE_DIR, "studio", "mcp_studio.py")
CREATE_NO_WINDOW = 0x08000000
TITLE = "AI Agent (MCP)"


def _python(windowed=True):
    venv = os.path.join(BASE_DIR, ".venv", "Scripts")
    for name in (("pythonw.exe", "python.exe") if windowed else ("python.exe",)):
        p = os.path.join(venv, name)
        if os.path.isfile(p):
            return p
    return None


def _clean_env():
    env = dict(os.environ)
    # ArcMap menyetel variabel Python 2.7 yang mengganggu Python 3
    for k in ("PYTHONHOME", "PYTHONPATH", "PYTHONSTARTUP", "VIRTUAL_ENV", "GDAL_DATA",
              "PROJ_LIB", "PROJ_DATA"):
        env.pop(k, None)
    env["PYTHONIOENCODING"] = "utf-8"
    return env


def _check():
    if not os.path.isfile(STUDIO):
        pythonaddins.MessageBox(u"MCP Studio tidak ditemukan:\n%s\n\nPastikan folder studio ada di %s "
                                u"(atau set variabel ARCMAP_MCP_DIR)." % (STUDIO, BASE_DIR), TITLE, 0)
        return None
    py = _python()
    if not py:
        pythonaddins.MessageBox(u"Python 3 (venv) tidak ditemukan di:\n%s\\.venv\\Scripts" % BASE_DIR, TITLE, 0)
        return None
    return py


def open_studio(tab):
    py = _check()
    if not py:
        return
    try:
        subprocess.Popen([py, STUDIO, "--tab", tab], cwd=BASE_DIR, env=_clean_env(),
                         close_fds=True)
    except Exception as exc:
        pythonaddins.MessageBox(u"Gagal membuka MCP Studio:\n%s" % exc, TITLE, 0)


class BtnSync(object):
    """arcmap_mcp_addin.btn_sync"""
    def __init__(self):
        self.enabled = True
        self.checked = False

    def onClick(self):
        open_studio("sync")


class BtnQuickSync(object):
    """arcmap_mcp_addin.btn_quick (sinkron semua tanpa membuka jendela)"""
    def __init__(self):
        self.enabled = True
        self.checked = False

    def onClick(self):
        if not _check():
            return
        py = _python(windowed=False)
        try:
            p = subprocess.Popen([py, STUDIO, "--sync-all"], cwd=BASE_DIR, env=_clean_env(),
                                 stdout=subprocess.PIPE, stderr=subprocess.PIPE,
                                 creationflags=CREATE_NO_WINDOW)
            out, err = p.communicate()
            res = json.loads(out.decode("utf-8"))
            lines = []
            for r in res:
                if r.get("ok"):
                    lines.append(u"\u2713 " + r.get("label", ""))
                elif r.get("skipped"):
                    lines.append(u"\u2013 %s (tidak terpasang)" % r.get("label", ""))
                else:
                    lines.append(u"\u2717 %s: %s" % (r.get("label", ""), r.get("error", "")))
            msg = u"Server MCP 'arcmap' disinkronkan ke:\n\n" + u"\n".join(lines)
            msg += u"\n\nRestart / refresh Claude, Codex, dan Antigravity agar terbaca."
            pythonaddins.MessageBox(msg, TITLE, 0)
        except Exception as exc:
            pythonaddins.MessageBox(u"Sinkron gagal:\n%s" % exc, TITLE, 0)


class BtnServer(object):
    """arcmap_mcp_addin.btn_server"""
    def __init__(self):
        self.enabled = True
        self.checked = False

    def onClick(self):
        open_studio("server")


class BtnSettings(object):
    """arcmap_mcp_addin.btn_settings"""
    def __init__(self):
        self.enabled = True
        self.checked = False

    def onClick(self):
        open_studio("settings")


class BtnFolder(object):
    """arcmap_mcp_addin.btn_folder"""
    def __init__(self):
        self.enabled = True
        self.checked = False

    def onClick(self):
        try:
            os.startfile(BASE_DIR)
        except Exception as exc:
            pythonaddins.MessageBox(u"Gagal membuka folder:\n%s" % exc, TITLE, 0)
