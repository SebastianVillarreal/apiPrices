from .conn import get_conn


def get_ultimo_precio_por_source(q: str, like: bool):
    conn = None
    try:
        conn = get_conn()
        cur = conn.cursor()
        cur.execute("EXEC dbo.FLY_GetUltimoPrecioPorSource ?, ?", (q, 1 if like else 0))

        cols = [c[0] for c in cur.description]
        return [dict(zip(cols, r)) for r in cur.fetchall()]
    finally:
        if conn:
            try:
                conn.close()
            except:
                pass
