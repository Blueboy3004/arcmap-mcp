# -*- coding: utf-8 -*-
"""
Inti "Sinkron Klien MCP" untuk ArcMap MCP Studio (Python 3).

Mendaftarkan / menghapus server MCP "arcmap" di file konfigurasi:
  - Claude Desktop  : %APPDATA%\\Claude\\claude_desktop_config.json   (JSON, mcpServers)
  - Claude Code     : ~\\.claude.json                                  (JSON, mcpServers)
  - Codex           : ~\\.codex\\config.toml                           (TOML, [mcp_servers.arcmap])
  - Antigravity     : ~\\.gemini\\config\\mcp_config.json               (JSON, mcpServers)
                      (+ ~\\.gemini\\antigravity\\mcp_config.json bila ada, Antigravity IDE lama)

Setiap kali menulis, file lama dicadangkan dulu ke <nama>.bak-YYYYMMDD-HHMMSS.
Isi lain di file config (server MCP lain, setelan lain) tidak diubah.
"""
from __future__ import annotations

import glob
import json
import os
import re
import shutil
import time
from typing import Any, Dict, List, Optional

STUDIO_DIR = os.path.dirname(os.path.abspath(__file__))
BASE_DIR = os.path.dirname(STUDIO_DIR)  # C:\arcmap-mcp
SETTINGS_PATH = os.path.join(STUDIO_DIR, "studio_settings.json")

def _detect(pattern: str, fallback: str) -> str:
    """Cari instalasi ArcGIS Desktop 10.x terbaru (10.8 > 10.7 > ...)."""
    hits = sorted(glob.glob(pattern), reverse=True)
    return hits[0] if hits else fallback


DEFAULT_SETTINGS: Dict[str, Any] = {
    "server_name": "arcmap",
    "python_exe": os.path.join(BASE_DIR, ".venv", "Scripts", "python.exe"),
    "server_script": os.path.join(BASE_DIR, "arcmap_mcp_server.py"),
    "env": {
        "ARCGIS_PYTHON27": _detect(r"C:\Python27\ArcGIS10.*\python.exe",
                                   r"C:\Python27\ArcGIS10.8\python.exe"),
        "ARCMAP_EXE": _detect(r"C:\Program Files (x86)\ArcGIS\Desktop10.*\bin\ArcMap.exe",
                              r"C:\Program Files (x86)\ArcGIS\Desktop10.8\bin\ArcMap.exe"),
    },
    "codex_startup_timeout_sec": 40,
    "codex_tool_timeout_sec": 120,
}


# --------------------------------------------------------------------------- settings
def load_settings() -> Dict[str, Any]:
    s = json.loads(json.dumps(DEFAULT_SETTINGS))
    try:
        with open(SETTINGS_PATH, "r", encoding="utf-8") as f:
            user = json.load(f)
        for k, v in user.items():
            if k == "env" and isinstance(v, dict):
                s["env"] = {str(a): str(b) for a, b in v.items()}
            else:
                s[k] = v
    except (OSError, ValueError):
        pass
    return s


def save_settings(s: Dict[str, Any]) -> None:
    _atomic_write(SETTINGS_PATH, json.dumps(s, indent=2, ensure_ascii=False))


def server_entry(s: Dict[str, Any]) -> Dict[str, Any]:
    """Entri standar mcpServers (dipakai Claude Desktop & Antigravity)."""
    return {
        "command": s["python_exe"],
        "args": [s["server_script"]],
        "env": dict(s.get("env") or {}),
    }


# --------------------------------------------------------------------------- utils
def home() -> str:
    return os.environ.get("ARCMAP_STUDIO_HOME") or os.path.expanduser("~")


def _timestamp() -> str:
    return time.strftime("%Y%m%d-%H%M%S")


def backup(path: str) -> Optional[str]:
    if not os.path.isfile(path):
        return None
    dst = "%s.bak-%s" % (path, _timestamp())
    shutil.copy2(path, dst)
    return dst


def _atomic_write(path: str, text: str) -> None:
    os.makedirs(os.path.dirname(path) or ".", exist_ok=True)
    tmp = path + ".tmp-studio"
    with open(tmp, "w", encoding="utf-8", newline="\n") as f:
        f.write(text)
    os.replace(tmp, path)


def _read_text(path: str) -> str:
    with open(path, "r", encoding="utf-8-sig") as f:
        return f.read()


