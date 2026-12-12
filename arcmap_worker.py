# -*- coding: utf-8 -*-
"""
ArcMap 10.8 Worker (Python 2.7 / 32-bit)
- Fast COM / ArcObjects (AppROT) operations run in <0.5s without importing arcpy.
- Geoprocessing & data inspection operations lazily import arcpy on demand.
"""
from __future__ import print_function
import ctypes
from ctypes import wintypes
import json
import os
import sys
import traceback

# Ensure stdout handles UTF-8 cleanly
RESULT_MARKER = "__ARCMAP_MCP_JSON__:"


def to_unicode(val):
    if val is None:
        return None
    if isinstance(val, unicode):
        return val
    try:
        return val.decode("utf-8")
    except Exception:
        return unicode(str(val), errors="replace")


# =============================================================================
# PART 1: Fast ArcObjects COM Bridge (AppROT)
# =============================================================================
class GUID(ctypes.Structure):
    _fields_ = [
        ("Data1", wintypes.DWORD),
        ("Data2", wintypes.WORD),
        ("Data3", wintypes.WORD),
        ("Data4", ctypes.c_ubyte * 8),
    ]


class VARIANT(ctypes.Structure):
    _fields_ = [
        ("vt", wintypes.USHORT),
        ("wReserved1", wintypes.USHORT),
        ("wReserved2", wintypes.USHORT),
        ("wReserved3", wintypes.USHORT),
        ("bstrVal", ctypes.c_void_p),
        ("pad", ctypes.c_void_p),
    ]


