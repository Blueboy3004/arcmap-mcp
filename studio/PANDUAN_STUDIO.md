# AI AGENT (MCP) untuk ArcMap: panduan singkat

## Pasang toolbar (sekali saja)
1. Tutup ArcMap.
2. Dobel klik `addin\AI_Agent_MCP.esriaddin` (di folder repo), lalu klik **Install Add-In**.
3. Buka ArcMap. Jika toolbar belum muncul: **Customize > Toolbars > AI AGENT (MCP)**.
   Jika add-in diblokir: **Customize > Add-In Manager > Options > Load all Add-Ins without restrictions**.

## Tombol toolbar
| Tombol | Fungsi |
|---|---|
| Pengaturan | Jalur Python venv, skrip server, ArcGIS Python 2.7, ArcMap.exe, env tambahan, timeout Codex |
| Sinkron Klien MCP | Status & sinkron ke Claude Desktop, Claude Code, Codex, Antigravity |
| Sinkron Cepat | Langsung sinkron ke semua klien yang terpasang, tanpa membuka jendela |
| Server & Log | Tes server MCP + ping ArcMap, cek dependensi, proses server aktif, log job |
| Folder Config | Buka `C:\arcmap-mcp` |

## File config yang ditulis
- Claude Desktop: `%APPDATA%\Claude\claude_desktop_config.json`
- Claude Code: `%USERPROFILE%\.claude.json` (user scope)
- Codex: `%USERPROFILE%\.codex\config.toml` (`[mcp_servers.arcmap]`)
- Antigravity: `%USERPROFILE%\.gemini\antigravity\mcp_config.json` (+ `.gemini\config\mcp_config.json` bila ada)

Sebelum ditulis, setiap file dicadangkan ke `<nama>.bak-YYYYMMDD-HHMMSS`. Server MCP lain di dalamnya tidak diubah.

Tanpa ArcMap: `C:\arcmap-mcp\.venv\Scripts\pythonw.exe C:\arcmap-mcp\studio\mcp_studio.py`