def _read_json(path: str) -> Dict[str, Any]:
    if not os.path.isfile(path):
        return {}
    txt = _read_text(path).strip()
    if not txt:
        return {}
    data = json.loads(txt)
    if not isinstance(data, dict):
        raise ValueError("Isi %s bukan objek JSON." % path)
    return data


def _norm(entry: Optional[Dict[str, Any]]) -> Optional[Dict[str, Any]]:
    if not entry:
        return None
    return {
        "command": os.path.normcase(str(entry.get("command", ""))),
        "args": [os.path.normcase(str(a)) for a in entry.get("args", [])],
        "env": {str(k): os.path.normcase(str(v)) for k, v in (entry.get("env") or {}).items()},
    }


# --------------------------------------------------------------------------- klien JSON
class JsonClient:
    kind = "json"

    def __init__(self, key: str, label: str, path: str, note: str = "",
                 extra_fields: Optional[Dict[str, Any]] = None,
                 app_markers: Optional[List[str]] = None):
        self.key = key
        self.label = label
        self.path = path
        self.note = note
        self.extra_fields = extra_fields or {}
        self.app_markers = app_markers or []

    def app_installed(self) -> bool:
        if os.path.exists(self.path):
            return True
        return any(os.path.exists(m) for m in self.app_markers)

    def current(self, name: str) -> Optional[Dict[str, Any]]:
        data = _read_json(self.path)
        return (data.get("mcpServers") or {}).get(name)

    def status(self, s: Dict[str, Any]) -> Dict[str, Any]:
        info = {"key": self.key, "label": self.label, "path": self.path, "note": self.note}
        if not self.app_installed():
            info.update(state="missing", text="Aplikasi tidak ditemukan")
            return info
        try:
            cur = self.current(s["server_name"])
        except Exception as exc:  # JSON rusak
            info.update(state="error", text="Config tidak terbaca: %s" % exc)
            return info
        if cur is None:
            info.update(state="absent", text="Belum terdaftar")
        elif _norm(cur) == _norm(server_entry(s)):
            info.update(state="ok", text="Terdaftar (sesuai)")
        else:
            info.update(state="diff", text="Terdaftar, tapi beda pengaturan")
        return info

    def sync(self, s: Dict[str, Any]) -> Dict[str, Any]:
        data = _read_json(self.path)
        servers = data.get("mcpServers")
        if not isinstance(servers, dict):
            servers = {}
        entry = dict(self.extra_fields)
        entry.update(server_entry(s))
        servers[s["server_name"]] = entry
        data["mcpServers"] = servers
        bak = backup(self.path)
        _atomic_write(self.path, json.dumps(data, indent=2, ensure_ascii=False) + "\n")
        return {"ok": True, "path": self.path, "backup": bak}

    def remove(self, s: Dict[str, Any]) -> Dict[str, Any]:
        data = _read_json(self.path)
        servers = data.get("mcpServers") or {}
        if s["server_name"] not in servers:
            return {"ok": True, "path": self.path, "message": "Memang belum terdaftar."}
        servers.pop(s["server_name"])
        data["mcpServers"] = servers
        bak = backup(self.path)
        _atomic_write(self.path, json.dumps(data, indent=2, ensure_ascii=False) + "\n")
        return {"ok": True, "path": self.path, "backup": bak}


class MultiJsonClient(JsonClient):
    """Satu aplikasi dengan beberapa lokasi config (mis. Antigravity App/CLI vs IDE versi lama).
    File utama selalu ditulis; file tambahan ikut ditulis hanya bila sudah ada."""

    def __init__(self, key, label, path, extra_paths, **kw):
        super().__init__(key, label, path, **kw)
        self.extra_paths = list(extra_paths)

    def _targets(self):
        return [self.path] + [p for p in self.extra_paths if os.path.isfile(p)]

    def _one(self, path):
        c = JsonClient(self.key, self.label, path, extra_fields=self.extra_fields)
        return c

    def status(self, s):
        info = {"key": self.key, "label": self.label, "path": self.path, "note": self.note}
        if not self.app_installed():
            info.update(state="missing", text="Aplikasi tidak ditemukan")
            return info
        states = []
        for p in self._targets():
            if not os.path.isfile(p):
                states.append("absent")
                continue
            try:
                cur = self._one(p).current(s["server_name"])
            except Exception as exc:
                info.update(state="error", text="Config tidak terbaca: %s" % exc)
                return info
            states.append("absent" if cur is None else ("ok" if _norm(cur) == _norm(server_entry(s)) else "diff"))
        if all(x == "ok" for x in states):
            info.update(state="ok", text="Terdaftar (sesuai)")
        elif all(x == "absent" for x in states):
            info.update(state="absent", text="Belum terdaftar")
        else:
            info.update(state="diff", text="Terdaftar, tapi beda pengaturan")
        return info

    def sync(self, s):
        out = [self._one(p).sync(s) for p in self._targets()]
        return {"ok": True, "path": " + ".join(r["path"] for r in out),
                "backup": ", ".join(r["backup"] for r in out if r.get("backup")) or None}

    def remove(self, s):
        for p in self._targets():
            if os.path.isfile(p):
                self._one(p).remove(s)
        return {"ok": True, "path": self.path}