class ArcObjectsBridge(object):
    def __init__(self):
        user32 = ctypes.windll.user32
        user32.OpenDesktopW.argtypes = [wintypes.LPCWSTR, wintypes.DWORD, wintypes.BOOL, wintypes.DWORD]
        user32.OpenDesktopW.restype = wintypes.HANDLE
        user32.SetThreadDesktop.argtypes = [wintypes.HANDLE]
        user32.SetThreadDesktop.restype = wintypes.BOOL
        hDesk = user32.OpenDesktopW(u"Default", 0, False, 0x10000000)
        if hDesk:
            user32.SetThreadDesktop(hDesk)

        self.ole32 = ctypes.windll.ole32
        self.oleaut32 = ctypes.windll.oleaut32
        self.ole32.CoInitialize(None)
        self.oleaut32.SysAllocString.argtypes = [wintypes.LPCWSTR]
        self.oleaut32.SysAllocString.restype = ctypes.c_void_p
        self.oleaut32.SysFreeString.argtypes = [ctypes.c_void_p]

    def make_guid(self, s):
        g = GUID()
        self.ole32.CLSIDFromString(to_unicode(s), ctypes.byref(g))
        return g

    def vtable(self, ptr):
        return ctypes.cast(
            ctypes.cast(ptr, ctypes.POINTER(ctypes.c_void_p))[0],
            ctypes.POINTER(ctypes.c_void_p),
        )

    def qi(self, ptr, iid_str):
        if not ptr:
            return None
        vt = self.vtable(ptr)
        QueryInterface = ctypes.WINFUNCTYPE(
            ctypes.c_long, ctypes.c_void_p, ctypes.POINTER(GUID), ctypes.POINTER(ctypes.c_void_p)
        )(vt[0])
        iid = self.make_guid(iid_str)
        out = ctypes.c_void_p()
        hr = QueryInterface(ptr, ctypes.byref(iid), ctypes.byref(out))
        return out.value if hr == 0 else None

    def get_bstr(self, ptr, idx):
        vt = self.vtable(ptr)
        fn = ctypes.WINFUNCTYPE(ctypes.c_long, ctypes.c_void_p, ctypes.POINTER(wintypes.LPWSTR))(vt[idx])
        bstr = wintypes.LPWSTR()
        hr = fn(ptr, ctypes.byref(bstr))
        if hr == 0 and bstr:
            val = bstr.value
            self.oleaut32.SysFreeString(bstr)
            return val
        return None

    def put_bstr(self, ptr, idx, val):
        vt = self.vtable(ptr)
        fn = ctypes.WINFUNCTYPE(ctypes.c_long, ctypes.c_void_p, ctypes.c_void_p)(vt[idx])
        bstr = self.oleaut32.SysAllocString(to_unicode(val))
        hr = fn(ptr, bstr)
        self.oleaut32.SysFreeString(bstr)
        return hr

    def get_long(self, ptr, idx):
        vt = self.vtable(ptr)
        fn = ctypes.WINFUNCTYPE(ctypes.c_long, ctypes.c_void_p, ctypes.POINTER(ctypes.c_long))(vt[idx])
        val = ctypes.c_long()
        hr = fn(ptr, ctypes.byref(val))
        return val.value if hr == 0 else None

    def put_long(self, ptr, idx, val):
        vt = self.vtable(ptr)
        fn = ctypes.WINFUNCTYPE(ctypes.c_long, ctypes.c_void_p, ctypes.c_long)(vt[idx])
        return fn(ptr, int(val))

    def get_bool(self, ptr, idx):
        vt = self.vtable(ptr)
        fn = ctypes.WINFUNCTYPE(ctypes.c_long, ctypes.c_void_p, ctypes.POINTER(ctypes.c_short))(vt[idx])
        val = ctypes.c_short()
        hr = fn(ptr, ctypes.byref(val))
        return bool(val.value) if hr == 0 else None

    def put_bool(self, ptr, idx, val):
        vt = self.vtable(ptr)
        fn = ctypes.WINFUNCTYPE(ctypes.c_long, ctypes.c_void_p, ctypes.c_short)(vt[idx])
        return fn(ptr, -1 if val else 0)

    def get_ptr(self, ptr, idx):
        vt = self.vtable(ptr)
        fn = ctypes.WINFUNCTYPE(ctypes.c_long, ctypes.c_void_p, ctypes.POINTER(ctypes.c_void_p))(vt[idx])
        out = ctypes.c_void_p()
        hr = fn(ptr, ctypes.byref(out))
        return out.value if hr == 0 else None

    def put_ptr(self, ptr, idx, obj_ptr):
        vt = self.vtable(ptr)
        fn = ctypes.WINFUNCTYPE(ctypes.c_long, ctypes.c_void_p, ctypes.c_void_p)(vt[idx])
        return fn(ptr, obj_ptr)

    def call_void(self, ptr, idx):
        vt = self.vtable(ptr)
        fn = ctypes.WINFUNCTYPE(ctypes.c_long, ctypes.c_void_p)(vt[idx])
        return fn(ptr)

    def get_approt_apps(self):
        clsid_approt = self.make_guid("{A36B8D43-4416-4F36-8A77-ABF1012DFC72}")
        iid_approt = self.make_guid("{FABC30F9-D273-11D2-9F36-00C04F6BC61A}")
        p_approt = ctypes.c_void_p()
        hr = self.ole32.CoCreateInstance(
            ctypes.byref(clsid_approt), None, 4, ctypes.byref(iid_approt), ctypes.byref(p_approt)
        )
        if hr != 0 or not p_approt.value:
            raise RuntimeError("Failed to create AppROT (HR=0x{:08X})".format(hr & 0xFFFFFFFF))

        cnt = self.get_long(p_approt.value, 5) or 0
        vt_rot = self.vtable(p_approt.value)
        get_Item = ctypes.WINFUNCTYPE(
            ctypes.c_long, ctypes.c_void_p, ctypes.c_long, ctypes.POINTER(ctypes.c_void_p)
        )(vt_rot[6])

        apps = []
        for i in range(cnt):
            p_app = ctypes.c_void_p()
            hr_i = get_Item(p_approt.value, i, ctypes.byref(p_app))
            if hr_i == 0 and p_app.value:
                apps.append(p_app.value)
        return apps

    def connect(self, instance_index=0):
        apps = self.get_approt_apps()
        if not apps:
            raise RuntimeError("No running ArcMap instance found. Please open ArcMap first.")
        if instance_index >= len(apps):
            raise RuntimeError("Instance index {} out of range (found {} instances).".format(instance_index, len(apps)))

        p_app = apps[instance_index]
        app_ptr = self.qi(p_app, "{8E52B9A5-307B-11D2-94C9-080009EEBECB}")  # IApplication
        obj_factory = self.qi(p_app, "{60A1409B-9B67-431B-B428-E2C17BE36E9A}")  # IObjectFactory
        doc_ptr = self.get_ptr(app_ptr, 8)
        idoc = self.qi(doc_ptr, "{3E927177-307A-11D2-94C9-080009EEBECB}")  # IDocument
        imxd = self.qi(doc_ptr, "{0522A5F1-487C-11D0-98BD-00805F7CED21}")  # IMxDocument
        fmap = self.get_ptr(imxd, 9)
        imap = self.qi(fmap, "{E6BDAA75-4D35-11D0-98BE-00805F7CED21}")  # IMap
        iactiveview = self.qi(fmap, "{DD94D76B-836D-11D0-87EC-080009EC732A}")  # IActiveView

        return {
            "p_app": p_app,
            "app_ptr": app_ptr,
            "obj_factory": obj_factory,
            "idoc": idoc,
            "imxd": imxd,
            "imap": imap,
            "iactiveview": iactiveview,
            "instance_count": len(apps),
        }

    def create_in_arcmap(self, obj_factory, clsid_or_progid):
        vt_of = self.vtable(obj_factory)
        Create = ctypes.WINFUNCTYPE(
            ctypes.c_long, ctypes.c_void_p, VARIANT, ctypes.POINTER(ctypes.c_void_p)
        )(vt_of[3])
        v = VARIANT()
        v.vt = 8  # VT_BSTR
        v.bstrVal = self.oleaut32.SysAllocString(to_unicode(clsid_or_progid))
        out = ctypes.c_void_p()
        hr = Create(obj_factory, v, ctypes.byref(out))
        self.oleaut32.SysFreeString(v.bstrVal)
        if hr != 0 or not out.value:
            raise RuntimeError("IObjectFactory.Create failed for {} (HR=0x{:08X})".format(clsid_or_progid, hr & 0xFFFFFFFF))
        return out.value

    def refresh(self, ctx):
        self.call_void(ctx["imxd"], 16)  # IMxDocument::UpdateContents
        self.call_void(ctx["iactiveview"], 35)  # IActiveView::ContentsChanged
        self.call_void(ctx["iactiveview"], 31)  # IActiveView::Refresh

    def iter_layers(self, ctx):
        imap = ctx["imap"]
        lcnt = self.get_long(imap, 8) or 0
        vt_map = self.vtable(imap)
        get_Layer = ctypes.WINFUNCTYPE(
            ctypes.c_long, ctypes.c_void_p, ctypes.c_long, ctypes.POINTER(ctypes.c_void_p)
        )(vt_map[9])
        layers = []
        for j in range(lcnt):
            p_lyr = ctypes.c_void_p()
            hr = get_Layer(imap, j, ctypes.byref(p_lyr))
            if hr == 0 and p_lyr.value:
                ilyr = self.qi(p_lyr.value, "{34C20002-4D3C-11D0-92D8-00805F7C28B0}")  # ILayer
                name = self.get_bstr(ilyr, 3) if ilyr else None
                vis = self.get_bool(ilyr, 11) if ilyr else None
                layers.append((j, p_lyr.value, ilyr, name, vis))
        return layers


