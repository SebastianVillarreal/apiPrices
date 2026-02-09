from pathlib import Path
import subprocess

from fastapi import APIRouter, BackgroundTasks, Body, HTTPException, Query

from app.core.response import ok
from app.repos.ocr_repo import get_detalle_log_ocr, get_log_ocr_folletos
from app.services.flyers_service import compare_flyers
from app.services.scraper_service import run_script, run_script_sync

router = APIRouter(prefix="/flyers", tags=["flyers"])


@router.get("/compare")
def compare_prices(q: str = Query(..., min_length=2), like: bool = True):
    like = True
    data = compare_flyers(q, like)
    return ok(data)


@router.post("/run-scraper")
def run_scraper(background_tasks: BackgroundTasks):
    script_path = Path(__file__).resolve().parents[2] / "scripts" / "runner.py"
    if not script_path.exists():
        raise HTTPException(status_code=404, detail=f"No existe: {script_path}")

    def _task():
        try:
            result = run_script(script_path)
            print("SCRAPER OK")
            print(result.stdout)
        except Exception as e:
            print("SCRAPER ERROR")
            if hasattr(e, "stdout"):
                print(e.stdout)
            if hasattr(e, "stderr"):
                print(e.stderr)
            raise

    background_tasks.add_task(_task)
    return ok({"script": str(script_path)})


@router.post("/run-scraper-sync")
def run_scraper_sync(url: str = Body(..., embed=True), timeout_seconds: int = 600):
    """
    Ejecuta scripts/runner.py y NO responde hasta que termina.
    Devuelve stdout/stderr y duración.
    """
    script_path = Path(__file__).resolve().parents[2] / "scripts" / "runner.py"
    if not script_path.exists():
        raise HTTPException(status_code=404, detail=f"No existe: {script_path}")

    try:
        result, elapsed_ms = run_script_sync(script_path, url, timeout_seconds)
    except subprocess.TimeoutExpired:
        raise HTTPException(status_code=504, detail=f"Timeout: excedió {timeout_seconds}s")

    if result.returncode != 0:
        raise HTTPException(
            status_code=500,
            detail={
                "status": "error",
                "returncode": result.returncode,
                "elapsed_ms": elapsed_ms,
                "stdout": result.stdout[-8000:],
                "stderr": result.stderr[-8000:],
            },
        )

    return ok(
        {
            "returncode": result.returncode,
            "elapsed_ms": elapsed_ms,
            "stdout": result.stdout[-8000:],
            "stderr": result.stderr[-8000:],
        }
    )


@router.get("/logs")
def get_flyers_logs():
    try:
        logs = get_log_ocr_folletos()
        return ok({"count": len(logs), "logs": logs})
    except Exception as e:
        raise HTTPException(status_code=500, detail=f"Error al obtener logs de folletos: {e}")


@router.get("/logs/{id_log}/items")
def get_flyer_log_items(id_log: int):
    try:
        items = get_detalle_log_ocr(id_log)
        return ok({"id_log": id_log, "count": len(items), "items": items})
    except Exception as e:
        raise HTTPException(status_code=500, detail=f"Error al obtener items del log: {e}")
