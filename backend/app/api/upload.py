from fastapi import APIRouter, Depends, HTTPException, UploadFile, File, Form
from app.api import deps
import os
import shutil
import tempfile
import json
import zipfile
import geopandas as gpd

router = APIRouter()

import psycopg2
from psycopg2.extras import execute_values
from app.core.config import settings

router = APIRouter()

VALID_LAYERS = ["lands", "eshghalat", "points"]


def _inspect_zip(tmpdir: str):
    """Inspect a zipped shapefile package. Returns (shp_files, prj_files, dbf_files, shx_files)."""
    shp_files = sorted([f for f in os.listdir(tmpdir) if f.endswith('.shp')])
    shx_files = sorted([f for f in os.listdir(tmpdir) if f.endswith('.shx')])
    prj_files = sorted([f for f in os.listdir(tmpdir) if f.endswith('.prj')])
    dbf_files = sorted([f for f in os.listdir(tmpdir) if f.endswith('.dbf')])
    return shp_files, shx_files, prj_files, dbf_files


def _detect_layer_type(filename: str) -> str:
    """Auto-classify layer type by filename priority."""
    name = filename.lower()
    if 'land' in name:
        return 'lands'
    if 'eshghalat' in name or 'esh' in name or 'occupation' in name:
        return 'eshghalat'
    if 'point' in name:
        return 'points'
    return 'lands'


def _read_shapefile_gdf(shp_path: str):
    """Read a shapefile into a GeoDataFrame, handling missing/inferring CRS."""
    gdf = gpd.read_file(shp_path)
    if gdf.empty:
        raise HTTPException(status_code=400, detail="Shapefile contains no features")
    if gdf.crs is None:
        bounds = gdf.total_bounds
        gdf = gdf.set_crs(epsg=32636 if max(abs(bounds[2]), abs(bounds[3])) > 180 else 4326)
    return gdf


@router.post("/validate")
async def upload_validate(
    file: UploadFile = File(...),
    current_user = Depends(deps.get_current_user)
):
    """Validate an uploaded zipped shapefile package: detect CRS, layers, counts, preview."""
    if not file.filename or not file.filename.endswith('.zip'):
        raise HTTPException(status_code=400, detail="Must be a .zip file containing shapefiles")

    with tempfile.TemporaryDirectory() as tmpdir:
        zip_path = os.path.join(tmpdir, "upload.zip")
        with open(zip_path, "wb") as buffer:
            shutil.copyfileobj(file.file, buffer)

        size_mb = os.path.getsize(zip_path) / (1024 * 1024)
        if size_mb > 100:
            raise HTTPException(status_code=413, detail=f"ZIP too large ({size_mb:.1f} MB, max 100 MB)")

        try:
            with zipfile.ZipFile(zip_path, 'r') as zip_ref:
                zip_ref.extractall(tmpdir)
        except (zipfile.BadZipFile, Exception):
            raise HTTPException(status_code=400, detail="Invalid zip file")

        shp_files, shx_files, prj_files, dbf_files = _inspect_zip(tmpdir)
        if not shp_files:
            return {"valid": False, "files": [], "detected_crs": None, "detected_layers": [], "errors": ["No .shp file found in zip"]}

        # Check for missing .shx sidecars
        errors = []
        for shp in shp_files:
            base = shp[:-4]
            if f"{base}.shx" not in shx_files:
                errors.append(f"Missing .shx sidecar for {shp}")

        detected_layers = []
        detected_crs = None
        for shp in shp_files:
            base = shp[:-4]
            shp_path = os.path.join(tmpdir, shp)

            # Detect PRJ: use this layer's .prj, or inherit from another .prj in the package (Bug 2 fix)
            prj_path = os.path.join(tmpdir, f"{base}.prj")
            if not os.path.exists(prj_path) and prj_files:
                prj_path = os.path.join(tmpdir, prj_files[0])

            try:
                gdf = _read_shapefile_gdf(shp_path)
            except HTTPException:
                raise
            except Exception as e:
                raise HTTPException(status_code=400, detail=f"Error reading {shp}: {str(e)}")

            crs_str = str(gdf.crs) if gdf.crs else "unknown"
            if detected_crs is None:
                detected_crs = crs_str

            layer_type = _detect_layer_type(shp)
            preview = json.loads(gdf.to_crs(epsg=4326).to_json())

            detected_layers.append({
                "filename": shp,
                "suggested_type": layer_type,
                "feature_count": len(gdf),
                "has_prj": os.path.exists(prj_path),
                "preview_geojson": preview,
            })

        return {
            "valid": len(errors) == 0,
            "files": shp_files,
            "detected_crs": detected_crs,
            "detected_layers": detected_layers,
            "errors": errors,
        }


