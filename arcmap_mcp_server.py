"""
ArcMap 10.8 Local MCP Server  (v2: job latar belakang anti-timeout) (100% Free, Open-Source, Local)
Bridges MCP clients (Claude, Codex, Antigravity, ... via stdio) to:
1. Live ArcMap 10.8 Desktop via ArcObjects COM (AppROT) - fast (<0.5s)
2. ArcGIS 10.8 Python 2.7 (arcpy) - geoprocessing, inspection, MXD export
"""
from __future__ import annotations

import json
import os
import re
import subprocess
import sys
from typing import Any, Callable, Dict, List, Optional

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import mcp_jobs  # noqa: E402  (job latar belakang anti-timeout)

try:
    from mcp.server.mcpserver import MCPServer as _MCPServer
except ImportError:
    from mcp.server.fastmcp import FastMCP as _MCPServer

mcp = _MCPServer("arcmap-mcp")

ARCGIS_PYTHON27 = os.environ.get(
    "ARCGIS_PYTHON27", r"C:\Python27\ArcGIS10.8\python.exe"
)
ARCMAP_EXE = os.environ.get(
    "ARCMAP_EXE", r"C:\Program Files (x86)\ArcGIS\Desktop10.8\bin\ArcMap.exe"
)
WORKER_SCRIPT = os.path.join(os.path.dirname(os.path.abspath(__file__)), "arcmap_worker.py")
RESULT_MARKER = "__ARCMAP_MCP_JSON__:"


# Aksi yang bisa lama -> jalan di latar belakang (tidak pernah dibunuh karena timeout klien)
LONG_ACTIONS = {"describe_dataset", "get_attribute_table", "inspect_mxd", "export_mxd",
                "run_geoprocessing", "execute_arcpy"}


def _worker_env() -> Dict[str, str]:
    env = dict(os.environ)
    for k in ("PYTHONHOME", "PYTHONPATH", "VIRTUAL_ENV", "GDAL_DATA", "PROJ_LIB", "PROJ_DATA"):
        env.pop(k, None)
    env["PYTHONIOENCODING"] = "utf-8"
    env["PYTHONUNBUFFERED"] = "1"
    return env


def _run_worker(action: str, params: Optional[Dict[str, Any]] = None, timeout: int = 120,
                on_done: Optional[Callable] = None) -> Dict[str, Any]:
    """Jalankan arcmap_worker.py (Python 2.7) sebagai job.
    - Aksi cepat (COM/AppROT): ditunggu, dibunuh bila > timeout (ArcMap hang).
    - Aksi lama (LONG_ACTIONS): ditunggu maks ~25 detik; bila belum selesai dikembalikan
      status 'running' + job_id dan proses TETAP berjalan (pantau dengan job_status)."""
    if not os.path.exists(ARCGIS_PYTHON27):
        return {
            "ok": False,
            "error": f"ArcGIS Python 2.7 not found at: {ARCGIS_PYTHON27}",
        }
    payload = json.dumps({"action": action, "params": params or {}}, ensure_ascii=False)
    long_job = action in LONG_ACTIONS
    job = mcp_jobs.start_process(
        "arcmap:" + action,
        [ARCGIS_PYTHON27, "-u", WORKER_SCRIPT],
        mcp_jobs.parse_marker,
        stdin_bytes=payload.encode("utf-8"),
        env=_worker_env(),
        max_s=mcp_jobs.MAX_JOB_S if long_job else timeout,
        on_done=on_done,
    )
    if long_job:
        return mcp_jobs.wait(job)
    res = mcp_jobs.wait(job, timeout + 5)
    if res.get("status") == "failed" and "batas waktu" in str(res.get("error", "")):
        res["error"] = (f"ArcMap tidak merespons dalam {timeout} detik untuk '{action}'. "
                        "ArcMap mungkin sedang sibuk / ada dialog terbuka.")
    return res


@mcp.tool()
def ping() -> Dict[str, Any]:
    """Check connectivity to live running ArcMap 10.8 instances via ArcObjects AppROT."""
    return _run_worker("ping", timeout=15)


