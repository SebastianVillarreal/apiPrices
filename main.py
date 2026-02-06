from fastapi import Body, FastAPI, Query, HTTPException
from pydantic import BaseModel
from db import get_conn, get_log_scrape, get_items_log_scrape, get_log_ocr_folletos, get_detalle_log_ocr
from fastapi.middleware.cors import CORSMiddleware
import subprocess
import sys
from pathlib import Path
from fastapi import BackgroundTasks
import time
import os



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

        sources = sorted(prices.keys())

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