@router.post("/commit")
async def upload_commit(
    file: UploadFile | None = File(None),
    layer: str = Form(None),
    layer_assignments: str = Form(None),
    current_user = Depends(deps.get_current_user)
):
    """Commit validated shapefile features to PostGIS with normalization, area calc, and audit log."""
    # RBAC: only admin or editor can commit (checked before any validation so
    # viewers receive 403 even when the request is malformed).
    if current_user.role not in ("admin", "editor"):
        raise HTTPException(status_code=403, detail="Viewer role cannot upload or commit data")

    if not file or not file.filename or not file.filename.endswith('.zip'):
        raise HTTPException(status_code=400, detail="Must be a .zip file containing shapefiles")

    # Parse layer assignments
    assignments = []
    if layer_assignments:
        try:
            assignments = json.loads(layer_assignments)
        except json.JSONDecodeError:
            raise HTTPException(status_code=400, detail="Invalid layer_assignments JSON")
    elif layer:
        assignments = [{"filename": file.filename, "suggested_type": layer, "target_layer": layer}]

    if not assignments:
        raise HTTPException(status_code=400, detail="No layers to commit")

    with tempfile.TemporaryDirectory() as tmpdir:
        zip_path = os.path.join(tmpdir, "upload.zip")
        with open(zip_path, "wb") as buffer:
            shutil.copyfileobj(file.file, buffer)

        try:
            with zipfile.ZipFile(zip_path, 'r') as zip_ref:
                zip_ref.extractall(tmpdir)
        except (zipfile.BadZipFile, Exception):
            raise HTTPException(status_code=400, detail="Invalid zip file")

        shp_files, shx_files, prj_files, dbf_files = _inspect_zip(tmpdir)
        if not shp_files:
            raise HTTPException(status_code=400, detail="No .shp file found in zip")

        imported_counts = {"lands": 0, "eshghalat": 0, "points": 0}

        conn = psycopg2.connect(
            host=settings.POSTGRES_SERVER,
            port=settings.POSTGRES_PORT,
            user=settings.POSTGRES_USER,
            password=settings.POSTGRES_PASSWORD,
            dbname=settings.POSTGRES_DB,
        )
        conn.autocommit = False
        try:
            for shp in shp_files:
                base = shp[:-4]
                shp_path = os.path.join(tmpdir, shp)

                # Determine target layer from assignments
                target = None
                for a in assignments:
                    if a.get("filename") == shp or a.get("filename") == base:
                        target = a.get("target_layer") or a.get("suggested_type")
                        break
                if target is None:
                    target = _detect_layer_type(shp)
                if target not in VALID_LAYERS:
                    target = "lands"

                gdf = _read_shapefile_gdf(shp_path)

                records = []
                for _, row in gdf.iterrows():
                    records.append((
                        str(row.get("Req_Number", "")).strip() if row.get("Req_Number") is not None else None,
                        str(row.get("Owner_Name", "")).strip() if row.get("Owner_Name") is not None else None,
                        str(row.get("Layer_Type", target)).strip() if row.get("Layer_Type") is not None else target,
                        row.geometry.wkt,
                    ))

                if target in ("lands", "eshghalat"):
                    insert_sql = f"""
                        INSERT INTO {target} ("Req_Number", "Owner_Name", "Layer_Type", "Area_SQM", "Area_Feddan", "X", "Y", "geometry")
                        SELECT v.req_number, v.owner_name, v.layer_type,
                               ROUND(ST_Area(g.geom)::numeric, 2),
                               ROUND((ST_Area(g.geom) / {settings.FEDDAN_CONSTANT})::numeric, 4),
                               ST_X(ST_PointOnSurface(g.geom)),
                               ST_Y(ST_PointOnSurface(g.geom)),
                               g.geom
                        FROM (VALUES %s) AS v(req_number, owner_name, layer_type, wkt)
                        CROSS JOIN LATERAL (
                            SELECT ST_Multi(ST_CollectionExtract(ST_MakeValid(ST_Force2D(ST_GeomFromText(v.wkt, 32636))), 3)) AS geom
                        ) g;
                    """
                else:
                    insert_sql = f"""
                        INSERT INTO {target} ("Req_Number", "Owner_Name", "Layer_Type", "X", "Y", "geometry")
                        SELECT v.req_number, v.owner_name, v.layer_type,
                               ST_X(g.geom), ST_Y(g.geom), g.geom
                        FROM (VALUES %s) AS v(req_number, owner_name, layer_type, wkt)
                        CROSS JOIN LATERAL (
                            SELECT ST_Force2D(ST_GeomFromText(v.wkt, 32636)) AS geom
                        ) g;
                    """

                with conn.cursor() as cur:
                    execute_values(cur, insert_sql, records, template="(%s, %s, %s, %s)")
                imported_counts[target] += len(records)

            # Audit log entry
            audit_user_id = getattr(current_user, "id", None)
            audit_username = getattr(current_user, "username", "system")
            with conn.cursor() as cur:
                cur.execute(
                    "INSERT INTO audit_trail (table_name, record_id, action, old_values, new_values, user_id, username, created_at, timestamp) "
                    "VALUES (%s, NULL, 'UPLOAD_COMMIT', NULL, %s, %s, %s, NOW(), NOW())",
                    ("upload", json.dumps(imported_counts, ensure_ascii=False), audit_user_id, audit_username),
                )
            conn.commit()
        except Exception:
            conn.rollback()
            raise
        finally:
            conn.close()

    return {
        "success": True,
        "imported_counts": imported_counts,
        "audit_id": None,
    }


