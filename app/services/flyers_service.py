from app.repos.flyers_repo import get_ultimo_precio_por_source


def compare_flyers(q: str, like: bool):
    data = get_ultimo_precio_por_source(q, like)
    if not data:
        return {
            "query": q,
            "columns": ["Descripcion articulo"],
            "rows": [{"Descripcion articulo": q}],
            "sources": 0,
        }

    prices = {}
    for r in data:
        src = (r["Source"] or "").lower().strip()
        price = r["Price"]
        prices[src] = float(price) if price is not None else None

    sources = sorted(
        prices.keys(),
        key=lambda s: (prices[s] is None, prices[s] if prices[s] is not None else float("inf"), s),
    )

    row = {"Descripcion articulo": q}
    for s in sources:
        row[s] = prices[s]

    return {
        "query": q,
        "columns": ["Descripcion articulo"] + sources,
        "rows": [row],
        "sources": len(sources),
    }
