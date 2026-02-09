from app.repos.conn import get_conn
from app.repos.flyers_repo import get_ultimo_precio_por_source
from app.repos.ocr_repo import get_detalle_log_ocr, get_log_ocr_folletos
from app.repos.prices_repo import get_candidates_precio_grid, get_candidates_precio_grid_csv
from app.repos.scraper_repo import get_items_log_scrape, get_log_scrape

__all__ = [
    "get_conn",
    "get_log_scrape",
    "get_items_log_scrape",
    "get_log_ocr_folletos",
    "get_detalle_log_ocr",
    "get_candidates_precio_grid",
    "get_candidates_precio_grid_csv",
    "get_ultimo_precio_por_source",
]
