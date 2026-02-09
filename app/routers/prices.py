from fastapi import APIRouter, HTTPException, Query

from app.core.response import ok
from app.services.price_compare_service import compare_prices_grid

router = APIRouter(prefix="/prices", tags=["prices"])


@router.get("/compare")
def compare_prices(
    codes: str = Query(..., description="Códigos separados por coma"),
    topn: int = Query(30, ge=1, le=200),
    daysback: int = Query(120, ge=1, le=3650),
    min_score: float = Query(55.0, ge=0, le=120),
):
    try:
        codigos = [c.strip() for c in codes.split(",") if c.strip()]
        if not codigos:
            raise HTTPException(status_code=400, detail="Debes enviar al menos un código")

        data = compare_prices_grid(codigos, topn=topn, daysback=daysback, min_score=min_score)
        return ok(data)
    except HTTPException:
        raise
    except Exception as e:
        raise HTTPException(status_code=500, detail=f"Error al comparar precios: {e}")
