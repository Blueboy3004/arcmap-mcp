@echo off
REM Daftarkan server arcmap ke Claude Code (scope user). Sesuaikan jalurnya.
claude mcp add arcmap --scope user ^
  -e ARCGIS_PYTHON27=C:\Python27\ArcGIS10.8\python.exe ^
  -e "ARCMAP_EXE=C:\Program Files (x86)\ArcGIS\Desktop10.8\bin\ArcMap.exe" ^
  -- C:\arcmap-mcp\.venv\Scripts\python.exe C:\arcmap-mcp\arcmap_mcp_server.py