@mcp.tool()
def launch_arcmap(mxd_path: str = "") -> Dict[str, Any]:
    """Launch ArcMap 10.8 Desktop, optionally opening a specific .mxd project file."""
    if not os.path.exists(ARCMAP_EXE):
        return {"ok": False, "error": f"ArcMap.exe not found at: {ARCMAP_EXE}"}
    cmd = [ARCMAP_EXE]
    if mxd_path:
        if not os.path.exists(mxd_path):
            return {"ok": False, "error": f"MXD file does not exist: {mxd_path}"}
        cmd.append(mxd_path)
    proc = subprocess.Popen(cmd)
    return {"ok": True, "pid": proc.pid, "mxd_path": mxd_path or None}


@mcp.tool()
def list_layers(instance_index: int = 0) -> Dict[str, Any]:
    """List all layers (index, name, visibility) in the active Data Frame of the live ArcMap window."""
    return _run_worker("list_layers", {"instance_index": instance_index}, timeout=20)


@mcp.tool()
def add_raster_layer(
    file_path: str,
    layer_name: str = "",
    zoom_to: bool = True,
    instance_index: int = 0,
) -> Dict[str, Any]:
    """Add a raster file (.tif, .img, etc.) live into the open ArcMap session and refresh the view."""
    return _run_worker(
        "add_raster_layer",
        {
            "file_path": file_path,
            "layer_name": layer_name,
            "zoom_to": zoom_to,
            "instance_index": instance_index,
        },
        timeout=30,
    )


@mcp.tool()
def add_vector_layer(
    file_path: str,
    layer_name: str = "",
    zoom_to: bool = True,
    instance_index: int = 0,
) -> Dict[str, Any]:
    """Add a Shapefile (.shp) or FileGDB feature class (path\\to\\db.gdb\\FeatureClass) live into ArcMap."""
    return _run_worker(
        "add_vector_layer",
        {
            "file_path": file_path,
            "layer_name": layer_name,
            "zoom_to": zoom_to,
            "instance_index": instance_index,
        },
        timeout=30,
    )


@mcp.tool()
def remove_layer(layer_name: str, instance_index: int = 0) -> Dict[str, Any]:
    """Remove layer(s) matching layer_name from the active Data Frame in live ArcMap."""
    return _run_worker(
        "remove_layer",
        {"layer_name": layer_name, "instance_index": instance_index},
        timeout=20,
    )


@mcp.tool()
def set_layer_visibility(
    layer_name: str, visible: bool, instance_index: int = 0
) -> Dict[str, Any]:
    """Show or hide a layer by name in the live ArcMap Table of Contents and refresh the map."""
    return _run_worker(
        "set_layer_visibility",
        {"layer_name": layer_name, "visible": visible, "instance_index": instance_index},
        timeout=20,
    )


@mcp.tool()
def zoom_to_layer(layer_name: str, instance_index: int = 0) -> Dict[str, Any]:
    """Zoom the live ArcMap ActiveView to the extent of the specified layer."""
    return _run_worker(
        "zoom_to_layer",
        {"layer_name": layer_name, "instance_index": instance_index},
        timeout=20,
    )


@mcp.tool()
def set_spatial_reference(epsg_code: int, instance_index: int = 0) -> Dict[str, Any]:
    """Set the active Data Frame coordinate system in live ArcMap using an EPSG code (e.g. 4326, 32748)."""
    return _run_worker(
        "set_spatial_reference",
        {"epsg_code": epsg_code, "instance_index": instance_index},
        timeout=20,
    )


@mcp.tool()
def refresh_map(instance_index: int = 0) -> Dict[str, Any]:
    """Force refresh the Table of Contents and ActiveView in live ArcMap."""
    return _run_worker("refresh_map", {"instance_index": instance_index}, timeout=20)