# =============================================================================
# PART 2: Command Handlers
# =============================================================================
def handle_ping(params):
    ao = ArcObjectsBridge()
    apps = ao.get_approt_apps()
    instances = []
    for idx, p_app in enumerate(apps):
        app_ptr = ao.qi(p_app, "{8E52B9A5-307B-11D2-94C9-080009EEBECB}")
        doc_ptr = ao.get_ptr(app_ptr, 8)
        idoc = ao.qi(doc_ptr, "{3E927177-307A-11D2-94C9-080009EEBECB}")
        imxd = ao.qi(doc_ptr, "{0522A5F1-487C-11D0-98BD-00805F7CED21}")
        fmap = ao.get_ptr(imxd, 9) if imxd else None
        imap = ao.qi(fmap, "{E6BDAA75-4D35-11D0-98BE-00805F7CED21}") if fmap else None
        instances.append({
            "index": idx,
            "app_name": ao.get_bstr(app_ptr, 7),
            "caption": ao.get_bstr(app_ptr, 32),
            "doc_title": ao.get_bstr(idoc, 8) if idoc else None,
            "active_data_frame": ao.get_bstr(imap, 3) if imap else None,
            "layer_count": ao.get_long(imap, 8) if imap else 0,
        })
    return {
        "connected": len(instances) > 0,
        "instance_count": len(instances),
        "instances": instances,
    }


