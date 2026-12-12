"""
Turbo 64-bit GIS Engine for arcmap-mcp
Integrates 4 high-speed open-source GitHub GIS engines:
1. geopandas/geopandas + pyogrio  (Fast 64-bit vector processing)
2. rasterio/rasterio + GDAL       (Fast 64-bit raster processing)
3. jblindsay/whitebox-tools       (Multi-threaded Rust DEM/Hydrology/Terrain)
4. duckdb/duckdb-spatial          (Fast SQL spatial overlay & analytics)
"""
from __future__ import annotations

import os
import time
from typing import Any, Dict, List, Optional


def _ensure_parent_dir(path: str) -> None:
    parent = os.path.dirname(os.path.abspath(path))
    if parent and not os.path.exists(parent):
        os.makedirs(parent, exist_ok=True)


def _write_gdf(gdf, output_path: str) -> None:
    _ensure_parent_dir(output_path)
    ext = os.path.splitext(output_path)[1].lower()
    driver = "ESRI Shapefile" if ext == ".shp" else ("GPKG" if ext == ".gpkg" else None)
    if driver:
        gdf.to_file(output_path, driver=driver, engine="pyogrio")
    else:
        gdf.to_file(output_path, engine="pyogrio")


def _add_area_column(gdf, field_name: str = "Luas_Ha", unit: str = "ha") -> None:
    work = gdf
    if work.crs is None:
        return
    if work.crs.is_geographic:
        # Estimate UTM zone automatically for accurate area calculation
        work = work.to_crs(work.estimate_utm_crs())
    area_m2 = work.geometry.area
    u = unit.lower()
    if u in ("ha", "hectare", "hektar"):
        gdf[field_name] = (area_m2 / 10000.0).round(4)
    elif u in ("km2", "sqkm"):
        gdf[field_name] = (area_m2 / 1_000_000.0).round(6)
    else:
        gdf[field_name] = area_m2.round(2)


# =============================================================================
# 1. GeoPandas + pyogrio (Vector Turbo)
# =============================================================================
def vector_clip(input_path: str, mask_path: str, output_path: str) -> Dict[str, Any]:
    import geopandas as gpd

    t0 = time.perf_counter()
    gdf = gpd.read_file(input_path, engine="pyogrio")
    mask = gpd.read_file(mask_path, engine="pyogrio")
    if gdf.crs and mask.crs and gdf.crs != mask.crs:
        mask = mask.to_crs(gdf.crs)
    clipped = gpd.clip(gdf, mask)
    _write_gdf(clipped, output_path)
    return {
        "engine": "geopandas+pyogrio",
        "operation": "clip",
        "input_features": len(gdf),
        "output_features": len(clipped),
        "crs": str(clipped.crs),
        "output_path": os.path.abspath(output_path),
        "elapsed_sec": round(time.perf_counter() - t0, 3),
    }


def vector_dissolve(
    input_path: str,
    output_path: str,
    by_field: str = "",
    calc_area_ha: bool = True,
) -> Dict[str, Any]:
    import geopandas as gpd

    t0 = time.perf_counter()
    gdf = gpd.read_file(input_path, engine="pyogrio")
    if by_field:
        dissolved = gdf.dissolve(by=by_field, as_index=False)
    else:
        dissolved = gdf.dissolve()
    if calc_area_ha:
        _add_area_column(dissolved, "Luas_Ha", "ha")
    _write_gdf(dissolved, output_path)
    return {
        "engine": "geopandas+pyogrio",
        "operation": "dissolve",
        "by_field": by_field or None,
        "input_features": len(gdf),
        "output_features": len(dissolved),
        "crs": str(dissolved.crs),
        "output_path": os.path.abspath(output_path),
        "elapsed_sec": round(time.perf_counter() - t0, 3),
    }


def vector_buffer(
    input_path: str,
    distance: float,
    output_path: str,
    dissolve_all: bool = False,
) -> Dict[str, Any]:
    import geopandas as gpd

    t0 = time.perf_counter()
    gdf = gpd.read_file(input_path, engine="pyogrio")
    orig_crs = gdf.crs
    reprojected = False
    if orig_crs and orig_crs.is_geographic:
        utm_crs = gdf.estimate_utm_crs()
        gdf = gdf.to_crs(utm_crs)
        reprojected = True

    gdf["geometry"] = gdf.geometry.buffer(distance)
    if dissolve_all:
        gdf = gdf.dissolve()
    if reprojected and orig_crs:
        gdf = gdf.to_crs(orig_crs)
    _write_gdf(gdf, output_path)
    return {
        "engine": "geopandas+pyogrio",
        "operation": "buffer",
        "distance_meters": distance if reprojected else distance,
        "auto_utm_buffer": reprojected,
        "output_features": len(gdf),
        "output_path": os.path.abspath(output_path),
        "elapsed_sec": round(time.perf_counter() - t0, 3),
    }


