import re
from collections import defaultdict
from datetime import datetime
from rapidfuzz import fuzz

from app.repos.prices_repo import get_candidates_precio_grid_csv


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
                "_cap_dt": cap_dt,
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

        out.append(
            {
                "codigo": codigo,
                "miDescripcion": base["MiDescripcion"],
                "miPrecio": float(base["MiPrecio"]) if base["MiPrecio"] is not None else None,
                "stores": stores,
            }
        )

    return out


def compare_prices_grid(codes: list[str], topn: int, daysback: int, min_score: float):
    codes_csv = ",".join(codes)
    rows = get_candidates_precio_grid_csv(codes_csv, topn=topn, daysback=daysback)
    grid = build_grid(rows)

    # (opcional) filtra matches flojos
    for g in grid:
        g["stores"] = {
            tienda: info for tienda, info in g["stores"].items() if info["score"] >= min_score
        }

    return {
        "count_codes": len(codes),
        "count_candidates": len(rows),
        "grid": grid,
    }