def handle_list_layers(params):
    ao = ArcObjectsBridge()
    ctx = ao.connect(params.get("instance_index", 0))
    items = []
    for j, _p, _ilyr, name, vis in ao.iter_layers(ctx):
        items.append({"index": j, "name": name, "visible": vis})
    return {
        "doc_title": ao.get_bstr(ctx["idoc"], 8),
        "active_data_frame": ao.get_bstr(ctx["imap"], 3),
        "layer_count": len(items),
        "layers": items,
    }


def handle_add_raster_layer(params):
    file_path = to_unicode(params["file_path"])
    if not os.path.exists(file_path):
        raise ValueError("Raster file does not exist: {}".format(file_path))
    layer_name = to_unicode(params.get("layer_name") or os.path.basename(file_path))

    ao = ArcObjectsBridge()
    ctx = ao.connect(params.get("instance_index", 0))
    rlyr_obj = ao.create_in_arcmap(ctx["obj_factory"], "esriCarto.RasterLayer.1")
    irlyr = ao.qi(rlyr_obj, "{D02371C7-35F7-11D2-B1F2-00C04F8EDEFF}")  # IRasterLayer
    hr = ao.put_bstr(irlyr, 25, file_path)  # CreateFromFilePath
    if hr != 0:
        raise RuntimeError("IRasterLayer.CreateFromFilePath failed (HR=0x{:08X})".format(hr & 0xFFFFFFFF))
    ilyr = ao.qi(rlyr_obj, "{34C20002-4D3C-11D0-92D8-00805F7C28B0}")
    ao.put_bstr(ilyr, 4, layer_name)
    ao.put_ptr(ctx["imap"], 27, ilyr)  # IMap::AddLayer
    if params.get("zoom_to", False):
        ext = ao.get_ptr(ilyr, 6)
        if ext:
            ao.put_ptr(ctx["iactiveview"], 6, ext)
    ao.refresh(ctx)
    return {"added": True, "layer_name": layer_name, "file_path": file_path}


def handle_add_vector_layer(params):
    file_path = to_unicode(params["file_path"])
    layer_name = to_unicode(params.get("layer_name"))

    ao = ArcObjectsBridge()
    ctx = ao.connect(params.get("instance_index", 0))

    # Determine Shapefile vs FileGDB feature class
    lower_path = file_path.lower()
    if ".gdb" in lower_path:
        idx = lower_path.index(".gdb") + 4
        workspace_path = file_path[:idx]
        fc_name = file_path[idx:].lstrip("\\/")
        # Handle feature dataset inside gdb if present
        if "\\" in fc_name or "/" in fc_name:
            fc_name = fc_name.replace("/", "\\").split("\\")[-1]
        wf_progid = "esriDataSourcesGDB.FileGDBWorkspaceFactory.1"
        if not layer_name:
            layer_name = fc_name
    elif lower_path.endswith(".shp"):
        if not os.path.exists(file_path):
            raise ValueError("Shapefile does not exist: {}".format(file_path))
        workspace_path = os.path.dirname(file_path)
        fc_name = os.path.basename(file_path)
        wf_progid = "esriDataSourcesFile.ShapefileWorkspaceFactory.1"
        if not layer_name:
            layer_name = os.path.splitext(fc_name)[0]
    else:
        raise ValueError("Unsupported vector path (use .shp or .gdb\\FeatureClass): {}".format(file_path))

    wf = ao.create_in_arcmap(ctx["obj_factory"], wf_progid)
    iwsf = ao.qi(wf, "{F173FC16-D63A-11D1-AA81-00C04FA33A15}")  # IWorkspaceFactory
    vt_wsf = ao.vtable(iwsf)
    OpenFromFile = ctypes.WINFUNCTYPE(
        ctypes.c_long, ctypes.c_void_p, ctypes.c_void_p, ctypes.c_long, ctypes.POINTER(ctypes.c_void_p)
    )(vt_wsf[4])
    bstr_ws = ao.oleaut32.SysAllocString(workspace_path)
    p_ws = ctypes.c_void_p()
    hr = OpenFromFile(iwsf, bstr_ws, 0, ctypes.byref(p_ws))
    ao.oleaut32.SysFreeString(bstr_ws)
    if hr != 0 or not p_ws.value:
        raise RuntimeError("Failed to open workspace {} (HR=0x{:08X})".format(workspace_path, hr & 0xFFFFFFFF))

    ifws = ao.qi(p_ws.value, "{D9CAB491-3F69-11D1-B095-0000F8780820}")  # IFeatureWorkspace
    vt_fws = ao.vtable(ifws)
    OpenFeatureClass = ctypes.WINFUNCTYPE(
        ctypes.c_long, ctypes.c_void_p, ctypes.c_void_p, ctypes.POINTER(ctypes.c_void_p)
    )(vt_fws[5])
    bstr_fc = ao.oleaut32.SysAllocString(fc_name)
    p_fc = ctypes.c_void_p()
    hr = OpenFeatureClass(ifws, bstr_fc, ctypes.byref(p_fc))
    ao.oleaut32.SysFreeString(bstr_fc)
    if hr != 0 or not p_fc.value:
        raise RuntimeError("Failed to open feature class {} (HR=0x{:08X})".format(fc_name, hr & 0xFFFFFFFF))

    flyr = ao.create_in_arcmap(ctx["obj_factory"], "esriCarto.FeatureLayer.1")
    iflyr = ao.qi(flyr, "{40A9E885-5533-11D0-98BE-00805F7CED21}")  # IFeatureLayer
    ao.put_ptr(iflyr, 22, p_fc.value)  # putref_FeatureClass
    ilyr = ao.qi(flyr, "{34C20002-4D3C-11D0-92D8-00805F7C28B0}")  # ILayer
    ao.put_bstr(ilyr, 4, layer_name)
    ao.put_ptr(ctx["imap"], 27, ilyr)  # IMap::AddLayer

    if params.get("zoom_to", False):
        ext = ao.get_ptr(ilyr, 6)
        if ext:
            ao.put_ptr(ctx["iactiveview"], 6, ext)
    ao.refresh(ctx)
    return {"added": True, "layer_name": layer_name, "file_path": file_path}


