import os
import time
import uuid
import datetime as dt
import argparse
import json
import pyodbc

from orchestrator import run_scrape, select_source, run_parse_bodega_html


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
    ap = argparse.ArgumentParser()
    ap.add_argument("--url", default=None, help="URL a scrapear")
    ap.add_argument("--headless", action="store_true", help="Corre sin abrir navegador")
    ap.add_argument("--headed", action="store_true", help="Abre navegador (headless=0)")
    ap.add_argument("--debug", action="store_true", help="Activa dumps y navegador abierto")
    ap.add_argument("--html-dump", action="store_true", help="Guarda HTML dump antes del scrape")
    ap.add_argument("--dump-path", default="debug/html_dump.html", help="Ruta para el HTML dump")
    ap.add_argument("--parse-bodega-html", default=None, help="Parsea un HTML guardado y exporta JSON (sin BD)")
    ap.add_argument("--out-json", default="productos.json", help="Salida JSON para --parse-bodega-html")
    ap.add_argument("--no-db", action="store_true", help="No inserta en BD, solo exporta JSON")
    args = ap.parse_args()

    if args.parse_bodega_html:
        items = run_parse_bodega_html(args.parse_bodega_html)
        with open(args.out_json, "w", encoding="utf-8") as f:
            json.dump(items, f, ensure_ascii=False, indent=2)
        print(f"OK parse_bodega_html items={len(items)} out={args.out_json}")
        return

    url = args.url or os.getenv("SCRAPE_URL", DEFAULT_URL)
    # url = "https://www.heb.com.mx/frutas-y-verduras/frutas"
    print("SCRAPING URL:", url)

    if args.debug:
        headless = False
        html_dump = True
    else:
        if args.headless and args.headed:
            raise ValueError("Usa solo uno: --headless o --headed.")
        if args.headless:
            headless = True
        elif args.headed:
            headless = False
        else:
            headless = os.getenv("SCRAPE_HEADLESS", "1") == "1"
        html_dump = args.html_dump

    max_rounds = int(os.getenv("SCRAPE_MAX_ROUNDS", "90"))
    settle_ms = int(os.getenv("SCRAPE_SETTLE_MS", "850"))

    run_id = uuid.uuid4()
    run_at = dt.datetime.now().replace(microsecond=0)

    t0 = time.time()

    conn = None
    cur = None
    try:
        # 1) Ejecutar scraper
        items = run_scrape(
            url=url,
            headless=headless,
            max_rounds=max_rounds,
            settle_ms=settle_ms,
            html_dump=html_dump,
            dump_path=args.dump_path,
        )

        duration_ms = int((time.time() - t0) * 1000)

        if args.no_db:
            with open(args.out_json, "w", encoding="utf-8") as f:
                json.dump(items, f, ensure_ascii=False, indent=2)
            print(f"OK no-db items={len(items)} ms={duration_ms} out={args.out_json}")
            return

        # Validación mínima (evitar insertar 0 si algo falló silencioso)
        if not items or len(items) < 20:
            raise RuntimeError(f"Scrape devolvió muy pocos items ({0 if not items else len(items)}).")

        conn = get_conn()
        conn.autocommit = False
        cur = conn.cursor()

        # 2) Insertar run OK + snapshot
        source = select_source(url)
        insert_run(cur, run_id, run_at, url, "OK", total_items=len(items), duration_ms=duration_ms, error_message=None, source=source)
        insert_snapshot(cur, run_id, run_at, url, items)

        conn.commit()
        print(f"OK RunId={run_id} items={len(items)} ms={duration_ms}")

    except Exception as e:
        duration_ms = int((time.time() - t0) * 1000)

        # registrar FAIL
        if not args.no_db and conn is not None and cur is not None:
            try:
                conn.rollback()
                insert_run(cur, run_id, run_at, url, "FAIL", total_items=0, duration_ms=duration_ms, error_message=str(e)[:2000])
                conn.commit()
            except Exception:
                conn.rollback()

        print(f"FAIL RunId={run_id} error={e}")
        raise

    finally:
        if not args.no_db and cur is not None and conn is not None:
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
