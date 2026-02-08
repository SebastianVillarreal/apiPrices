from fastapi import Body, FastAPI, Query, HTTPException
from pydantic import BaseModel
from db import get_candidates_precio_grid, get_candidates_precio_grid_csv, get_conn, get_log_scrape, get_items_log_scrape, get_log_ocr_folletos, get_detalle_log_ocr
from fastapi.middleware.cors import CORSMiddleware
import subprocess
import sys
from pathlib import Path
from fastapi import BackgroundTasks
import time
import os
import re
from rapidfuzz import fuzz
from collections import defaultdict
from datetime import datetime


app = FastAPI(title="Flyer Price API")

# CORS
origins = [
    "http://localhost:4200",   # Angular
    "http://localhost:3000",   # React
    "http://127.0.0.1:3000",
    "http://127.0.0.1:4200",
]

app.add_middleware(
    CORSMiddleware,
    allow_origins=origins,      # Orígenes permitidos
    allow_credentials=True,
    allow_methods=["*"],        # GET, POST, PUT, etc
    allow_headers=["*"],        # Headers personalizados
)



def normalize(s: str) -> str:
    s = (s or "").upper()
    s = s.replace("LTS", "L").replace("LITROS", "L")
    s = re.sub(r"[\r\n\t]+", " ", s)
    s = re.sub(r"[^\w\. ]+", " ", s)   # quita signos raros (deja . para 1.5)
    s = re.sub(r"\s+", " ", s).strip()
    return s

def extract_size(s: str):
    """
    Devuelve (qty, unit) normalizados si detecta algo tipo:
    1.5 L / 600 ML / 1 L / 2LT / etc.
    """
    s = normalize(s)

    # busca algo tipo "1.5 L", "600 ML", "1L", "600ML"
    m = re.search(r"(\d+(?:\.\d+)?)\s*(ML|L|LT|LTS|KG|G)\b", s)
    if not m:
        return None

    qty = m.group(1)
    unit = m.group(2).replace("LT", "L").replace("LTS", "L")
    return (qty, unit)

def score_pair(mi_desc: str, src_desc: str) -> float:
    a = normalize(mi_desc)
    b = normalize(src_desc)

    base = fuzz.token_set_ratio(a, b)  # 0..100

    # regla fuerte de tamaño
    sa = extract_size(a)
    sb = extract_size(b)
    if sa and sb:
        if sa == sb:
            base += 15  # gran bonus si coincide tamaño exacto
        else:
            base -= 25  # gran castigo si tamaño no coincide (evita 600ml)
    elif sa and not sb:
        base -= 8  # si tuyo trae tamaño y el otro no, desconfía un poco

    return float(base)




def pick_best_per_store(rows):
    """
    rows: lista dicts del SP para UN codigo
    retorna dict { tienda: best_match }
    """
    best = {}
    for r in rows:
        tienda = r["TiendaSource"]

        sc = score_pair(r["MiDescripcion"], r["SourceDescription"])

        # (opcional) ligera preferencia por scrape vs OCR
        if r.get("Canal") == "MERCO_SCRAPE":
            sc += 1.0
        elif r.get("Canal") == "FLYER_OCR":
            sc -= 0.5

        # CapturedAt puede venir string ISO
        cap = r["CapturedAt"]
        if isinstance(cap, str):
            cap_dt = datetime.fromisoformat(cap.replace("Z", ""))
        else:
            cap_dt = cap

        cur = best.get(tienda)
        if (cur is None) or ((sc, cap_dt) > (cur["score"], cur["_cap_dt"])):
            best[tienda] = {
                "price": float(r["SourcePrice"]) if r["SourcePrice"] is not None else None,
                "capturedAt": r["CapturedAt"],
                "desc": r["SourceDescription"],
                "score": round(sc, 2),
                "canal": r.get("Canal"),
                "sourceItemId": r.get("SourceItemId"),
                "_cap_dt": cap_dt
            }

    # limpia campo interno
    for v in best.values():
        v.pop("_cap_dt", None)

    return best

def build_grid(rows):
    """
    rows: lista dicts del SP para múltiples códigos
    retorna lista de grids por código
    """
    by_code = defaultdict(list)
    for r in rows:
        by_code[r["Codigo"]].append(r)

    out = []
    for codigo, items in by_code.items():
        base = items[0]
        stores = pick_best_per_store(items)

        out.append({
            "codigo": codigo,
            "miDescripcion": base["MiDescripcion"],
            "miPrecio": float(base["MiPrecio"]) if base["MiPrecio"] is not None else None,
            "stores": stores
        })

    return out