def vector_overlay(
    left_path: str,
    right_path: str,
    output_path: str,
    how: str = "intersection",
    calc_area_ha: bool = True,
) -> Dict[str, Any]:
    import geopandas as gpd

    t0 = time.perf_counter()
    left = gpd.read_file(left_path, engine="pyogrio")
    right = gpd.read_file(right_path, engine="pyogrio")
    if left.crs and right.crs and left.crs != right.crs:
        right = right.to_crs(left.crs)
    res = gpd.overlay(left, right, how=how)
    if calc_area_ha:
        _add_area_column(res, "Luas_Ha", "ha")
    _write_gdf(res, output_path)
    return {
        "engine": "geopandas+pyogrio",
        "operation": f"overlay:{how}",
        "output_features": len(res),
        "crs": str(res.crs),
        "output_path": os.path.abspath(output_path),
        "elapsed_sec": round(time.perf_counter() - t0, 3),
    }


def vector_reproject_and_area(
    input_path: str,
    output_path: str,
    target_epsg: Optional[int] = None,
    calc_area: bool = True,
    area_field: str = "Luas_Ha",
    unit: str = "ha",
) -> Dict[str, Any]:
    import geopandas as gpd

    t0 = time.perf_counter()
    gdf = gpd.read_file(input_path, engine="pyogrio")
    if target_epsg:
        gdf = gdf.to_crs(epsg=int(target_epsg))
    if calc_area:
        _add_area_column(gdf, area_field, unit)
    _write_gdf(gdf, output_path)
    total_area = float(gdf[area_field].sum()) if (calc_area and area_field in gdf.columns) else None
    return {
        "engine": "geopandas+pyogrio",
        "operation": "reproject_and_area",
        "feature_count": len(gdf),
        "crs": str(gdf.crs),
        "area_field": area_field if calc_area else None,
        "total_area": round(total_area, 4) if total_area is not None else None,
        "unit": unit if calc_area else None,
        "output_path": os.path.abspath(output_path),
        "elapsed_sec": round(time.perf_counter() - t0, 3),
    }


# =============================================================================
# 2. Rasterio + GDAL (Raster Turbo)
# =============================================================================
def raster_clip(
    raster_path: str,
    mask_vector_path: str,
    output_path: str,
    nodata: Optional[float] = None,
) -> Dict[str, Any]:
    import geopandas as gpd
    import rasterio
    from rasterio.mask import mask

    t0 = time.perf_counter()
    _ensure_parent_dir(output_path)
    with rasterio.open(raster_path) as src:
        gdf = gpd.read_file(mask_vector_path, engine="pyogrio")
        if gdf.crs and src.crs and gdf.crs != src.crs:
            gdf = gdf.to_crs(src.crs)
        geoms = [geom.__geo_interface__ for geom in gdf.geometry if geom is not None]
        use_nodata = nodata if nodata is not None else (src.nodata if src.nodata is not None else 0)
        out_img, out_transform = mask(src, geoms, crop=True, nodata=use_nodata)
        out_meta = src.meta.copy()
        out_meta.update(
            {
                "driver": "GTiff",
                "height": out_img.shape[1],
                "width": out_img.shape[2],
                "transform": out_transform,
                "nodata": use_nodata,
                "compress": "lzw",
            }
        )
        with rasterio.open(output_path, "w", **out_meta) as dst:
            dst.write(out_img)
    return {
        "engine": "rasterio+gdal",
        "operation": "raster_clip",
        "shape": list(out_img.shape),
        "crs": str(out_meta["crs"]),
        "output_path": os.path.abspath(output_path),
        "elapsed_sec": round(time.perf_counter() - t0, 3),
    }