# --------------------------------------------------------------------------- klien Codex (TOML)
def _toml_str(v: str) -> str:
    v = str(v)
    if "'" not in v and "\n" not in v:
        return "'%s'" % v  # literal string: backslash Windows aman
    return json.dumps(v)  # basic string dengan escape


def _toml_key(k: str) -> str:
    return k if re.match(r"^[A-Za-z0-9_-]+$", k) else json.dumps(k)


class CodexClient:
    kind = "toml"

    def __init__(self, path: str):
        self.key = "codex"
        self.label = "Codex (CLI / IDE / App)"
        self.path = path
        self.note = "Mulai sesi Codex baru setelah sinkron."

    def app_installed(self) -> bool:
        return os.path.isdir(os.path.dirname(self.path))

    def _header_re(self, name: str):
        n = re.escape(name)
        return re.compile(r'^\s*\[\s*mcp_servers\s*\.\s*(?:%s|"%s"|\'%s\')\s*(?:\.[^\]]*)?\]\s*(?:#.*)?$'
                          % (n, n, n))

    def _split(self, text: str, name: str):
        """Pisahkan baris milik [mcp_servers.<name>] (+ sub-tabelnya) dari baris lain."""
        lines = text.splitlines()
        hdr = self._header_re(name)
        any_table = re.compile(r"^\s*\[")
        keep, block, inside = [], [], False
        for ln in lines:
            if any_table.match(ln):
                inside = bool(hdr.match(ln))
            (block if inside else keep).append(ln)
        return keep, block

    def current_block(self, name: str) -> str:
        if not os.path.isfile(self.path):
            return ""
        _, block = self._split(_read_text(self.path), name)
        return "\n".join(block)

    def render(self, s: Dict[str, Any]) -> str:
        name = _toml_key(s["server_name"])
        out = ["[mcp_servers.%s]" % name,
               "command = %s" % _toml_str(s["python_exe"]),
               "args = [%s]" % ", ".join(_toml_str(a) for a in [s["server_script"]]),
               "startup_timeout_sec = %d" % int(s.get("codex_startup_timeout_sec", 40)),
               "tool_timeout_sec = %d" % int(s.get("codex_tool_timeout_sec", 120))]
        env = s.get("env") or {}
        if env:
            out += ["", "[mcp_servers.%s.env]" % name]
            out += ["%s = %s" % (_toml_key(k), _toml_str(v)) for k, v in env.items()]
        return "\n".join(out)

    def status(self, s: Dict[str, Any]) -> Dict[str, Any]:
        info = {"key": self.key, "label": self.label, "path": self.path, "note": self.note}
        if not self.app_installed():
            info.update(state="missing", text="Codex tidak ditemukan (~\\.codex)")
            return info
        try:
            blk = self.current_block(s["server_name"])
        except Exception as exc:
            info.update(state="error", text="Config tidak terbaca: %s" % exc)
            return info
        if not blk.strip():
            info.update(state="absent", text="Belum terdaftar")
        elif _squash(blk) == _squash(self.render(s)):
            info.update(state="ok", text="Terdaftar (sesuai)")
        else:
            info.update(state="diff", text="Terdaftar, tapi beda pengaturan")
        return info

    def _write(self, keep: List[str], block: str) -> Optional[str]:
        while keep and not keep[-1].strip():
            keep.pop()
        text = "\n".join(keep)
        if block:
            text = (text + "\n\n" if text else "") + block
        bak = backup(self.path)
        _atomic_write(self.path, text + "\n")
        return bak

    def sync(self, s: Dict[str, Any]) -> Dict[str, Any]:
        text = _read_text(self.path) if os.path.isfile(self.path) else ""
        keep, _ = self._split(text, s["server_name"])
        bak = self._write(keep, self.render(s))
        return {"ok": True, "path": self.path, "backup": bak}

    def remove(self, s: Dict[str, Any]) -> Dict[str, Any]:
        if not os.path.isfile(self.path):
            return {"ok": True, "path": self.path, "message": "Memang belum terdaftar."}
        keep, block = self._split(_read_text(self.path), s["server_name"])
        if not block:
            return {"ok": True, "path": self.path, "message": "Memang belum terdaftar."}
        bak = self._write(keep, "")
        return {"ok": True, "path": self.path, "backup": bak}