@app.get("/flyers/compare")
def compare_prices(
    q: str = Query(..., min_length=2),
    like: bool = True
):
    like = True
    try:
        conn = get_conn()
        cur = conn.cursor()
    except Exception as e:
        raise HTTPException(500, f"DB connect error: {e}")

    try:
        cur.execute(
            "EXEC dbo.FLY_GetUltimoPrecioPorSource ?, ?",
            (q, 1 if like else 0)
        )

        cols = [c[0] for c in cur.description]
        data = [dict(zip(cols, r)) for r in cur.fetchall()]

        if not data:
            return {
                "query": q,
                "columns": ["Descripcion articulo"],
                "rows": [{"Descripcion articulo": q}]
            }

        prices = {}

        for r in data:
            src = (r["Source"] or "").lower().strip()
            price = r["Price"]
            prices[src] = float(price) if price is not None else None

        # Order stores by cheapest price first, keeping missing prices at the end
        sources = sorted(
            prices.keys(),
            key=lambda s: (
                prices[s] is None,
                prices[s] if prices[s] is not None else float("inf"),
                s
            )
        )

        row = {"Descripcion articulo": q}

        for s in sources:
            row[s] = prices[s]

        return {
            "query": q,
            "columns": ["Descripcion articulo"] + sources,
            "rows": [row],
            "sources": len(sources)
        }

    except Exception as e:
        raise HTTPException(500, f"SQL error: {e}")

    finally:
        try:
            conn.close()
        except:
            pass

@app.post("/flyers/run-scraper")
def run_scraper(background_tasks: BackgroundTasks):

    script_path = Path(__file__).parent / "scripts" / "runner.py"

    if not script_path.exists():
        raise HTTPException(
            status_code=404,
            detail=f"No existe: {script_path}"
        )

    background_tasks.add_task(run_script, script_path)

    return {
        "status": "started",
        "script": str(script_path)
    }

def run_script(script_path: Path):

    python_exe = sys.executable  # usa el python del venv

    cmd = [
        python_exe,
        str(script_path)
    ]

    try:
        result = subprocess.run(
            cmd,
            capture_output=True,
            text=True,
            check=True
        )

        print("SCRAPER OK")
        print(result.stdout)

    except subprocess.CalledProcessError as e:

        print("SCRAPER ERROR")
        print(e.stdout)
        print(e.stderr)


@app.post("/flyers/run-scraper-sync")
def run_scraper_sync(url: str = Body(..., embed=True), timeout_seconds: int = 600):
    """
    Ejecuta scripts/runner.py y NO responde hasta que termina.
    Devuelve stdout/stderr y duración.
    """

    script_path = Path(__file__).parent / "scripts" / "runner.py"
    if not script_path.exists():
        raise HTTPException(status_code=404, detail=f"No existe: {script_path}")

    python_exe = sys.executable  # usa el python del .venv
    cmd = [python_exe, str(script_path)]

    # Configurar variable de entorno
    env = os.environ.copy()
    env["SCRAPE_URL"] = url
    print("Running scraper for URL:", env["SCRAPE_URL"])

    t0 = time.time()
    try:
        result = subprocess.run(
            cmd,
            capture_output=True,
            text=True,
            timeout=timeout_seconds,
            check=False,
            env=env
        )

    except subprocess.TimeoutExpired:
        raise HTTPException(status_code=504, detail=f"Timeout: excedió {timeout_seconds}s")

    elapsed_ms = int((time.time() - t0) * 1000)

    # Si quieres que un error del script sea HTTP 500:
    if result.returncode != 0:
        raise HTTPException(
            status_code=500,
            detail={
                "status": "error",
                "returncode": result.returncode,
                "elapsed_ms": elapsed_ms,
                "stdout": result.stdout[-8000:],  # recorta para no mandar MBs
                "stderr": result.stderr[-8000:],
            }
        )

    return {
        "status": "ok",
        "returncode": result.returncode,
        "elapsed_ms": elapsed_ms,
        "stdout": result.stdout[-8000:],  # recorta por seguridad
        "stderr": result.stderr[-8000:],
    }


