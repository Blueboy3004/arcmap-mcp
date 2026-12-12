"""
mcp_jobs.py - Pengelola pekerjaan latar belakang untuk ArcMap MCP.

Masalah yang diselesaikan:
  Claude/Antigravity memutus panggilan tool yang terlalu lama ("Request timed out"),
  sementara ProjectRaster, proses turbo, dll. bisa berjalan bermenit-menit.

Cara kerja:
  - Setiap perintah dijalankan sebagai JOB (proses terpisah atau thread).
  - Tool menunggu maksimal WAIT_S detik (default 25). Kalau selesai, hasil langsung
    dikembalikan seperti biasa. Kalau belum, tool mengembalikan status "running" +
    job_id, dan proses TETAP JALAN di latar belakang (tidak dibunuh).
  - job_status(job_id) untuk memantau (progress %, log terakhir) & mengambil hasil.
  - cancel_job(job_id) untuk menghentikan.
"""
from __future__ import annotations

import json
import os
import re
import subprocess
import sys
import tempfile
import threading
import time
import traceback
import uuid
from typing import Any, Callable, Dict, List, Optional

WAIT_S = float(os.environ.get("ARCMAP_MCP_WAIT_S", "25"))
MAX_JOB_S = float(os.environ.get("ARCMAP_MCP_MAX_JOB_S", str(6 * 3600)))
JOBS_DIR = os.environ.get(
    "ARCMAP_MCP_JOBS_DIR", os.path.join(tempfile.gettempdir(), "arcmap_mcp_jobs")
)
RESULT_MARKER = "__ARCMAP_MCP_JSON__:"
_PROGRESS_RE = re.compile(r"PROGRESS\s+(\d+)\s*/\s*(\d+)")

_lock = threading.Lock()
_jobs: Dict[str, "Job"] = {}


def _now() -> float:
    return time.time()


class Job:
    def __init__(self, label: str, kind: str):
        self.id = time.strftime("%H%M%S") + "-" + uuid.uuid4().hex[:6]
        self.label = label
        self.kind = kind  # "proc" | "thread"
        self.dir = os.path.join(JOBS_DIR, self.id)
        os.makedirs(self.dir, exist_ok=True)
        self.out_path = os.path.join(self.dir, "stdout.txt")
        self.err_path = os.path.join(self.dir, "stderr.txt")
        self.started = _now()
        self.finished: Optional[float] = None
        self.status = "running"  # running | done | failed | cancelled
        self.result: Optional[Dict[str, Any]] = None
        self.proc: Optional[subprocess.Popen] = None
        self.done = threading.Event()
        self.cancel_requested = False

    # ---------------------------------------------------------------- view
    def elapsed(self) -> float:
        return round((self.finished or _now()) - self.started, 1)

    def _read(self, path: str, max_bytes: int = 200_000) -> str:
        try:
            with open(path, "rb") as f:
                f.seek(0, 2)
                size = f.tell()
                f.seek(max(0, size - max_bytes))
                return f.read().decode("utf-8", errors="replace")
        except OSError:
            return ""

    def progress(self) -> Optional[Dict[str, Any]]:
        txt = self._read(self.out_path, 20_000)
        m = None
        for m in _PROGRESS_RE.finditer(txt):
            pass
        if not m:
            return None
        i, n = int(m.group(1)), int(m.group(2))
        return {"done": i, "total": n, "percent": round(100.0 * i / max(1, n), 1)}

    def log_tail(self, n: int = 15) -> List[str]:
        lines = [
            l.rstrip()
            for l in self._read(self.out_path).splitlines()
            if l.strip() and not l.startswith(RESULT_MARKER) and not _PROGRESS_RE.match(l)
        ]
        err = [l.rstrip() for l in self._read(self.err_path, 4000).splitlines() if l.strip()]
        return lines[-n:] + (["[stderr] " + l for l in err[-5:]] if err and self.status != "done" else [])

    def view(self) -> Dict[str, Any]:
        base = {"job_id": self.id, "label": self.label, "status": self.status,
                "elapsed_s": self.elapsed()}
        if self.status == "running":
            base["ok"] = True
            p = self.progress()
            if p:
                base["progress"] = p
            base["log_tail"] = self.log_tail()
            base["message"] = (
                "Masih berjalan di latar belakang (TIDAK dihentikan). Panggil "
                "job_status(job_id='%s') untuk memantau / mengambil hasil." % self.id
            )
            return base
        res = dict(self.result or {"ok": self.status == "done"})
        res.setdefault("ok", self.status == "done")
        res["job_id"] = self.id
        res["status"] = self.status
        res["elapsed_s"] = self.elapsed()
        return res


