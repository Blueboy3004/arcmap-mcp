# ArcMap MCP Server (`arcmap-mcp`)

**ArcMap 10.8 MCP server with turbo GIS engines** — GeoPandas, Rasterio/GDAL, WhiteboxTools, and DuckDB Spatial for fast 64-bit geoprocessing, plus one-click MCP Studio setup. Server MCP ArcMap dengan engine GIS turbo dan antarmuka Bahasa Indonesia.

Dibuat oleh **Muhammad Iqbal Maulana**. Kalau tool ini bermanfaat, dukung dengan follow LinkedIn saya:

[![LinkedIn](https://img.shields.io/badge/Follow-Muhammad%20Iqbal%20Maulana-0A66C2?logo=linkedin&logoColor=white)](https://www.linkedin.com/in/muhammad-iqbal-maulana-80939234a/)

[![M8ven Score](https://m8ven.ai/badge/mcp/blueboy3004-arcmap-mcp-hdn6pc?v=218f7364d9a5f4d188b17566f9d4924f)](https://m8ven.ai/mcp/blueboy3004-arcmap-mcp-hdn6pc?s=readme)

[![MCP Toplist](https://mcptoplist.com/badge/glama%2FBlueboy3004%2Farcmap-mcp.svg)](https://mcptoplist.com/server/glama%2FBlueboy3004%2Farcmap-mcp)

Terdaftar juga di katalog [BestMCP](https://bestmcp.it/location-services/arcmap-mcp-blueboy3004/).

Hubungkan **ArcGIS Desktop / ArcMap 10.x** ke asisten AI seperti **Claude (Desktop & Code)**, **Codex**, **Antigravity**, Cursor, dan klien lain yang mendukung **Model Context Protocol (MCP)**. Setelah terhubung, AI bisa mengendalikan ArcMap yang sedang terbuka: menambah layer, zoom, membaca tabel atribut, menjalankan geoprocessing `arcpy`, sampai memproses data besar dengan engine 64-bit.

Gratis, open-source, dan sepenuhnya lokal. Tidak ada data yang dikirim ke server luar oleh tool ini.

Repo ini juga menyertakan toolbar ArcMap **AI AGENT (MCP)** dan jendela **MCP Studio**. Dengan keduanya, server bisa didaftarkan ke semua aplikasi AI dengan satu klik, tanpa mengedit file config secara manual.

> **English summary:** a local MCP server that lets AI assistants (Claude, Codex, Antigravity, Cursor, …) drive a live ArcMap 10.x session via ArcObjects COM and run `arcpy` / 64-bit GIS engines. Includes an ArcMap toolbar and a "MCP Studio" window that registers the server with every client in one click. Windows only. Run `install.bat`, then click **Sync**.

---

## Daftar isi
- [Arsitektur](#arsitektur)
- [Persyaratan](#persyaratan)
- [Instalasi cepat](#instalasi-cepat)
- [Toolbar ArcMap & MCP Studio](#toolbar-arcmap--mcp-studio)
- [Cara menghubungkan ke tiap aplikasi AI](#cara-menghubungkan-ke-tiap-aplikasi-ai)
- [Daftar tool](#daftar-tool)
- [Job latar belakang (anti timeout)](#job-latar-belakang-anti-timeout)
- [Variabel lingkungan](#variabel-lingkungan)
- [Pemecahan masalah](#pemecahan-masalah)
- [Struktur folder](#struktur-folder)
- [Lisensi](#lisensi)

---

## Arsitektur

```
 Claude / Codex / Antigravity / Cursor
              │  MCP (stdio)
              ▼
 arcmap_mcp_server.py   ← Python 3.10+ (64-bit, .venv)
   ├─ arcmap_worker.py  ← Python 2.7 bawaan ArcGIS (32-bit)
   │    ├─ Live COM (ArcObjects AppROT): kendalikan ArcMap yang terbuka (< 0,5 dtk)
   │    └─ arcpy: geoprocessing, inspeksi data, ekspor MXD
   ├─ turbo_gis.py      ← geopandas, rasterio/GDAL, WhiteboxTools, DuckDB Spatial
   └─ mcp_jobs.py       ← job latar belakang + log (anti "Request timed out")
```

ArcMap memakai Python 2.7 32-bit, sedangkan library MCP butuh Python 3. Karena itu server berjalan di Python 3, lalu memanggil Python 2.7 milik ArcGIS hanya saat dibutuhkan.

---

## Persyaratan

| Komponen | Keterangan |
|---|---|
| Windows 10/11 | 64-bit |
| ArcGIS Desktop (ArcMap) | 10.x, teruji di **10.8** (`C:\Python27\ArcGIS10.8\python.exe`) |
| Python 3.10+ 64-bit | dari [python.org](https://www.python.org/downloads/windows/). Saat instalasi centang **Add python.exe to PATH**. Paket bawaan *tcl/tk* dibutuhkan MCP Studio |
| Aplikasi AI (salah satu) | Claude Desktop, Claude Code, Codex, Antigravity, Cursor, dll. |

---

## Instalasi cepat

1. **Unduh repo**: `git clone https://github.com/Blueboy3004/arcmap-mcp.git`, atau *Code > Download ZIP* lalu ekstrak. Contoh lokasi: `C:\arcmap-mcp`.
2. **Dobel klik `install.bat`.** Skrip ini akan:
   - membuat virtual env `.venv` dan memasang paket dari `requirements.txt`,
   - membangun add-in `addin\AI_Agent_MCP.esriaddin` (lokasi folder & versi ArcGIS terdeteksi otomatis),
   - membuka **MCP Studio**.
3. Di MCP Studio, buka tab **Sinkron Klien** dan klik **Sinkronkan yang dicentang**.
4. **Pasang toolbar ArcMap**: tutup ArcMap, dobel klik `addin\AI_Agent_MCP.esriaddin`, pilih **Install Add-In**, lalu buka ArcMap lagi.
5. **Muat ulang aplikasi AI** (lihat tabel di bawah; panduan lengkap per aplikasi ada di [Cara menghubungkan](#cara-menghubungkan-ke-tiap-aplikasi-ai)), lalu minta AI: *"jalankan ping ke ArcMap"*.

| Aplikasi | Cara memuat ulang |
|---|---|
| Claude Desktop | Tutup penuh (juga dari system tray), lalu buka lagi |
| Claude Code | Mulai sesi baru, ketik `/mcp` dan pastikan `arcmap` tampil |
| Codex | Mulai sesi baru (`codex`), ketik `/mcp` |
| Antigravity | Daftar **MCP Servers** › **Refresh** |

---

## Toolbar ArcMap & MCP Studio

Setelah add-in terpasang, toolbar **AI AGENT (MCP)** muncul di ArcMap. Kalau belum terlihat, aktifkan lewat *Customize › Toolbars*.

| Tombol | Fungsi |
|---|---|
| ⚙ **Pengaturan** | Jalur Python venv, skrip server, ArcGIS Python 2.7, ArcMap.exe, env tambahan, timeout Codex |
| ⇄ **Sinkron Klien MCP** | Status pendaftaran server di tiap aplikasi + sinkron/hapus |
| ⚡ **Sinkron Cepat** | Daftarkan ke semua aplikasi yang terpasang tanpa membuka jendela |
| ▤ **Server & Log** | Tes server (handshake MCP + ping ArcMap), cek dependensi, proses server aktif, log job |
| 📁 **Folder Config** | Buka folder repo |

MCP Studio juga bisa dibuka tanpa ArcMap:

```bat
.venv\Scripts\pythonw.exe studio\mcp_studio.py
```

**File yang ditulis saat sinkron.** Sebelum ditulis, setiap file dicadangkan ke `<nama>.bak-YYYYMMDD-HHMMSS`. Entri server MCP lain di dalamnya tidak diubah.

| Aplikasi | File |
|---|---|
| Claude Desktop | `%APPDATA%\Claude\claude_desktop_config.json` |
| Claude Code | `%USERPROFILE%\.claude.json` (scope user, berlaku di semua proyek) |
| Codex | `%USERPROFILE%\.codex\config.toml` |
| Antigravity | `%USERPROFILE%\.gemini\config\mcp_config.json` (+ `.gemini\antigravity\mcp_config.json` bila ada) |

> Toolbar memakai **Python Add-in** ArcMap, jadi tidak perlu Visual Studio atau ArcObjects SDK. Akibatnya, Studio tampil sebagai jendela terpisah, bukan panel yang menempel (*dockable window*) di ArcMap.

---

## Cara menghubungkan ke tiap aplikasi AI

Setiap aplikasi AI menyimpan daftar server MCP di tempat dan format yang berbeda. Ada dua cara:

- **Cara otomatis (disarankan)**: buka MCP Studio › **Sinkron Klien** › **Sinkronkan yang dicentang**. Ini berlaku untuk **Claude Desktop, Claude Code, Codex, dan Antigravity**.
- **Cara manual**: ikuti panduan per aplikasi di bawah. Untuk Cursor, VS Code, Windsurf, Gemini CLI, dan aplikasi lain, pakai tombol **Salin JSON config** di MCP Studio lalu tempel ke file config aplikasinya.

Di semua contoh, ganti `C:\arcmap-mcp` dengan lokasi repo Anda dan `10.8` dengan versi ArcGIS Anda. Di file JSON, setiap `\` ditulis dobel (`\\`).

<details>
<summary><b>Blok config standar (format <code>mcpServers</code>)</b>: dipakai Claude Desktop, Antigravity, Cursor, Windsurf, Gemini CLI</summary>

```json
{
  "mcpServers": {
    "arcmap": {
      "command": "C:\\arcmap-mcp\\.venv\\Scripts\\python.exe",
      "args": ["C:\\arcmap-mcp\\arcmap_mcp_server.py"],
      "env": {
        "ARCGIS_PYTHON27": "C:\\Python27\\ArcGIS10.8\\python.exe",
        "ARCMAP_EXE": "C:\\Program Files (x86)\\ArcGIS\\Desktop10.8\\bin\\ArcMap.exe"
      }
    }
  }
}
```
Kalau file config sudah berisi server lain, cukup tambahkan blok `"arcmap": { ... }` ke dalam `"mcpServers"` yang sudah ada. Jangan membuat `"mcpServers"` kedua.
</details>

### 1. Claude Desktop
| | |
|---|---|
| **Otomatis** | MCP Studio › Sinkron Klien › centang *Claude Desktop* › Sinkronkan |
| **Manual** | Claude Desktop › **Settings › Developer › Edit Config**. File `claude_desktop_config.json` akan terbuka (`%APPDATA%\Claude\`). Tempel *blok config standar*, lalu simpan |
| **Aktifkan** | Tutup Claude Desktop **sepenuhnya** (klik kanan ikon di system tray › Quit), lalu buka lagi |
| **Cek** | Buka menu tool / *Connectors* di kotak chat, lalu pastikan `arcmap` tampil dan aktif. Setelah itu minta: *"ping ArcMap"* |

### 2. Claude Code (CLI & ekstensi VS Code)
| | |
|---|---|
| **Otomatis** | MCP Studio › centang *Claude Code* › Sinkronkan (ditulis ke `%USERPROFILE%\.claude.json`, scope user, berlaku di semua proyek) |
| **Manual** | Jalankan sekali di CMD (atau pakai `examples\claude_code_add.bat`): |

```bat
claude mcp add arcmap --scope user ^
  -e ARCGIS_PYTHON27=C:\Python27\ArcGIS10.8\python.exe ^
  -e "ARCMAP_EXE=C:\Program Files (x86)\ArcGIS\Desktop10.8\bin\ArcMap.exe" ^
  -- C:\arcmap-mcp\.venv\Scripts\python.exe C:\arcmap-mcp\arcmap_mcp_server.py
```
| | |
|---|---|
| **Aktifkan** | Mulai sesi baru (`claude`) |
| **Cek** | `claude mcp list` di CMD, atau ketik `/mcp` di dalam sesi. Status `arcmap` harus *connected* |

### 3. Codex (CLI, ekstensi IDE, dan aplikasi ChatGPT/Codex desktop)
Ketiganya membaca file yang sama, yaitu `%USERPROFILE%\.codex\config.toml`. Jadi cukup didaftarkan sekali.

| | |
|---|---|
| **Otomatis** | MCP Studio › centang *Codex* › Sinkronkan |
| **Manual (CLI)** | `codex mcp add arcmap --env ARCGIS_PYTHON27=C:\Python27\ArcGIS10.8\python.exe -- C:\arcmap-mcp\.venv\Scripts\python.exe C:\arcmap-mcp\arcmap_mcp_server.py` |
| **Manual (file)** | Di ekstensi IDE: ikon gerigi › **MCP settings › Open config.toml**. Atau buka langsung `%USERPROFILE%\.codex\config.toml`, lalu tambahkan: |

```toml
[mcp_servers.arcmap]
command = 'C:\arcmap-mcp\.venv\Scripts\python.exe'
args = ['C:\arcmap-mcp\arcmap_mcp_server.py']
startup_timeout_sec = 40
tool_timeout_sec = 120

[mcp_servers.arcmap.env]
ARCGIS_PYTHON27 = 'C:\Python27\ArcGIS10.8\python.exe'
ARCMAP_EXE = 'C:\Program Files (x86)\ArcGIS\Desktop10.8\bin\ArcMap.exe'
```
| | |
|---|---|
| **Aktifkan** | Mulai sesi Codex baru. Di aplikasi desktop atau ekstensi, pilih *Restart* |
| **Cek** | `codex mcp list`, atau ketik `/mcp` di dalam sesi |
| **Catatan** | Di TOML, jalur Windows ditulis dengan **tanda kutip tunggal** `'...'` supaya `\` tidak perlu didobelkan. `tool_timeout_sec = 120` mencegah timeout pada proses arcpy yang lama |

### 4. Antigravity (App, IDE, dan CLI)
| | |
|---|---|
| **Otomatis** | MCP Studio › centang *Antigravity* › Sinkronkan. Ditulis ke `%USERPROFILE%\.gemini\config\mcp_config.json`, dan juga ke `.gemini\antigravity\mcp_config.json` bila file itu ada (Antigravity IDE versi lama) |
| **Manual (App)** | **Settings › Customizations › Installed MCP Servers**, lalu salin jalur file config yang ditampilkan. Buka file itu dan tempel *blok config standar* |
| **Manual (IDE)** | Panel Agent › menu **…** › **MCP Servers › Manage MCP Servers › View raw config**. Tempel *blok config standar* |
| **Manual (CLI)** | Edit `%USERPROFILE%\.gemini\config\mcp_config.json`, lalu ketik `/mcp` di CLI untuk membuka MCP Manager |
| **Aktifkan** | Klik tombol **Refresh** di daftar MCP Servers (atau *Restart* pada server `arcmap`) |
| **Cek** | `arcmap` tampil dengan status aktif dan berisi 31 tool |

### 5. Cursor
| | |
|---|---|
| **Manual** | **Cursor Settings › MCP › Add new global MCP server**. File `%USERPROFILE%\.cursor\mcp.json` akan terbuka. Tempel *blok config standar* |
| **Aktifkan & cek** | Server `arcmap` muncul di daftar MCP dengan titik hijau. Kalau belum, klik tombol refresh |

### 6. VS Code (GitHub Copilot Chat, mode Agent)
VS Code memakai format sendiri: kunci utamanya **`servers`** (bukan `mcpServers`), dan **`"type": "stdio"`** wajib diisi.

| | |
|---|---|
| **Manual** | `Ctrl+Shift+P` › **MCP: Open User Configuration**, lalu tempel: |

```json
{
  "servers": {
    "arcmap": {
      "type": "stdio",
      "command": "C:\\arcmap-mcp\\.venv\\Scripts\\python.exe",
      "args": ["C:\\arcmap-mcp\\arcmap_mcp_server.py"],
      "env": {
        "ARCGIS_PYTHON27": "C:\\Python27\\ArcGIS10.8\\python.exe",
        "ARCMAP_EXE": "C:\\Program Files (x86)\\ArcGIS\\Desktop10.8\\bin\\ArcMap.exe"
      }
    }
  }
}
```
| | |
|---|---|
| **Aktifkan & cek** | Klik **Start** di atas entri `arcmap` (code lens). Di Copilot Chat pilih mode **Agent**, lalu buka ikon 🔧 *Tools* dan pastikan tool arcmap tercentang |

### 7. Windsurf
| | |
|---|---|
| **Manual** | **Windsurf Settings › Cascade › MCP Servers › View raw config**. File `%USERPROFILE%\.codeium\windsurf\mcp_config.json` akan terbuka. Tempel *blok config standar* |
| **Aktifkan** | Klik tombol **Refresh** di panel MCP Cascade |

### 8. Gemini CLI
| | |
|---|---|
| **Manual** | Tambahkan *blok config standar* ke `%USERPROFILE%\.gemini\settings.json` (gabungkan dengan isi yang sudah ada) |
| **Cek** | Jalankan `gemini`, lalu ketik `/mcp` |

### Klien MCP lain
Semua klien yang mendukung MCP **stdio** bisa dipakai. Intinya hanya tiga hal:

| Isian | Nilai |
|---|---|
| command | `C:\arcmap-mcp\.venv\Scripts\python.exe` |
| args | `C:\arcmap-mcp\arcmap_mcp_server.py` |
| env | `ARCGIS_PYTHON27`, `ARCMAP_EXE` (lihat [Variabel lingkungan](#variabel-lingkungan)) |

> **Uji koneksi di aplikasi mana pun:** buka ArcMap, lalu ketik ke AI: *"Cek koneksi ke ArcMap pakai tool ping, lalu tampilkan daftar layer."* Kalau AI menjawab "tool tidak ditemukan", aplikasinya belum dimuat ulang. Kalau AI menjawab `connected: false`, berarti ArcMap belum terbuka.

---

## Daftar tool

### 1. Kontrol *live* ArcMap (ArcObjects COM)
| Tool | Fungsi |
| :--- | :--- |
| `ping` | Cek apakah ArcMap terbuka, baca dokumen & Data Frame aktif |
| `launch_arcmap` | Buka ArcMap (opsional langsung membuka `.mxd`) |
| `list_layers` | Daftar layer (indeks, nama, visibilitas) di Data Frame aktif |
| `add_raster_layer` | Tambah raster (`.tif`, `.img`, dll.) ke ArcMap |
| `add_vector_layer` | Tambah Shapefile atau Feature Class FileGDB ke ArcMap |
| `remove_layer` | Hapus layer dari Table of Contents |
| `set_layer_visibility` | Nyalakan / matikan layer |
| `zoom_to_layer` | *Zoom to Layer* |
| `set_spatial_reference` | Atur sistem koordinat Data Frame dari kode EPSG |
| `refresh_map` | Segarkan TOC dan tampilan peta |

### 2. Analisis data & geoprocessing (`arcpy`)
| Tool | Fungsi |
| :--- | :--- |
| `describe_dataset` | Tipe data, geometri, CRS/EPSG, extent, jumlah fitur, field |
| `get_attribute_table` | Isi tabel atribut (mendukung `where_clause` & batas baris) |
| `inspect_mxd` | Struktur `.mxd` (Data Frame, layer, sumber data, broken link) |
| `export_mxd` | Ekspor `.mxd` ke PNG / JPEG / PDF dengan DPI kustom |
| `run_geoprocessing` | Jalankan tool `arcpy` apa pun (`Buffer_analysis`, `Clip_analysis`, …) |
| `execute_arcpy` | Jalankan skrip Python 2.7 `arcpy` kustom |

### 3. Turbo 64-bit (10–30× lebih cepat, hasil otomatis masuk ArcMap)
| Engine | Tool | Fungsi |
| :--- | :--- | :--- |
| `geopandas` + `pyogrio` | `turbo_vector_clip`, `turbo_vector_dissolve`, `turbo_vector_buffer`, `turbo_vector_overlay`, `turbo_vector_reproject_area` | Clip, Dissolve, Buffer, Overlay, Reproject + hitung `Luas_Ha` |
| `rasterio` + GDAL | `turbo_raster_clip`, `turbo_raster_reproject`, `turbo_raster_mosaic`, `turbo_raster_spectral_index`, `turbo_raster_to_polygon` | Clip/mask, reproject, mosaic, NDVI/NDWI/NDBI, raster → poligon |
| WhiteboxTools (Rust) | `turbo_whitebox_run` | DEM: slope, aspect, hillshade, fill, flow accumulation, watershed |
| DuckDB Spatial | `turbo_duckdb_spatial` | SQL spasial jutaan fitur, ekspor ke `.shp`/`.gpkg` |

### 4. Manajemen job
`job_status`, `list_jobs`, `cancel_job`. Lihat bagian [job latar belakang](#job-latar-belakang-anti-timeout).

---

## Job latar belakang (anti timeout)

Proses lama (geoprocessing, export, turbo) ditunggu maksimal **25 detik**. Kalau belum selesai, tool mengembalikan `status: "running"` dan `job_id`, dan proses **tetap berjalan** di latar belakang (maksimal 6 jam).

- `job_status(job_id)`: progress %, log terakhir, hasil akhir
- `list_jobs()` dan `cancel_job(job_id)`
- Log tiap job: `%TEMP%\arcmap_mcp_jobs\<job_id>\`. Bisa dipantau langsung dari tab **Server & Log** di MCP Studio.

---

## Variabel lingkungan

| Nama | Default | Fungsi |
|---|---|---|
| `ARCGIS_PYTHON27` | `C:\Python27\ArcGIS10.8\python.exe` | Python 2.7 bawaan ArcGIS |
| `ARCMAP_EXE` | `C:\Program Files (x86)\ArcGIS\Desktop10.8\bin\ArcMap.exe` | Untuk `launch_arcmap` |
| `ARCMAP_MCP_WAIT_S` | `25` | Lama tool menunggu sebelum menjadi job latar belakang |
| `ARCMAP_MCP_MAX_JOB_S` | `21600` | Batas maksimum satu job (detik) |
| `ARCMAP_MCP_JOBS_DIR` | `%TEMP%\arcmap_mcp_jobs` | Folder log job |
| `ARCMAP_MCP_DIR` | folder repo | Dipakai add-in untuk menemukan Studio |

Variabel tambahan bisa diisi di MCP Studio › **Pengaturan** › *Env tambahan*, lalu klik **Simpan + Sinkron semua**.

---

## Pemecahan masalah

| Gejala | Solusi |
|---|---|
| `ping` → `connected: false` | Buka ArcMap dulu. Tutup dialog yang sedang terbuka di ArcMap |
| *ArcGIS Python 2.7 not found* | Sesuaikan `ARCGIS_PYTHON27` di **Pengaturan** (mis. `ArcGIS10.7`) |
| Toolbar tidak muncul | *Customize › Toolbars › AI AGENT (MCP)*. Bila tidak ada: *Customize › Add-In Manager › Options › Load all Add-Ins without restrictions* |
| Server tidak muncul di aplikasi AI | Klik **Tes Server + Ping ArcMap** di Studio, lalu muat ulang aplikasinya |
| `Request timed out` | Pakai `job_status(job_id)`. Jangan jalankan ulang tool yang sama |
| Paket kurang (✕ di *Cek Dependensi*) | `.venv\Scripts\pip install -r requirements.txt` |
| Uji manual tanpa AI | `.venv\Scripts\python -c "import arcmap_mcp_server as s; print(s.ping())"` |

---

## Struktur folder

```
arcmap-mcp/
├─ arcmap_mcp_server.py     server MCP (Python 3)
├─ arcmap_worker.py         worker ArcObjects/arcpy (Python 2.7)
├─ turbo_gis.py             engine 64-bit
├─ mcp_jobs.py              job latar belakang
├─ requirements.txt
├─ install.bat              instalasi sekali klik
├─ studio/                  MCP Studio (sinkron klien, server & log, pengaturan)
├─ addin/                   sumber Python Add-in toolbar ArcMap (+ makeaddin.py)
└─ examples/                contoh config Claude, Codex, Antigravity
```

---

## Kontribusi

Issue dan pull request dipersilakan. Lihat juga [CHANGELOG.md](CHANGELOG.md).

## Pembuat

**Muhammad Iqbal Maulana**. Dukung proyek ini dengan follow [LinkedIn](https://www.linkedin.com/in/muhammad-iqbal-maulana-80939234a/) dan beri ⭐ di repo ini.

## Lisensi

[MIT](LICENSE) © 2026 Muhammad Iqbal Maulana. ArcGIS, ArcMap, dan ArcObjects adalah merek dagang Esri. Proyek ini tidak berafiliasi dengan Esri, Anthropic, OpenAI, maupun Google.
