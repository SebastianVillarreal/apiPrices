import os
import pyodbc


def get_conn():
    conn_str = os.getenv("SQLSERVER_CONN_STR")

    if not conn_str:
        raise RuntimeError("No existe la variable SQLSERVER_CONN_STR")

    return pyodbc.connect(conn_str, timeout=5)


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
        data = [dict(zip(cols, r)) for r in cur.fetchall()]
        
        return data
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
        data = [dict(zip(cols, r)) for r in cur.fetchall()]
        
        return data
    finally:
        if conn:
            try:
                conn.close()
            except:
                pass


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
        data = [dict(zip(cols, r)) for r in cur.fetchall()]
        
        return data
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
        data = [dict(zip(cols, r)) for r in cur.fetchall()]
        
        return data
    finally:
        if conn:
            try:
                conn.close()
            except:
                pass