@mcp.tool()
def describe_dataset(dataset_path: str) -> Dict[str, Any]:
    """Describe a shapefile, feature class, or raster via arcpy (type, CRS, extent, count, fields)."""
    return _run_worker("describe_dataset", {"dataset_path": dataset_path}, timeout=120)


@mcp.tool()
def get_attribute_table(
    dataset_path: str,
    fields: Optional[List[str]] = None,
    where_clause: str = "",
    limit: int = 50,
) -> Dict[str, Any]:
    """Read rows from a vector/table attribute table via arcpy.da.SearchCursor."""
    return _run_worker(
        "get_attribute_table",
        {
            "dataset_path": dataset_path,
            "fields": fields,
            "where_clause": where_clause,
            "limit": limit,
        },
        timeout=120,
    )


@mcp.tool()
def inspect_mxd(mxd_path: str) -> Dict[str, Any]:
    """Inspect an .mxd map document (data frames, layers, data sources, broken links) via arcpy.mapping."""
    return _run_worker("inspect_mxd", {"mxd_path": mxd_path}, timeout=120)


@mcp.tool()
def export_mxd(
    mxd_path: str,
    output_path: str,
    format: str = "png",
    dpi: int = 150,
) -> Dict[str, Any]:
    """Export an .mxd document to PNG, JPEG, or PDF using arcpy.mapping."""
    return _run_worker(
        "export_mxd",
        {"mxd_path": mxd_path, "output_path": output_path, "format": format, "dpi": dpi},
        timeout=180,
    )


@mcp.tool()
def run_geoprocessing(
    tool_name: str,
    args: Optional[List[Any]] = None,
    kwargs: Optional[Dict[str, Any]] = None,
    overwrite: bool = True,
) -> Dict[str, Any]:
    """Run any arcpy geoprocessing tool (e.g., Buffer_analysis, Clip_analysis, Dissolve_management, ProjectRaster_management).
    Proses lama otomatis lanjut di latar belakang: bila hasil berisi status 'running' dan job_id,
    panggil job_status(job_id) sampai 'done'. Jangan menjalankan ulang tool yang sama."""
    return _run_worker(
        "run_geoprocessing",
        {
            "tool_name": tool_name,
            "args": args or [],
            "kwargs": kwargs or {},
            "overwrite": overwrite,
        },
        timeout=300,
    )


@mcp.tool()
def execute_arcpy(code: str) -> Dict[str, Any]:
    """Execute custom Python 2.7 arcpy code. Assign to `result` variable to return structured data.
    print() tampil langsung di log job. Proses lama otomatis lanjut di latar belakang: bila hasil
    berisi status 'running' dan job_id, panggil job_status(job_id) sampai 'done' (jangan jalankan
    ulang, jangan pakai sleep)."""
    return _run_worker("execute_arcpy", {"code": code}, timeout=300)


# =============================================================================
# TURBO 64-BIT GIS TOOLS (GeoPandas+pyogrio, Rasterio+GDAL, Whitebox, DuckDB)
# Runs 10x-30x faster than 32-bit arcpy, then optionally loads live into ArcMap!
# =============================================================================
def _maybe_load_to_arcmap(output_path: Optional[str], is_raster: bool, add_to_arcmap: bool, zoom_to: bool = True) -> Dict[str, Any]:
    if not add_to_arcmap or not output_path or not os.path.exists(output_path):
        return {"loaded_to_arcmap": False}
    action = "add_raster_layer" if is_raster else "add_vector_layer"
    res = _run_worker(action, {"file_path": output_path, "zoom_to": zoom_to}, timeout=30)
    return {"loaded_to_arcmap": bool(res.get("ok")), "arcmap_result": res}