def _squash(t: str) -> str:
    return "\n".join(l.strip().lower() for l in t.splitlines() if l.strip() and not l.strip().startswith("#"))


# --------------------------------------------------------------------------- daftar klien
def _claude_desktop_path() -> str:
    appdata = os.environ.get("APPDATA") or os.path.join(home(), "AppData", "Roaming")
    std = os.path.join(appdata, "Claude", "claude_desktop_config.json")
    if os.path.isfile(std):
        return std
    # Instalasi dari Microsoft Store (MSIX) memakai folder virtual
    local = os.environ.get("LOCALAPPDATA") or os.path.join(home(), "AppData", "Local")
    for p in glob.glob(os.path.join(local, "Packages", "Claude_*", "LocalCache", "Roaming",
                                    "Claude", "claude_desktop_config.json")):
        return p
    return std


def get_clients() -> List[Any]:
    h = home()
    appdata = os.environ.get("APPDATA") or os.path.join(h, "AppData", "Roaming")
    local = os.environ.get("LOCALAPPDATA") or os.path.join(h, "AppData", "Local")
    cd = _claude_desktop_path()
    clients: List[Any] = [
        JsonClient("claude_desktop", "Claude Desktop", cd,
                   note="Tutup lalu buka lagi Claude Desktop setelah sinkron.",
                   app_markers=[os.path.dirname(cd),
                                os.path.join(local, "AnthropicClaude"),
                                os.path.join(local, "Programs", "Claude")]),
        JsonClient("claude_code", "Claude Code", os.path.join(h, ".claude.json"),
                   note="Berlaku untuk semua proyek (user scope). Jalankan /mcp untuk cek.",
                   extra_fields={"type": "stdio"},
                   app_markers=[os.path.join(h, ".claude")]),
        CodexClient(os.path.join(h, ".codex", "config.toml")),
        MultiJsonClient("antigravity", "Antigravity",
                        os.path.join(h, ".gemini", "config", "mcp_config.json"),
                        [os.path.join(h, ".gemini", "antigravity", "mcp_config.json")],
                        note="Di Antigravity: Settings > Customizations > MCP Servers > Refresh.",
                        app_markers=[os.path.join(h, ".gemini", "config"),
                                     os.path.join(h, ".gemini", "antigravity"),
                                     os.path.join(appdata, "Antigravity")]),
    ]
    return clients


def status_all(s: Optional[Dict[str, Any]] = None) -> List[Dict[str, Any]]:
    s = s or load_settings()
    return [c.status(s) for c in get_clients()]


def sync_all(s: Optional[Dict[str, Any]] = None, keys: Optional[List[str]] = None) -> List[Dict[str, Any]]:
    s = s or load_settings()
    out = []
    for c in get_clients():
        if keys is not None and c.key not in keys:
            continue
        if not c.app_installed():
            out.append({"key": c.key, "label": c.label, "ok": False, "skipped": True,
                        "message": "Dilewati: aplikasi tidak ditemukan."})
            continue
        try:
            r = c.sync(s)
        except Exception as exc:
            r = {"ok": False, "error": str(exc)}
        r.update(key=c.key, label=c.label)
        out.append(r)
    return out


def remove_all(s: Optional[Dict[str, Any]] = None, keys: Optional[List[str]] = None) -> List[Dict[str, Any]]:
    s = s or load_settings()
    out = []
    for c in get_clients():
        if keys is not None and c.key not in keys:
            continue
        try:
            r = c.remove(s) if os.path.exists(c.path) else {"ok": True, "message": "Tidak ada config."}
        except Exception as exc:
            r = {"ok": False, "error": str(exc)}
        r.update(key=c.key, label=c.label)
        out.append(r)
    return out


if __name__ == "__main__":
    import sys
    if "--sync" in sys.argv:
        print(json.dumps(sync_all(), indent=2, ensure_ascii=False))
    else:
        print(json.dumps(status_all(), indent=2, ensure_ascii=False))