@router.post("/process")
async def process_shapefile(
    file: UploadFile = File(...),
    layer_name: str = Form(...),
    current_user = Depends(deps.get_current_user)
):
    """Preview-only upload: parse a zipped shapefile and return it as GeoJSON
    for map display. Nothing is written to any database."""
    if not file.filename or not file.filename.endswith('.zip'):
        raise HTTPException(status_code=400, detail="Must be a .zip file containing a shapefile")

    if layer_name not in ['land', 'eshghalat', 'point']:
        raise HTTPException(status_code=400, detail="Invalid layer name")

    with tempfile.TemporaryDirectory() as tmpdir:
        zip_path = os.path.join(tmpdir, "upload.zip")
        with open(zip_path, "wb") as buffer:
            shutil.copyfileobj(file.file, buffer)

        size_mb = os.path.getsize(zip_path) / (1024 * 1024)
        if size_mb > 100:
            raise HTTPException(status_code=413, detail=f"ZIP too large ({size_mb:.1f} MB, max 100 MB)")

        try:
            with zipfile.ZipFile(zip_path, 'r') as zip_ref:
                zip_ref.extractall(tmpdir)
        except zipfile.BadZipFile:
            raise HTTPException(status_code=400, detail="Invalid zip file")

        shp_files = [f for f in os.listdir(tmpdir) if f.endswith('.shp')]
        if not shp_files:
            raise HTTPException(status_code=400, detail="No .shp file found in zip")

        shp_path = os.path.join(tmpdir, shp_files[0])

        try:
            gdf = gpd.read_file(shp_path)
            if gdf.empty:
                raise HTTPException(status_code=400, detail="Shapefile contains no features")
            if gdf.crs is None:
                bounds = gdf.total_bounds
                gdf = gdf.set_crs(epsg=32636 if max(abs(bounds[2]), abs(bounds[3])) > 180 else 4326)
            gdf_4326 = gdf.to_crs(epsg=4326)

            features = json.loads(gdf_4326.to_json())
            count = len(features.get("features", []))

            return {
                "message": f"Loaded {count} features for viewing (not saved to database)",
                "count": count,
                "geojson": features
            }

        except HTTPException:
            raise
        except Exception as e:
            raise HTTPException(status_code=500, detail=f"Error processing shapefile: {str(e)}")
