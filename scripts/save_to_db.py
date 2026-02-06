import json
import os
import pyodbc
from datetime import datetime, timezone

def save_struct_to_sqlserver(struct_path: str,  file_name: str | None = None):
    with open(struct_path, "r", encoding="utf-8") as f:
        data = json.load(f)

    if not data:
        print("JSON vacío, nada que guardar.")
        return

    # asumimos que source viene por tile; si mezclas sources en el mismo json,
    # puedes crear un Run por source (te dejo eso abajo como variante)
    source = (data[0].get("source") or "").strip() or "unknown"
    captured_at = datetime.now(timezone.utc).replace(microsecond=0)
    server = os.getenv("SQLSERVER_HOST", "localhost\\MSSQLSERVER01")
    database = os.getenv("SQLSERVER_DB", "OCR_PRECIOS")
    conn_str = (
        "DRIVER={ODBC Driver 18 for SQL Server};"
        f"SERVER={server};"
        f"DATABASE={database};"
        "Trusted_Connection=yes;"
        "TrustServerCertificate=yes;"
    )
    conn = pyodbc.connect(conn_str)
    conn.autocommit = False

    try:
        cur = conn.cursor()

        # 1) Insertar cabecera
        cur.execute("""
            INSERT INTO dbo.FlyerRun (Source, CapturedAt, FileName)
            OUTPUT INSERTED.RunId
            VALUES (?, ?, ?)
        """, (source, captured_at, file_name))
        run_id = cur.fetchone()[0]

        # 2) Preparar items para batch insert
        rows = []
        for tile in data:
            page = tile.get("page")
            tile_id = tile.get("tile_id")

            for it in (tile.get("items") or []):
                desc = (it.get("description") or "").strip()
                if not desc:
                    continue

                price = it.get("price", None)
                price_raw = it.get("price_raw", None)

                rows.append((run_id, page, tile_id, desc, price, price_raw))

        if rows:
            cur.fast_executemany = True
            cur.executemany("""
                INSERT INTO dbo.FlyerItem (RunId, Page, TileId, Description, Price, PriceRaw)
                VALUES (?, ?, ?, ?, ?, ?)
            """, rows)

        conn.commit()
        print(f"OK RunId={run_id} source={source} items_insertados={len(rows)}")

    except Exception:
        conn.rollback()
        raise
    finally:
        conn.close()
