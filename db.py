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

def get_candidates_precio_grid(codigos: list[str]):
    """
    Ejecuta FLY_GetCandidatesPrecioGrid usando tabla temporal
    """
    conn = None

    try:
        conn = get_conn()
        cur = conn.cursor()

        # 1. Crear tabla temporal
        cur.execute("""
            CREATE TABLE #Codigos (
                Codigo VARCHAR(55) PRIMARY KEY
            )
        """)

        # 2. Insertar códigos
        for c in codigos:
            cur.execute(
                "INSERT INTO #Codigos (Codigo) VALUES (?)",
                c.strip()
            )

        # 3. Ejecutar SP
        cur.execute("""
            EXEC dbo.FLY_GetCandidatesPrecioGrid
                @Codigos = #Codigos,
                @TopN = 30,
                @DaysBack = 120
        """)

        # 4. Leer resultados
        cols = [c[0] for c in cur.description]
        data = [dict(zip(cols, r)) for r in cur.fetchall()]

        return data

    finally:
        if conn:
            try:
                conn.close()
            except:
                pass

def get_candidates_precio_grid_csv(codes_csv: str, topn: int = 30, daysback: int = 120):
    conn = None
    try:
        conn = get_conn()
        cur = conn.cursor()

        cur.execute(
            "EXEC dbo.FLY_GetCandidatesPrecioGrid_CSV ?, ?, ?",
            codes_csv, topn, daysback
        )

        cols = [c[0] for c in cur.description]
        data = [dict(zip(cols, r)) for r in cur.fetchall()]
        return data

    finally:
        if conn:
            try:
                conn.close()
            except:
                pass