def handle_remove_layer(params):
    target = to_unicode(params["layer_name"])
    ao = ArcObjectsBridge()
    ctx = ao.connect(params.get("instance_index", 0))
    vt_map = ao.vtable(ctx["imap"])
    DeleteLayer = ctypes.WINFUNCTYPE(ctypes.c_long, ctypes.c_void_p, ctypes.c_void_p)(vt_map[29])
    removed = 0
    for _j, p_lyr, _ilyr, name, _vis in reversed(ao.iter_layers(ctx)):
        if name == target:
            DeleteLayer(ctx["imap"], p_lyr)
            removed += 1
    if removed > 0:
        ao.refresh(ctx)
    return {"removed_count": removed, "layer_name": target}


def handle_set_layer_visibility(params):
    target = to_unicode(params["layer_name"])
    visible = bool(params["visible"])
    ao = ArcObjectsBridge()
    ctx = ao.connect(params.get("instance_index", 0))
    updated = 0
    for _j, _p, ilyr, name, _vis in ao.iter_layers(ctx):
        if name == target:
            ao.put_bool(ilyr, 12, visible)  # ILayer::put_Visible
            updated += 1
    if updated > 0:
        ao.refresh(ctx)
    return {"updated_count": updated, "layer_name": target, "visible": visible}


def handle_zoom_to_layer(params):
    target = to_unicode(params["layer_name"])
    ao = ArcObjectsBridge()
    ctx = ao.connect(params.get("instance_index", 0))
    for _j, _p, ilyr, name, _vis in ao.iter_layers(ctx):
        if name == target:
            ext = ao.get_ptr(ilyr, 6)  # ILayer::get_AreaOfInterest
            if not ext:
                raise RuntimeError("Layer '{}' has no extent.".format(target))
            ao.put_ptr(ctx["iactiveview"], 6, ext)  # IActiveView::put_Extent
            ao.refresh(ctx)
            return {"zoomed": True, "layer_name": target}
    raise ValueError("Layer not found: {}".format(target))