def raster_reproject(
    raster_path: str,
    target_epsg: int,
    output_path: str,
    resampling: str = "nearest",
) -> Dict[str, Any]:
    import rasterio
    from rasterio.warp import Resampling, calculate_default_transform, reproject

    t0 = time.perf_counter()
    _ensure_parent_dir(output_path)
    resamp_map = {
        "nearest": Resampling.nearest,
        "bilinear": Resampling.bilinear,
        "cubic": Resampling.cubic,
        "mode": Resampling.mode,
    }
    rs = resamp_map.get(resampling.lower(), Resampling.nearest)
    dst_crs = f"EPSG:{int(target_epsg)}"

    with rasterio.open(raster_path) as src:
        transform, width, height = calculate_default_transform(
            src.crs, dst_crs, src.width, src.height, *src.bounds
        )
        kwargs = src.meta.copy()
        kwargs.update(
            {
                "driver": "GTiff",
                "crs": dst_crs,
                "transform": transform,
                "width": width,
                "height": height,
                "compress": "lzw",
            }
        )
        with rasterio.open(output_path, "w", **kwargs) as dst:
            for i in range(1, src.count + 1):
                reproject(
                    source=rasterio.band(src, i),
                    destination=rasterio.band(dst, i),
                    src_transform=src.transform,
                    src_crs=src.crs,
                    dst_transform=transform,
                    dst_crs=dst_crs,
                    resampling=rs,
                )
    return {
        "engine": "rasterio+gdal",
        "operation": "raster_reproject",
        "target_crs": dst_crs,
        "width": width,
        "height": height,
        "output_path": os.path.abspath(output_path),
        "elapsed_sec": round(time.perf_counter() - t0, 3),
    }


def raster_mosaic(raster_paths: List[str], output_path: str) -> Dict[str, Any]:
    import rasterio
    from rasterio.merge import merge

    t0 = time.perf_counter()
    _ensure_parent_dir(output_path)
    srcs = [rasterio.open(p) for p in raster_paths]
    try:
        mosaic, out_trans = merge(srcs)
        out_meta = srcs[0].meta.copy()
        out_meta.update(
            {
                "driver": "GTiff",
                "height": mosaic.shape[1],
                "width": mosaic.shape[2],
                "transform": out_trans,
                "compress": "lzw",
            }
        )
        with rasterio.open(output_path, "w", **out_meta) as dst:
            dst.write(mosaic)
    finally:
        for s in srcs:
            s.close()
    return {
        "engine": "rasterio+gdal",
        "operation": "raster_mosaic",
        "input_count": len(raster_paths),
        "shape": list(mosaic.shape),
        "output_path": os.path.abspath(output_path),
        "elapsed_sec": round(time.perf_counter() - t0, 3),
    }


def raster_spectral_index(
    raster_path: str,
    band_a: int,
    band_b: int,
    output_path: str,
    index_name: str = "NDVI",
) -> Dict[str, Any]:
    """Compute normalized difference index (band_a - band_b) / (band_a + band_b)."""
    import numpy as np
    import rasterio

    t0 = time.perf_counter()
    _ensure_parent_dir(output_path)
    with rasterio.open(raster_path) as src:
        a = src.read(int(band_a)).astype("float32")
        b = src.read(int(band_b)).astype("float32")
        denom = a + b
        with np.errstate(divide="ignore", invalid="ignore"):
            idx = np.where(denom != 0, (a - b) / denom, -9999.0).astype("float32")
        meta = src.meta.copy()
        meta.update(
            {
                "driver": "GTiff",
                "dtype": "float32",
                "count": 1,
                "nodata": -9999.0,
                "compress": "lzw",
            }
        )
        with rasterio.open(output_path, "w", **meta) as dst:
            dst.write(idx, 1)
    valid = idx[idx != -9999.0]
    return {
        "engine": "rasterio+numpy",
        "operation": f"spectral_index:{index_name}",
        "min": float(valid.min()) if valid.size else None,
        "max": float(valid.max()) if valid.size else None,
        "mean": float(valid.mean()) if valid.size else None,
        "output_path": os.path.abspath(output_path),
        "elapsed_sec": round(time.perf_counter() - t0, 3),
    }


