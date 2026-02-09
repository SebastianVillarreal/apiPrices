from fastapi import APIRouter, HTTPException

from app.core.response import ok
from app.schemas.ocr import OCRRequest
from app.services.ocr_service import run_ocr_script

router = APIRouter(tags=["ocr"])


@router.post("/run-ocr")
def run_ocr(req: OCRRequest):
    try:
        result = run_ocr_script(req.pdf_path, req.poppler_path, req.debug_folder)
        return ok({"stdout": result.stdout, "stderr": result.stderr})
    except FileNotFoundError as e:
        raise HTTPException(status_code=400, detail=str(e))
    except Exception as e:
        if hasattr(e, "returncode"):
            raise HTTPException(
                status_code=500,
                detail={
                    "returncode": e.returncode,
                    "stdout": getattr(e, "stdout", ""),
                    "stderr": getattr(e, "stderr", ""),
                },
            )
        raise HTTPException(status_code=500, detail=str(e))
