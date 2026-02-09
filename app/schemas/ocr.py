from pydantic import BaseModel


class OCRRequest(BaseModel):
    pdf_path: str
    poppler_path: str
    debug_folder: str | None = None
