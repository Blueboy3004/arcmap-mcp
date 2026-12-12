# -*- coding: utf-8 -*-
"""
Bangun AI_Agent_MCP.esriaddin dari folder ini.

- Lokasi folder repo (tempat arcmap_mcp_server.py) otomatis ditanam ke add-in,
  jadi repo boleh di-clone di mana saja (tidak harus C:\\arcmap-mcp).
- Versi ArcGIS Desktop (10.x) dideteksi otomatis untuk <Target version>.

Pakai:  python addin\\makeaddin.py
"""
import glob
import io
import os
import re
import zipfile

HERE = os.path.dirname(os.path.abspath(__file__))
REPO = os.path.dirname(HERE)
OUT = os.path.join(HERE, "AI_Agent_MCP.esriaddin")


def detect_version(default="10.8"):
    hits = glob.glob(r"C:\Program Files (x86)\ArcGIS\Desktop10.*")
    vers = sorted((re.search(r"Desktop(10\.\d+)", h).group(1) for h in hits
                   if re.search(r"Desktop(10\.\d+)", h)), key=lambda v: int(v.split(".")[1]))
    return vers[-1] if vers else default


def main():
    version = detect_version()
    with io.open(os.path.join(HERE, "config.xml"), encoding="utf-8") as f:
        cfg = f.read()
    cfg = re.sub(r'<Target name="Desktop" version="[^"]*"', '<Target name="Desktop" version="%s"' % version, cfg)

    with io.open(os.path.join(HERE, "Install", "arcmap_mcp_addin.py"), encoding="utf-8") as f:
        src = f.read()
    src = re.sub(r'BASE_DIR = os\.environ\.get\("ARCMAP_MCP_DIR", r"[^"]*"\)',
                 lambda m: 'BASE_DIR = os.environ.get("ARCMAP_MCP_DIR", r"%s")' % REPO, src)

    with zipfile.ZipFile(OUT, "w", zipfile.ZIP_DEFLATED) as z:
        z.writestr("config.xml", cfg.encode("utf-8"))
        z.writestr("Install/arcmap_mcp_addin.py", src.encode("utf-8"))
        for p in sorted(glob.glob(os.path.join(HERE, "Images", "*.png"))):
            z.write(p, "Images/" + os.path.basename(p))
    print("Add-in dibuat : %s" % OUT)
    print("ArcGIS target : %s" % version)
    print("Folder server : %s" % REPO)


if __name__ == "__main__":
    main()
