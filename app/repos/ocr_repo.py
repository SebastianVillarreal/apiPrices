from .conn import get_conn


def get_log_ocr_folletos():
    """
    Ejecuta el SP GetLogOcrFolletos y retorna los últimos 50 registros de flyerrun
    """
    conn = None
    try:
        conn = get_conn()
        cur = conn.cursor()
        cur.execute("EXEC dbo.GetLogOcrFolletos")

        cols = [c[0] for c in cur.description]
        return [dict(zip(cols, r)) for r in cur.fetchall()]
    finally:
        if conn:
            try:
                conn.close()
            except:
                pass


def get_detalle_log_ocr(id_log: int):
    """
    Ejecuta el SP GetDetalleLogOcr y retorna los items de un flyerrun específico
    """
    conn = None
    try:
        conn = get_conn()
        cur = conn.cursor()
        cur.execute("EXEC dbo.GetDetalleLogOcr ?", (id_log,))

        cols = [c[0] for c in cur.description]
        return [dict(zip(cols, r)) for r in cur.fetchall()]
    finally:
        if conn:
            try:
                conn.close()
            except:
                pass