@mcp.tool()
def turbo_vector_clip(
    input_path: str,
    mask_path: str,
    output_path: str,
    add_to_arcmap: bool = True,
) -> Dict[str, Any]:
    """[Turbo 64-bit GeoPandas+pyogrio] Clip a vector layer by mask polygon (10x-30x faster than arcpy) and optionally add live to ArcMap."""
    def _work() -> Dict[str, Any]:
        import turbo_gis
        try:
            res = turbo_gis.vector_clip(input_path, mask_path, output_path)
            res.update(_maybe_load_to_arcmap(res.get("output_path"), False, add_to_arcmap))
            return {"ok": True, "data": res}
        except Exception as exc:
            return {"ok": False, "error": str(exc)}

    return mcp_jobs.wait(mcp_jobs.start_thread('turbo_vector_clip', _work))


@mcp.tool()
def turbo_vector_dissolve(
    input_path: str,
    output_path: str,
    by_field: str = "",
    calc_area_ha: bool = True,
    add_to_arcmap: bool = True,
) -> Dict[str, Any]:
    """[Turbo 64-bit GeoPandas+pyogrio] Dissolve vector polygons by field with automatic Luas_Ha calculation and live ArcMap load."""
    def _work() -> Dict[str, Any]:
        import turbo_gis
        try:
            res = turbo_gis.vector_dissolve(input_path, output_path, by_field=by_field, calc_area_ha=calc_area_ha)
            res.update(_maybe_load_to_arcmap(res.get("output_path"), False, add_to_arcmap))
            return {"ok": True, "data": res}
        except Exception as exc:
            return {"ok": False, "error": str(exc)}

    return mcp_jobs.wait(mcp_jobs.start_thread('turbo_vector_dissolve', _work))


@mcp.tool()
def turbo_vector_buffer(
    input_path: str,
    distance: float,
    output_path: str,
    dissolve_all: bool = False,
    add_to_arcmap: bool = True,
) -> Dict[str, Any]:
    """[Turbo 64-bit GeoPandas+pyogrio] Fast buffer (auto-UTM if geographic CRS) and optionally load live into ArcMap."""
    def _work() -> Dict[str, Any]:
        import turbo_gis
        try:
            res = turbo_gis.vector_buffer(input_path, distance, output_path, dissolve_all=dissolve_all)
            res.update(_maybe_load_to_arcmap(res.get("output_path"), False, add_to_arcmap))
            return {"ok": True, "data": res}
        except Exception as exc:
            return {"ok": False, "error": str(exc)}

    return mcp_jobs.wait(mcp_jobs.start_thread('turbo_vector_buffer', _work))


@mcp.tool()
def turbo_vector_overlay(
    left_path: str,
    right_path: str,
    output_path: str,
    how: str = "intersection",
    calc_area_ha: bool = True,
    add_to_arcmap: bool = True,
) -> Dict[str, Any]:
    """[Turbo 64-bit GeoPandas+pyogrio] Fast vector overlay (intersection, union, difference, symmetric_difference) with area calc."""
    def _work() -> Dict[str, Any]:
        import turbo_gis
        try:
            res = turbo_gis.vector_overlay(left_path, right_path, output_path, how=how, calc_area_ha=calc_area_ha)
            res.update(_maybe_load_to_arcmap(res.get("output_path"), False, add_to_arcmap))
            return {"ok": True, "data": res}
        except Exception as exc:
            return {"ok": False, "error": str(exc)}

    return mcp_jobs.wait(mcp_jobs.start_thread('turbo_vector_overlay', _work))


@mcp.tool()
def turbo_vector_reproject_area(
    input_path: str,
    output_path: str,
    target_epsg: Optional[int] = None,
    calc_area: bool = True,
    area_field: str = "Luas_Ha",
    unit: str = "ha",
    add_to_arcmap: bool = True,
) -> Dict[str, Any]:
    """[Turbo 64-bit GeoPandas+pyogrio] Reproject vector layer and/or calculate area (ha, km2, m2) rapidly."""
    def _work() -> Dict[str, Any]:
        import turbo_gis
        try:
            res = turbo_gis.vector_reproject_and_area(
                input_path, output_path, target_epsg=target_epsg, calc_area=calc_area, area_field=area_field, unit=unit
            )
            res.update(_maybe_load_to_arcmap(res.get("output_path"), False, add_to_arcmap))
            return {"ok": True, "data": res}
        except Exception as exc:
            return {"ok": False, "error": str(exc)}

    return mcp_jobs.wait(mcp_jobs.start_thread('turbo_vector_reproject_area', _work))


