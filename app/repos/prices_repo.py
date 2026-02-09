from .conn import get_conn


def get_candidates_precio_grid(codigos: list[str]):
    """
    Ejecuta FLY_GetCandidatesPrecioGrid usando tabla temporal
    """
    conn = None
    try:
        conn = get_conn()
        cur = conn.cursor()

        # 1. Crear tabla temporal
        cur.execute(
            """
            CREATE TABLE #Codigos (
                Codigo VARCHAR(55) PRIMARY KEY
            )
            """
        )

        # 2. Insertar códigos
        for c in codigos:
            cur.execute("INSERT INTO #Codigos (Codigo) VALUES (?)", c.strip())

        # 3. Ejecutar SP
        cur.execute(
            """
            EXEC dbo.FLY_GetCandidatesPrecioGrid
                @Codigos = #Codigos,
                @TopN = 30,
                @DaysBack = 120
            """
        )

        # 4. Leer resultados
        cols = [c[0] for c in cur.description]
        return [dict(zip(cols, r)) for r in cur.fetchall()]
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
        cur.execute("EXEC dbo.FLY_GetCandidatesPrecioGrid_CSV ?, ?, ?", codes_csv, topn, daysback)

        cols = [c[0] for c in cur.description]
        return [dict(zip(cols, r)) for r in cur.fetchall()]
    finally:
        if conn:
            try:
                conn.close()
            except:
                pass
