from fastapi import APIRouter, HTTPException

from app.core.response import ok
from app.repos.scraper_repo import get_items_log_scrape, get_log_scrape

router = APIRouter(prefix="/scraper", tags=["scraper"])


@router.get("/logs")
def get_scraper_logs():
    try:
        logs = get_log_scrape()
        return ok({"count": len(logs), "logs": logs})
    except Exception as e:
        raise HTTPException(status_code=500, detail=f"Error al obtener logs: {e}")


@router.get("/logs/{run_id}/items")
def get_scraper_log_items(run_id: str):
    try:
        items = get_items_log_scrape(run_id)
        return ok({"run_id": run_id, "count": len(items), "items": items})
    except Exception as e:
        raise HTTPException(status_code=500, detail=f"Error al obtener items: {e}")