@app.get("/scraper/logs")
def get_scraper_logs():
    """
    Obtiene los últimos 100 registros de logs del scraper
    """
    try:
        logs = get_log_scrape()
        return {
            "count": len(logs),
            "logs": logs
        }
    except Exception as e:
        raise HTTPException(status_code=500, detail=f"Error al obtener logs: {e}")


@app.get("/scraper/logs/{run_id}/items")
def get_scraper_log_items(run_id: str):
    """
    Obtiene los items de un scrape específico por RunId
    """
    try:
        items = get_items_log_scrape(run_id)
        return {
            "run_id": run_id,
            "count": len(items),
            "items": items
        }
    except Exception as e:
        raise HTTPException(status_code=500, detail=f"Error al obtener items: {e}")

class OCRRequest(BaseModel):
    pdf_path: str
    poppler_path: str
    debug_folder: str | None = None

@app.post("/run-ocr")
def run_ocr(req: OCRRequest):

    # Ruta absoluta al script dentro de /scripts
    base_dir = os.path.dirname(os.path.abspath(__file__))

    script_path = os.path.join(
        base_dir,
        "scripts",
        "run_ocr_then_llm.py"
    )

    # Validaciones
    if not os.path.exists(script_path):
        raise HTTPException(500, "Script no encontrado en /scripts")

    if not os.path.exists(req.pdf_path):
        raise HTTPException(400, "PDF no encontrado")

    python_exe = sys.executable  # Python del venv

    command = [
        python_exe,
        script_path,
        "--pdf", req.pdf_path,
        "--poppler", req.poppler_path
    ]

    if req.debug_folder:
        command += ["--debug-tiles", req.debug_folder]

    try:
        result = subprocess.run(
            command,
            capture_output=True,
            text=True,
            check=True
        )

        return {
            "status": "ok",
            "stdout": result.stdout,
            "stderr": result.stderr
        }

    except subprocess.CalledProcessError as e:
        return {
            "status": "error",
            "code": e.returncode,
            "stdout": e.stdout,
            "stderr": e.stderr
        }


@app.get("/flyers/logs")
def get_flyers_logs():
    """
    Obtiene los últimos 50 registros de flyerrun (OCR folletos)
    """
    try:
        logs = get_log_ocr_folletos()
        return {
            "count": len(logs),
            "logs": logs
        }
    except Exception as e:
        raise HTTPException(status_code=500, detail=f"Error al obtener logs de folletos: {e}")


@app.get("/flyers/logs/{id_log}/items")
def get_flyer_log_items(id_log: int):
    """
    Obtiene los items de un flyerrun específico por ID
    """
    try:
        items = get_detalle_log_ocr(id_log)
        return {
            "id_log": id_log,
            "count": len(items),
            "items": items
        }
    except Exception as e:
        raise HTTPException(status_code=500, detail=f"Error al obtener items del log: {e}")
    
from fastapi import HTTPException, Query

def get_candidates_precio_grid_csv(codes_csv: str, topn: int = 30, daysback: int = 120):
    conn = None
    try:
        conn = get_conn()
        cur = conn.cursor()
        cur.execute("EXEC dbo.FLY_GetCandidatesPrecioGrid_CSV ?, ?, ?", codes_csv, topn, daysback)

        cols = [c[0] for c in cur.description]
        return [dict(zip(cols, r)) for r in cur.fetchall()]
    finally:
        if conn:
            try: conn.close()
            except: pass


@app.get("/prices/compare")
def compare_prices(
    codes: str = Query(..., description="Códigos separados por coma"),
    topn: int = Query(30, ge=1, le=200),
    daysback: int = Query(120, ge=1, le=3650),
    min_score: float = Query(55.0, ge=0, le=120)
):
    try:
        codigos = [c.strip() for c in codes.split(",") if c.strip()]
        if not codigos:
            raise HTTPException(status_code=400, detail="Debes enviar al menos un código")

        codes_csv = ",".join(codigos)
        rows = get_candidates_precio_grid_csv(codes_csv, topn=topn, daysback=daysback)

        grid = build_grid(rows)

        # (opcional) filtra matches flojos
        for g in grid:
            g["stores"] = {
                tienda: info
                for tienda, info in g["stores"].items()
                if info["score"] >= min_score
            }

        return {
            "count_codes": len(codigos),
            "count_candidates": len(rows),
            "grid": grid
        }

    except Exception as e:
        raise HTTPException(status_code=500, detail=f"Error al comparar precios: {e}")