def handle_set_spatial_reference(params):
    epsg = int(params["epsg_code"])
    ao = ArcObjectsBridge()
    ctx = ao.connect(params.get("instance_index", 0))
    sr_env = ao.create_in_arcmap(ctx["obj_factory"], "esriGeometry.SpatialReferenceEnvironment.1")
    isr_fac2 = ao.qi(sr_env, "{1F050200-DA7F-11D3-9F60-00C04F6BDD7F}")  # ISpatialReferenceFactory2
    vt_srf = ao.vtable(isr_fac2)
    CreateSR = ctypes.WINFUNCTYPE(
        ctypes.c_long, ctypes.c_void_p, ctypes.c_long, ctypes.POINTER(ctypes.c_void_p)
    )(vt_srf[23])
    p_sr = ctypes.c_void_p()
    hr = CreateSR(isr_fac2, epsg, ctypes.byref(p_sr))
    if hr != 0 or not p_sr.value:
        raise RuntimeError("CreateSpatialReference failed for EPSG:{} (HR=0x{:08X})".format(epsg, hr & 0xFFFFFFFF))
    ao.put_ptr(ctx["imap"], 18, p_sr.value)  # IMap::putref_SpatialReference
    ao.refresh(ctx)
    return {"epsg_code": epsg, "updated": True}


def handle_refresh_map(params):
    ao = ArcObjectsBridge()
    ctx = ao.connect(params.get("instance_index", 0))
    ao.refresh(ctx)
    return {"refreshed": True}


# =============================================================================
# PART 3: Lazy arcpy Handlers
# =============================================================================
def handle_describe_dataset(params):
    import arcpy
    ds = to_unicode(params["dataset_path"])
    if not arcpy.Exists(ds):
        raise ValueError("Dataset does not exist: {}".format(ds))
    desc = arcpy.Describe(ds)
    sr = getattr(desc, "spatialReference", None)
    ext = getattr(desc, "extent", None)
    info = {
        "name": getattr(desc, "name", None),
        "dataType": getattr(desc, "dataType", None),
        "catalogPath": getattr(desc, "catalogPath", None),
        "shapeType": getattr(desc, "shapeType", None),
        "spatialReference": {
            "name": sr.name if sr else None,
            "factoryCode": sr.factoryCode if sr else None,
            "type": sr.type if sr else None,
        } if sr else None,
        "extent": {
            "xmin": ext.XMin, "ymin": ext.YMin, "xmax": ext.XMax, "ymax": ext.YMax
        } if ext else None,
    }
    try:
        info["featureCount"] = int(arcpy.GetCount_management(ds).getOutput(0))
    except Exception:
        pass
    try:
        info["fields"] = [
            {"name": f.name, "type": f.type, "length": f.length}
            for f in arcpy.ListFields(ds)
        ]
    except Exception:
        pass
    return info


def handle_get_attribute_table(params):
    import arcpy
    ds = to_unicode(params["dataset_path"])
    if not arcpy.Exists(ds):
        raise ValueError("Dataset does not exist: {}".format(ds))
    fields = params.get("fields")
    if not fields:
        fields = [f.name for f in arcpy.ListFields(ds) if f.type not in ("Geometry", "Blob", "Raster")]
    where_clause = params.get("where_clause") or None
    limit = int(params.get("limit", 50))

    rows = []
    with arcpy.da.SearchCursor(ds, fields, where_clause=where_clause) as cursor:
        for i, row in enumerate(cursor):
            if i >= limit:
                break
            rows.append(dict(zip(fields, [to_unicode(v) if isinstance(v, str) else v for v in row])))
    return {"dataset": ds, "fields": fields, "row_count": len(rows), "rows": rows}


def handle_inspect_mxd(params):
    import arcpy
    mxd_path = to_unicode(params["mxd_path"])
    if not os.path.exists(mxd_path):
        raise ValueError("MXD file does not exist: {}".format(mxd_path))
    mxd = arcpy.mapping.MapDocument(mxd_path)
    dfs = []
    for df in arcpy.mapping.ListDataFrames(mxd):
        lyrs = []
        for lyr in arcpy.mapping.ListLayers(mxd, "", df):
            lyrs.append({
                "name": lyr.name,
                "visible": lyr.visible,
                "isBroken": lyr.isBroken,
                "dataSource": lyr.dataSource if lyr.supports("DATASOURCE") else None,
            })
        dfs.append({
            "name": df.name,
            "scale": df.scale,
            "spatialReference": df.spatialReference.name if df.spatialReference else None,
            "layers": lyrs,
        })
    del mxd
    return {"mxd_path": mxd_path, "data_frames": dfs}