def _register(job: Job) -> None:
    with _lock:
        _jobs[job.id] = job
        # simpan maksimal 200 job terakhir di memori
        if len(_jobs) > 200:
            for k in sorted(_jobs, key=lambda k: _jobs[k].started)[: len(_jobs) - 200]:
                if _jobs[k].status != "running":
                    _jobs.pop(k, None)


def _kill_tree(proc: subprocess.Popen) -> None:
    if proc.poll() is not None:
        return
    if os.name == "nt":
        subprocess.run(["taskkill", "/PID", str(proc.pid), "/T", "/F"],
                       stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                       creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
    else:
        proc.kill()


def start_process(
    label: str,
    cmd: List[str],
    parse: Callable[[Job, int], Dict[str, Any]],
    stdin_bytes: Optional[bytes] = None,
    env: Optional[Dict[str, str]] = None,
    cwd: Optional[str] = None,
    max_s: float = MAX_JOB_S,
    on_done: Optional[Callable[[Job, Dict[str, Any]], None]] = None,
    job: Optional[Job] = None,
) -> Job:
    """Jalankan proses sebagai job. parse(job, returncode) -> dict hasil."""
    job = job or Job(label, "proc")
    out = open(job.out_path, "wb")
    err = open(job.err_path, "wb")
    try:
        job.proc = subprocess.Popen(
            cmd, stdin=subprocess.PIPE if stdin_bytes is not None else subprocess.DEVNULL,
            stdout=out, stderr=err, env=env, cwd=cwd,
            creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
        )
    except Exception as exc:
        out.close()
        err.close()
        job.status = "failed"
        job.finished = _now()
        job.result = {"ok": False, "error": "Gagal menjalankan proses: %s" % exc}
        job.done.set()
        _register(job)
        return job
    if stdin_bytes is not None:
        try:
            job.proc.stdin.write(stdin_bytes)
            job.proc.stdin.close()
        except Exception:
            pass
    _register(job)

    def watch():
        timed_out = False
        try:
            job.proc.wait(timeout=max_s)
        except subprocess.TimeoutExpired:
            timed_out = True
            _kill_tree(job.proc)
            job.proc.wait()
        finally:
            out.close()
            err.close()
        try:
            if job.cancel_requested:
                res = {"ok": False, "error": "Dibatalkan oleh pengguna (cancel_job)."}
                status = "cancelled"
            elif timed_out:
                res = {"ok": False, "error": "Melebihi batas waktu maksimum %d detik." % max_s}
                status = "failed"
            else:
                res = parse(job, job.proc.returncode)
                status = "done" if res.get("ok") else "failed"
                if on_done and res.get("ok"):
                    try:
                        on_done(job, res)
                    except Exception as exc:  # hook gagal tidak menggagalkan job
                        res["post_step_error"] = str(exc)
        except Exception as exc:
            res = {"ok": False, "error": "Gagal membaca hasil: %s" % exc,
                   "traceback": traceback.format_exc()}
            status = "failed"
        if status == "failed" and "log_tail" not in res:
            res["log_tail"] = job.log_tail(25)
        job.result = res
        job.status = status
        job.finished = _now()
        try:
            with open(os.path.join(job.dir, "result.json"), "w", encoding="utf-8") as f:
                json.dump(res, f, ensure_ascii=False, default=str, indent=1)
        except Exception:
            pass
        job.done.set()

    threading.Thread(target=watch, name="job-" + job.id, daemon=True).start()
    return job


def start_thread(label: str, fn: Callable[[], Dict[str, Any]]) -> Job:
    """Jalankan fungsi Python (mis. tool turbo) sebagai job di thread."""
    job = Job(label, "thread")
    _register(job)

    def run():
        try:
            res = fn()
            if not isinstance(res, dict):
                res = {"ok": True, "data": res}
        except Exception as exc:
            res = {"ok": False, "error": str(exc), "traceback": traceback.format_exc()}
        job.result = res
        job.status = "done" if res.get("ok") else "failed"
        job.finished = _now()
        job.done.set()

    threading.Thread(target=run, name="job-" + job.id, daemon=True).start()
    return job


def wait(job: Job, wait_s: Optional[float] = None) -> Dict[str, Any]:
    job.done.wait(WAIT_S if wait_s is None else max(0.0, wait_s))
    return job.view()


def get(job_id: str) -> Optional[Job]:
    with _lock:
        return _jobs.get(job_id)


def status(job_id: str, wait_s: float = 20.0) -> Dict[str, Any]:
    job = get(job_id)
    if job is None:
        # mungkin server sudah di-restart: coba baca result.json di disk
        p = os.path.join(JOBS_DIR, job_id, "result.json")
        if os.path.exists(p):
            with open(p, encoding="utf-8") as f:
                res = json.load(f)
            res.update({"job_id": job_id, "status": "done" if res.get("ok") else "failed",
                        "note": "Dibaca dari disk (server sempat di-restart)."})
            return res
        return {"ok": False, "error": "job_id '%s' tidak dikenal." % job_id,
                "hint": "Panggil list_jobs() untuk melihat job yang ada."}
    return wait(job, min(max(wait_s, 0.0), WAIT_S))


def list_all() -> Dict[str, Any]:
    with _lock:
        jobs = sorted(_jobs.values(), key=lambda j: j.started, reverse=True)
    items = []
    for j in jobs[:50]:
        it = {"job_id": j.id, "label": j.label, "status": j.status, "elapsed_s": j.elapsed()}
        p = j.progress() if j.status == "running" else None
        if p:
            it["progress"] = p
        items.append(it)
    return {"ok": True, "running": sum(1 for j in jobs if j.status == "running"),
            "jobs": items, "jobs_dir": JOBS_DIR}


def cancel(job_id: str) -> Dict[str, Any]:
    job = get(job_id)
    if job is None:
        return {"ok": False, "error": "job_id '%s' tidak dikenal." % job_id}
    if job.status != "running":
        return {"ok": True, "message": "Job sudah selesai (status: %s)." % job.status}
    if job.kind != "proc" or job.proc is None:
        return {"ok": False, "error": "Job jenis thread (turbo) tidak bisa dibatalkan; "
                                      "tunggu sampai selesai."}
    job.cancel_requested = True
    _kill_tree(job.proc)
    job.done.wait(10)
    return {"ok": True, "message": "Job %s dihentikan." % job_id, "status": job.status}


# ------------------------------------------------------------ helper parse
def parse_marker(job: Job, rc: int) -> Dict[str, Any]:
    """Hasil worker ArcMap: baris terakhir berawalan RESULT_MARKER."""
    txt = job._read(job.out_path, 5_000_000)
    for line in reversed(txt.splitlines()):
        if line.startswith(RESULT_MARKER):
            try:
                return json.loads(line[len(RESULT_MARKER):])
            except json.JSONDecodeError as exc:
                return {"ok": False, "error": "JSON tidak valid dari worker: %s" % exc}
    return {
        "ok": False,
        "error": "Worker ArcMap berhenti tanpa hasil (returncode %s)." % rc,
        "stdout": txt[-1500:],
        "stderr": job._read(job.err_path, 3000)[-1500:],
    }
