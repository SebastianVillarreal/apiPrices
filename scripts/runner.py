import os
import time
from urllib.parse import urlparse
import uuid
import datetime as dt
import pyodbc

from scraper_merco import scrape


DEFAULT_URL = "https://adomicilio.merco.mx/c/bebidas-mdgz9q76x5"


def get_conn():
    """
    Conexión típica a SQL Server local:
    - Windows Auth (Trusted_Connection=yes)
    - Driver 18
    Ajusta SERVER / DATABASE si lo necesitas.
    """
    server = os.getenv("SQLSERVER_HOST", "localhost\\MSSQLSERVER01")
    database = os.getenv("SQLSERVER_DB", "OCR_PRECIOS")

    # Si usas instancia: "localhost\\SQLEXPRESS" en SQLSERVER_HOST
    conn_str = (
        "DRIVER={ODBC Driver 18 for SQL Server};"
        f"SERVER={server};"
        f"DATABASE={database};"
        "Trusted_Connection=yes;"
        "TrustServerCertificate=yes;"
    )
    return pyodbc.connect(conn_str)


def insert_run(cur, run_id, run_at, url, status, total_items=None, duration_ms=None, error_message=None, source=None):
    cur.execute(
        """
        INSERT INTO dbo.MERCO_ScrapeRuns (RunId, RunAt, Url, Status, TotalItems, DurationMs, ErrorMessage, source)
        VALUES (?, ?, ?, ?, ?, ?, ?, ?)
        """,
        run_id, run_at, url, status, total_items, duration_ms, error_message, source
    )


def insert_snapshot(cur, run_id, run_at, category_url, items):
    rows = []
    for it in items:
        rows.append((
            run_id,
            run_at,
            category_url,
            str(it.get("sku") or ""),
            (it.get("name") or None)[:255] if it.get("name") else None,
            it.get("price_regular"),
            it.get("price_offer"),
            1 if it.get("is_offer") else 0,
            1 if it.get("is_special") else 0,
            it.get("url"),
        ))

    cur.fast_executemany = True
    cur.executemany(
        """
        INSERT INTO dbo.MERCO_PriceSnapshot
        (RunId, RunAt, CategoryUrl, Sku, Name, PriceRegular, PriceOffer, IsOffer, IsSpecial, ProductUrl)
        VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
        """,
        rows
    )


def main():
    url = os.getenv("SCRAPE_URL", DEFAULT_URL)
    #url = "https://www.heb.com.mx/frutas-y-verduras/frutas"
    print("SCRAPING URL:", url)
    headless = False
    #os.getenv("SCRAPE_HEADLESS", "1") == "1"
    max_rounds = int(os.getenv("SCRAPE_MAX_ROUNDS", "90"))
    settle_ms = int(os.getenv("SCRAPE_SETTLE_MS", "850"))

    run_id = uuid.uuid4()
    run_at = dt.datetime.now().replace(microsecond=0)

    t0 = time.time()

    conn = get_conn()
    conn.autocommit = False
    cur = conn.cursor()

    try:
        # 1) Ejecutar scraper
        items = scrape(url=url, headless=headless, max_rounds=max_rounds, settle_ms=settle_ms)

        # Validación mínima (evitar insertar 0 si algo falló silencioso)
        if not items or len(items) < 20:
            raise RuntimeError(f"Scrape devolvió muy pocos items ({0 if not items else len(items)}).")

        duration_ms = int((time.time() - t0) * 1000)

        # 2) Insertar run OK + snapshot
        host = urlparse(url).netloc.lower()
        if "adomicilio.merco.mx" in host:
            source = "MERCO"
        elif "heb.com.mx" in host:
            source = "HEB"
        elif "bodegaaurrera.com.mx" in host:
            source = "AURRERA"
        insert_run(cur, run_id, run_at, url, "OK", total_items=len(items), duration_ms=duration_ms, error_message=None, source=source)
        insert_snapshot(cur, run_id, run_at, url, items)

        conn.commit()
        print(f"OK RunId={run_id} items={len(items)} ms={duration_ms}")

    except Exception as e:
        conn.rollback()
        duration_ms = int((time.time() - t0) * 1000)

        # registrar FAIL
        try:
            insert_run(cur, run_id, run_at, url, "FAIL", total_items=0, duration_ms=duration_ms, error_message=str(e)[:2000])
            conn.commit()
        except Exception:
            conn.rollback()

        print(f"FAIL RunId={run_id} error={e}")
        raise

    finally:
        cur.close()
        conn.close()


def wait_if_identity_challenge(page, timeout_ms: int = 180000):
    """
    Si aparece el challenge de identidad, pausamos para que el usuario lo resuelva manualmente.
    En headless no sirve (no hay interacción humana), úsalo solo en headless=0 o debug.
    """
    # señales típicas del challenge
    challenge_loc = page.locator("text=Verifica tu identidad").first
    px_loc = page.locator("#px-captcha").first

    # si ya está visible, pausa de inmediato
    if challenge_loc.is_visible() or px_loc.is_visible():
        print("[INFO] Challenge de identidad detectado. Resuélvelo manualmente en el navegador…")
        # espera a que desaparezca o a que se vean productos nuevamente
        page.wait_for_function(
            """() => {
                const t = document.title || "";
                const hasPx = !!document.querySelector("#px-captcha") || (window._pxAppId != null);
                const hasVerifyText = document.body && document.body.innerText && document.body.innerText.includes("Verifica tu identidad");
                return !(hasPx || hasVerifyText || t.includes("Verify Your Identity"));
            }""",
            timeout=timeout_ms
        )
        print("[INFO] Challenge resuelto (o ya no está presente). Continuando…")



if __name__ == "__main__":
    main()