def handle_export_mxd(params):
    import arcpy
    mxd_path = to_unicode(params["mxd_path"])
    out_path = to_unicode(params["output_path"])
    fmt = to_unicode(params.get("format", "png")).lower()
    dpi = int(params.get("dpi", 150))
    if not os.path.exists(mxd_path):
        raise ValueError("MXD file does not exist: {}".format(mxd_path))

    out_dir = os.path.dirname(out_path)
    if out_dir and not os.path.exists(out_dir):
        os.makedirs(out_dir)

    mxd = arcpy.mapping.MapDocument(mxd_path)
    if fmt == "pdf":
        arcpy.mapping.ExportToPDF(mxd, out_path, resolution=dpi)
    elif fmt in ("jpg", "jpeg"):
        arcpy.mapping.ExportToJPEG(mxd, out_path, resolution=dpi)
    else:
        arcpy.mapping.ExportToPNG(mxd, out_path, resolution=dpi)
    del mxd
    return {"exported": True, "output_path": out_path, "format": fmt, "dpi": dpi}


def handle_run_geoprocessing(params):
    import arcpy
    arcpy.env.overwriteOutput = bool(params.get("overwrite", True))
    tool_name = to_unicode(params["tool_name"])
    args = params.get("args", [])
    kwargs = params.get("kwargs", {})

    if not hasattr(arcpy, tool_name):
        raise ValueError("arcpy has no tool named '{}'".format(tool_name))
    fn = getattr(arcpy, tool_name)
    print("Menjalankan arcpy.%s ..." % tool_name)
    sys.stdout.flush()
    res = fn(*args, **kwargs)
    messages = arcpy.GetMessages()
    return {
        "tool": tool_name,
        "output": to_unicode(str(res)) if res is not None else None,
        "messages": to_unicode(messages),
    }


class _Tee(object):
    """Tangkap print() untuk hasil akhir, sekaligus teruskan langsung ke log job."""
    def __init__(self, buf, real):
        self.buf, self.real = buf, real

    def write(self, s):
        self.buf.write(s)
        try:
            if isinstance(s, unicode):
                s = s.encode("utf-8")
            self.real.write(s)
            self.real.flush()
        except Exception:
            pass

    def flush(self):
        try:
            self.real.flush()
        except Exception:
            pass


def handle_execute_arcpy(params):
    import StringIO
    import arcpy
    code = to_unicode(params["code"])
    buf_out = StringIO.StringIO()
    old_stdout = sys.stdout
    sys.stdout = _Tee(buf_out, old_stdout)
    ns = {"arcpy": arcpy, "os": os, "json": json}
    try:
        exec(code, ns)
    finally:
        sys.stdout = old_stdout
    return {
        "stdout": to_unicode(buf_out.getvalue()),
        "result": ns.get("result", None),
    }


HANDLERS = {
    "ping": handle_ping,
    "list_layers": handle_list_layers,
    "add_raster_layer": handle_add_raster_layer,
    "add_vector_layer": handle_add_vector_layer,
    "remove_layer": handle_remove_layer,
    "set_layer_visibility": handle_set_layer_visibility,
    "zoom_to_layer": handle_zoom_to_layer,
    "set_spatial_reference": handle_set_spatial_reference,
    "refresh_map": handle_refresh_map,
    "describe_dataset": handle_describe_dataset,
    "get_attribute_table": handle_get_attribute_table,
    "inspect_mxd": handle_inspect_mxd,
    "export_mxd": handle_export_mxd,
    "run_geoprocessing": handle_run_geoprocessing,
    "execute_arcpy": handle_execute_arcpy,
}


def main():
    try:
        raw = sys.stdin.read()
        req = json.loads(raw)
        action = req.get("action")
        params = req.get("params") or {}
        if action not in HANDLERS:
            raise ValueError("Unknown action: {}".format(action))
        data = HANDLERS[action](params)
        payload = {"ok": True, "data": data}
    except Exception as e:
        payload = {
            "ok": False,
            "error": to_unicode(str(e)),
            "traceback": to_unicode(traceback.format_exc()),
        }
    print(RESULT_MARKER + json.dumps(payload, ensure_ascii=False, default=str))


if __name__ == "__main__":
    main()