def raster_to_polygon(
    raster_path: str,
    output_path: str,
    band: int = 1,
    field_name: str = "gridcode",
    dissolve: bool = True,
    calc_area_ha: bool = True,
) -> Dict[str, Any]:
    import geopandas as gpd
    import rasterio
    from rasterio.features import shapes
    from shapely.geometry import shape

    t0 = time.perf_counter()
    with rasterio.open(raster_path) as src:
        img = src.read(int(band))
        nodata = src.nodata
        mask_arr = (img != nodata) if nodata is not None else None
        records = []
        for geom_dict, val in shapes(img, mask=mask_arr, transform=src.transform):
            records.append({field_name: int(val) if float(val).is_integer() else float(val), "geometry": shape(geom_dict)})
        gdf = gpd.GeoDataFrame(records, crs=src.crs)

    if dissolve and len(gdf) > 0:
        gdf = gdf.dissolve(by=field_name, as_index=False)
    if calc_area_ha and len(gdf) > 0:
        _add_area_column(gdf, "Luas_Ha", "ha")
    _write_gdf(gdf, output_path)
    return {
        "engine": "rasterio+geopandas",
        "operation": "raster_to_polygon",
        "dissolved": dissolve,
        "output_features": len(gdf),
        "crs": str(gdf.crs),
        "output_path": os.path.abspath(output_path),
        "elapsed_sec": round(time.perf_counter() - t0, 3),
    }


# =============================================================================
# 3. WhiteboxTools (Multi-threaded Rust DEM / Hydrology / Terrain)
# =============================================================================
def whitebox_run(
    tool_name: str,
    args: Optional[Dict[str, Any]] = None,
    working_dir: str = "",
) -> Dict[str, Any]:
    import whitebox

    t0 = time.perf_counter()
    wbt = whitebox.WhiteboxTools()
    wbt.set_verbose_mode(False)
    if working_dir:
        wbt.set_working_dir(working_dir)

    # Ensure output parent directory exists if 'output' is passed
    kwargs = dict(args or {})
    out_path = kwargs.get("output") or kwargs.get("out")
    if isinstance(out_path, str):
        _ensure_parent_dir(out_path)

    # Convert CamelCase or snake_case to python method name
    method_name = tool_name
    if not hasattr(wbt, method_name):
        # Try snake_case conversion
        import re
        snake = re.sub(r"(?<!^)(?=[A-Z])", "_", tool_name).lower()
        if hasattr(wbt, snake):
            method_name = snake
        else:
            raise ValueError(f"WhiteboxTools has no tool named '{tool_name}' (tried '{snake}').")

    fn = getattr(wbt, method_name)
    ret = fn(**kwargs)
    return {
        "engine": "whitebox-tools (Rust multi-threaded)",
        "tool": method_name,
        "return_code": ret,
        "output_path": os.path.abspath(out_path) if isinstance(out_path, str) else None,
        "elapsed_sec": round(time.perf_counter() - t0, 3),
    }


# =============================================================================
# 4. DuckDB Spatial (Blazing-Fast SQL Vector Overlay & Analytics)
# =============================================================================
def duckdb_spatial_query(
    sql: str,
    output_path: str = "",
    output_epsg: int = 4326,
    limit: int = 100,
) -> Dict[str, Any]:
    import duckdb

    t0 = time.perf_counter()
    con = duckdb.connect(":memory:")
    con.execute("INSTALL spatial; LOAD spatial;")

    if output_path:
        _ensure_parent_dir(output_path)
        ext = os.path.splitext(output_path)[1].lower()
        driver = "ESRI Shapefile" if ext == ".shp" else ("GPKG" if ext == ".gpkg" else "GeoJSON")
        escaped_out = output_path.replace("'", "''")
        copy_sql = (
            f"COPY ({sql}) TO '{escaped_out}' "
            f"WITH (FORMAT GDAL, DRIVER '{driver}', SRS 'EPSG:{int(output_epsg)}')"
        )
        con.execute(copy_sql)
        con.close()
        return {
            "engine": "duckdb-spatial",
            "operation": "sql_to_file",
            "driver": driver,
            "output_epsg": int(output_epsg),
            "output_path": os.path.abspath(output_path),
            "elapsed_sec": round(time.perf_counter() - t0, 3),
        }

    rel = con.execute(sql)
    cols = [d[0] for d in rel.description] if rel.description else []
    rows = rel.fetchmany(int(limit))
    con.close()
    return {
        "engine": "duckdb-spatial",
        "operation": "sql_query",
        "columns": cols,
        "row_count": len(rows),
        "rows": [dict(zip(cols, [str(v) if not isinstance(v, (int, float, bool, type(None))) else v for v in r])) for r in rows],
        "elapsed_sec": round(time.perf_counter() - t0, 3),
    }
