from .conn import get_conn


def get_log_scrape():
    """
    Ejecuta el SP GetLogScrape y retorna los últimos 100 registros
    """
    conn = None
    try:
        conn = get_conn()
        cur = conn.cursor()
        cur.execute("EXEC dbo.GetLogScrape")

        cols = [c[0] for c in cur.description]
        return [dict(zip(cols, r)) for r in cur.fetchall()]
    finally:
        if conn:
            try:
                conn.close()
            except:
                pass


def get_items_log_scrape(run_id: str):
    """
    Ejecuta el SP GetItemsLogScrape y retorna los items de un scrape específico
    """
    conn = None
    try:
        conn = get_conn()
        cur = conn.cursor()
        cur.execute("EXEC dbo.GetItemsLogScrape ?", (run_id,))

        cols = [c[0] for c in cur.description]
        return [dict(zip(cols, r)) for r in cur.fetchall()]
    finally:
        if conn:
            try:
                conn.close()
            except:
                pass