@mcp.tool()
def turbo_raster_clip(
    raster_path: str,
    mask_vector_path: str,
    output_path: str,
    nodata: Optional[float] = None,
    add_to_arcmap: bool = True,
) -> Dict[str, Any]:
    """[Turbo 64-bit Rasterio+GDAL] Fast raster clip/mask by vector boundary (LZW compressed) and load live into ArcMap."""
    def _work() -> Dict[str, Any]:
        import turbo_gis
        try:
            res = turbo_gis.raster_clip(raster_path, mask_vector_path, output_path, nodata=nodata)
            res.update(_maybe_load_to_arcmap(res.get("output_path"), True, add_to_arcmap))
            return {"ok": True, "data": res}
        except Exception as exc:
            return {"ok": False, "error": str(exc)}

    return mcp_jobs.wait(mcp_jobs.start_thread('turbo_raster_clip', _work))


@mcp.tool()
def turbo_raster_reproject(
    raster_path: str,
    target_epsg: int,
    output_path: str,
    resampling: str = "nearest",
    add_to_arcmap: bool = True,
) -> Dict[str, Any]:
    """[Turbo 64-bit Rasterio+GDAL] Fast raster reprojection to target EPSG (nearest, bilinear, cubic, mode)."""
    def _work() -> Dict[str, Any]:
        import turbo_gis
        try:
            res = turbo_gis.raster_reproject(raster_path, target_epsg, output_path, resampling=resampling)
            res.update(_maybe_load_to_arcmap(res.get("output_path"), True, add_to_arcmap))
            return {"ok": True, "data": res}
        except Exception as exc:
            return {"ok": False, "error": str(exc)}

    return mcp_jobs.wait(mcp_jobs.start_thread('turbo_raster_reproject', _work))


@mcp.tool()
def turbo_raster_mosaic(
    raster_paths: List[str],
    output_path: str,
    add_to_arcmap: bool = True,
) -> Dict[str, Any]:
    """[Turbo 64-bit Rasterio+GDAL] Merge/mosaic multiple rasters into one LZW-compressed GeoTIFF."""
    def _work() -> Dict[str, Any]:
        import turbo_gis
        try:
            res = turbo_gis.raster_mosaic(raster_paths, output_path)
            res.update(_maybe_load_to_arcmap(res.get("output_path"), True, add_to_arcmap))
            return {"ok": True, "data": res}
        except Exception as exc:
            return {"ok": False, "error": str(exc)}

    return mcp_jobs.wait(mcp_jobs.start_thread('turbo_raster_mosaic', _work))


@mcp.tool()
def turbo_raster_spectral_index(
    raster_path: str,
    band_a: int,
    band_b: int,
    output_path: str,
    index_name: str = "NDVI",
    add_to_arcmap: bool = True,
) -> Dict[str, Any]:
    """[Turbo 64-bit Rasterio+NumPy] Fast normalized difference index (band_a - band_b)/(band_a + band_b) for NDVI, NDWI, NDBI."""
    def _work() -> Dict[str, Any]:
        import turbo_gis
        try:
            res = turbo_gis.raster_spectral_index(raster_path, band_a, band_b, output_path, index_name=index_name)
            res.update(_maybe_load_to_arcmap(res.get("output_path"), True, add_to_arcmap))
            return {"ok": True, "data": res}
        except Exception as exc:
            return {"ok": False, "error": str(exc)}

    return mcp_jobs.wait(mcp_jobs.start_thread('turbo_raster_spectral_index', _work))


@mcp.tool()
def turbo_raster_to_polygon(
    raster_path: str,
    output_path: str,
    band: int = 1,
    field_name: str = "gridcode",
    dissolve: bool = True,
    calc_area_ha: bool = True,
    add_to_arcmap: bool = True,
) -> Dict[str, Any]:
    """[Turbo 64-bit Rasterio+GeoPandas] Fast raster-to-polygon conversion with optional dissolve & Luas_Ha calculation."""
    def _work() -> Dict[str, Any]:
        import turbo_gis
        try:
            res = turbo_gis.raster_to_polygon(
                raster_path, output_path, band=band, field_name=field_name, dissolve=dissolve, calc_area_ha=calc_area_ha
            )
            res.update(_maybe_load_to_arcmap(res.get("output_path"), False, add_to_arcmap))
            return {"ok": True, "data": res}
        except Exception as exc:
            return {"ok": False, "error": str(exc)}

    return mcp_jobs.wait(mcp_jobs.start_thread('turbo_raster_to_polygon', _work))


@mcp.tool()
def turbo_whitebox_run(
    tool_name: str,
    args: Dict[str, Any],
    working_dir: str = "",
    output_is_raster: bool = True,
    add_to_arcmap: bool = True,
) -> Dict[str, Any]:
    """[Turbo Rust Multi-threaded WhiteboxTools] Run any WhiteboxTools DEM/Hydrology/Terrain tool (e.g. slope, aspect, hillshade, fill_depressions, d8_flow_accumulation, watershed)."""
    def _work() -> Dict[str, Any]:
        import turbo_gis
        try:
            res = turbo_gis.whitebox_run(tool_name, args=args, working_dir=working_dir)
            res.update(_maybe_load_to_arcmap(res.get("output_path"), output_is_raster, add_to_arcmap))
            return {"ok": True, "data": res}
        except Exception as exc:
            return {"ok": False, "error": str(exc)}

    return mcp_jobs.wait(mcp_jobs.start_thread('turbo_whitebox_run', _work))


@mcp.tool()
def turbo_duckdb_spatial(
    sql: str,
    output_path: str = "",
    output_epsg: int = 4326,
    limit: int = 100,
    add_to_arcmap: bool = True,
) -> Dict[str, Any]:
    """[Turbo DuckDB Spatial] Run blazing-fast SQL spatial queries/joins/overlays via ST_Read() on huge datasets and optionally export to .shp/.gpkg & load into ArcMap."""
    def _work() -> Dict[str, Any]:
        import turbo_gis
        try:
            res = turbo_gis.duckdb_spatial_query(sql, output_path=output_path, output_epsg=output_epsg, limit=limit)
            if output_path and output_path.lower().endswith(".shp"):
                res.update(_maybe_load_to_arcmap(res.get("output_path"), False, add_to_arcmap))
            return {"ok": True, "data": res}
        except Exception as exc:
            return {"ok": False, "error": str(exc)}

    return mcp_jobs.wait(mcp_jobs.start_thread('turbo_duckdb_spatial', _work))


# =============================================================================
# JOB LATAR BELAKANG (anti "Request timed out")
# =============================================================================
@mcp.tool()
def job_status(job_id: str, wait_seconds: float = 20) -> Dict[str, Any]:
    """Pantau / ambil hasil job latar belakang. Tool yang lama (execute_arcpy,
    run_geoprocessing, turbo_*) mengembalikan status 'running' + job_id bila
    belum selesai dalam ~25 detik; prosesnya TETAP berjalan. Panggil tool ini berulang
    (menunggu hingga wait_seconds, maks 25) sampai status 'done' atau 'failed'.
    Menampilkan progress (%) dan log terakhir."""
    return mcp_jobs.status(job_id, wait_seconds)


@mcp.tool()
def list_jobs() -> Dict[str, Any]:
    """Daftar job latar belakang terbaru (running/done/failed/cancelled) beserta progress."""
    return mcp_jobs.list_all()


@mcp.tool()
def cancel_job(job_id: str) -> Dict[str, Any]:
    """Hentikan job latar belakang (proses arcpy / turbo beserta anak prosesnya)."""
    return mcp_jobs.cancel(job_id)


if __name__ == "__main__":
    mcp.run()
