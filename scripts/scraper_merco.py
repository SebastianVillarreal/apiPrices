# scraper_merco.py
import re
import csv
import json
import os
import argparse
from urllib.parse import urljoin
from urllib.parse import urlparse
import re
from pathlib import Path
import json
import time
from playwright.sync_api import TimeoutError as PlaywrightTimeoutError
RE_PRICE = re.compile(r"\$\s*\d{1,3}(?:,\d{3})*(?:\.\d{1,2})?")
RE_PID   = re.compile(r"-([0-9]+)/p(?:$|\?|#)")


from playwright.sync_api import sync_playwright, TimeoutError as PWTimeoutError

DEFAULT_URL = "https://adomicilio.merco.mx/c/bebidas-mdgz9q76x5"


def money_to_float(s: str | None):
    if not s:
        return None
    s = s.replace(",", "").strip()
    m = re.search(r"([0-9]+(?:\.[0-9]{1,2})?)", s.replace("$", ""))
    return float(m.group(1)) if m else None


def close_popups_best_effort(page):
    selectors = [
        'button:has-text("Aceptar")',
        'button:has-text("Acepto")',
        'button:has-text("Entendido")',
        'button:has-text("Continuar")',
        'button:has-text("Cerrar")',
        '[aria-label="close"]',
        '[aria-label="Cerrar"]',
    ]
    for sel in selectors:
        try:
            loc = page.locator(sel).first
            if loc.count():
                loc.click(timeout=800)
        except Exception:
            pass


def pick_name_from_block(block_text: str) -> str | None:
    lines = [ln.strip() for ln in block_text.splitlines() if ln.strip()]
    for ln in lines:
        up = ln.upper()
        if up in ("PIEZA", "PIEZAS"):
            continue
        if up.startswith("SKU:"):
            continue
        if "$" in ln:
            continue
        if len(ln) < 4:
            continue
        return ln
    return None

def extract_products(page, url: str):
    host = urlparse(url).netloc.lower()

    if "adomicilio.merco.mx" in host:
        return extract_products_by_sku(page, base_url="https://adomicilio.merco.mx")

    if "heb.com.mx" in host:
        # tu URL es listado (/2385?...), entonces usamos extractor de listing
        return extract_heb_by_gallery_items(page, base_url="https://www.heb.com.mx")

    if "bodegaaurrera.com.mx" in host:
        print("Anchors con SKU:", page.locator('a[link-identifier]').count())
        print("Cards role=group:", page.locator('div[role="group"][data-item-id]').count())
        print("Titles:", page.locator('span[data-automation-id="product-title"]').count())
        print("Prices:", page.locator('[data-automation-id="product-price"]').count())

        return extract_bodega_aurrera_products(page, base_url="https://despensa.bodegaaurrera.com.mx")

    return []



def extract_products_by_sku(page, base_url="https://adomicilio.merco.mx"):
    products = []
    seen = set()

    sku_nodes = page.locator('p:has-text("SKU:")')
    n = sku_nodes.count()
    if n == 0:
        return []

    def safe_text(loc):
        try:
            return (loc.inner_text() or "").strip()
        except Exception:
            return ""

    for i in range(n):
        sku_p = sku_nodes.nth(i)

        # probar varios niveles arriba y quedarnos con el "más rico"
        c1 = sku_p.locator("xpath=ancestor::div[1]")
        c2 = sku_p.locator("xpath=ancestor::div[2]")
        c3 = sku_p.locator("xpath=ancestor::div[3]")

        t1, t2, t3 = safe_text(c1), safe_text(c2), safe_text(c3)
        card = c3
        block_text = t3
        if len(t2) > len(block_text):
            card, block_text = c2, t2
        if len(t1) > len(block_text):
            card, block_text = c1, t1

        msku = re.search(r"SKU:\s*([0-9]+)", block_text, re.IGNORECASE)
        if not msku:
            continue
        sku = msku.group(1)

        if sku in seen:
            continue
        seen.add(sku)

        # Nombre y URL: buscamos <a href="/p/..."> con texto
        name = None
        url = None
        try:
            links = card.locator('a[href^="/p/"]')
            for j in range(min(links.count(), 10)):
                a = links.nth(j)
                txt = (a.inner_text() or "").strip()
                if txt:
                    name = txt
                    href = a.get_attribute("href") or ""
                    if href.startswith("/"):
                        url = urljoin(base_url, href)
                    break
        except Exception:
            pass

        if not name:
            name = pick_name_from_block(block_text) or "(sin nombre detectado)"

        # Precios: 1 o 2 (tachado + oferta)
        prices = re.findall(r"\$\s*[0-9]+(?:\.[0-9]{1,2})?", block_text)
        price_regular = money_to_float(prices[0]) if len(prices) >= 1 else None
        price_offer = money_to_float(prices[1]) if len(prices) >= 2 else None

        is_offer = "OFERTA" in block_text.upper()
        is_special = "ESPECIAL" in block_text.upper()

        products.append({
            "sku": sku,
            "name": name,
            "price_regular": price_regular,
            "price_offer": price_offer,
            "is_offer": is_offer,
            "is_special": is_special,
            "url": url,
            "raw": block_text,  # útil para debugging
        })

    return products



def money_to_float(s: str):
    if not s:
        return None
    s = s.strip().replace("$", "").replace(",", "")
    try:
        return float(s)
    except:
        return None


def fetch_html_dump(
    url: str,
    dump_path: str = "debug/html_dump.html",
    timeout_ms: int = 60000,
    headless: bool = True,
) -> str:
    """
    Descarga SOLO el HTML (sin JS ni recursos) usando Playwright
    y guarda el dump en dump_path. Retorna el HTML.
    """
    with sync_playwright() as p:
        browser = p.chromium.launch(headless=headless)
        context = browser.new_context(
            java_script_enabled=False,
            locale="es-MX",
            timezone_id="America/Mexico_City",
            user_agent=(
                "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
                "AppleWebKit/537.36 (KHTML, like Gecko) "
                "Chrome/122.0.0.0 Safari/537.36"
            ),
            viewport={"width": 1366, "height": 768},
        )

        page = context.new_page()

        # Bloquear TODO lo que no sea el documento HTML principal
        def _route_filter(route):
            rtype = route.request.resource_type
            if rtype == "document":
                route.continue_()
            else:
                route.abort()

        page.route("**/*", _route_filter)

        page.goto(url, wait_until="domcontentloaded", timeout=timeout_ms)
        html = page.content()

        dump_path_obj = Path(dump_path)
        dump_path_obj.parent.mkdir(parents=True, exist_ok=True)
        dump_path_obj.write_text(html, encoding="utf-8")

        browser.close()
        return html


def parse_bodega_html_dump(file_path: str) -> list[dict]:
    """
    Lee un HTML guardado de Bodega Aurrera, extrae el JSON de __NEXT_DATA__
    y regresa productos limpios con: codigo, descripcion y precio.
    """
    path = Path(file_path)
    html = path.read_text(encoding="utf-8", errors="ignore")

    marker = '<script id="__NEXT_DATA__"'
    i = html.find(marker)
    if i == -1:
        raise ValueError(f"No se encontró __NEXT_DATA__ en {file_path}")
    start = html.find(">", i)
    end = html.find("</script>", start)
    if start == -1 or end == -1:
        raise ValueError(f"No se pudo extraer el JSON de __NEXT_DATA__ en {file_path}")

    payload = html[start + 1 : end].strip()
    data = json.loads(payload)
    modules = (
        data.get("props", {})
        .get("pageProps", {})
        .get("initialTempoData", {})
        .get("contentLayout", {})
        .get("modules", [])
    )

    def _price_from_product(prod: dict):
        if prod.get("price") is not None:
            return prod.get("price")
        pi = prod.get("priceInfo") or {}
        for key in ("linePrice", "linePriceDisplay", "itemPrice", "minPriceForVariant", "priceRangeString"):
            val = pi.get(key)
            if val:
                return money_to_float(val)
        return None

    items = []
    seen = set()
    for mod in modules:
        cfg = (mod.get("configs") or {}).get("productsConfig") or {}
        products = cfg.get("products") or []
        for p in products:
            code = p.get("id") or p.get("usItemId") or p.get("offerId")
            if not code or code in seen:
                continue
            seen.add(code)

            item = {
                "codigo": code,
                "descripcion": p.get("name"),
                "precio": _price_from_product(p),
            }

            # campos extra por si hacen falta después
            if p.get("brand"):
                item["marca"] = p.get("brand")
            if p.get("sellerName"):
                item["vendedor"] = p.get("sellerName")
            if p.get("sellerType"):
                item["tipo_vendedor"] = p.get("sellerType")
            if p.get("availabilityStatus"):
                item["disponibilidad"] = p.get("availabilityStatus")
            if p.get("canonicalUrl"):
                item["url"] = p.get("canonicalUrl")

            items.append(item)

    return items


def infinite_scroll(page, max_rounds=80, settle_ms=850):
    try:
        page.wait_for_selector('p:has-text("SKU:")', timeout=15000)
    except PWTimeoutError:
        return

    prev = 0
    stable = 0

    for _ in range(max_rounds):
        close_popups_best_effort(page)

        try:
            cur = page.locator('p:has-text("SKU:")').count()
        except Exception:
            cur = prev

        if cur == prev:
            stable += 1
        else:
            stable = 0
        prev = cur

        # scroll window
        page.evaluate("window.scrollBy(0, 2600)")
        page.wait_for_timeout(settle_ms)

        # scroll overflow container (si existe)
        page.evaluate("""
            (() => {
                const els = Array.from(document.querySelectorAll('div'))
                  .filter(d => d && d.scrollHeight && d.clientHeight && (d.scrollHeight > d.clientHeight + 200));
                els.sort((a,b) => (b.scrollHeight-b.clientHeight) - (a.scrollHeight-a.clientHeight));
                const target = els[0];
                if (target) target.scrollTop = target.scrollTop + 2600;
            })();
        """)
        page.wait_for_timeout(int(settle_ms * 0.8))

        if stable >= 6:
            break

def load_more_heb(page, max_clicks: int = 30, settle_ms: int = 850):
    """
    HEB: no infinite scroll; normalmente hay botón 'Mostrar más'.
    Hace click hasta que ya no exista/esté deshabilitado o llegue a max_clicks.
    """
    btn = page.locator('text=Mostrar más')

    for _ in range(max_clicks):
        # si no está, ya no hay más
        if btn.count() == 0:
            break

        # si no está visible, intenta scroll al fondo y re-evalúa
        if not btn.first.is_visible():
            page.evaluate("window.scrollTo(0, document.body.scrollHeight)")
            page.wait_for_timeout(400)
            if not btn.first.is_visible():
                break

        # si está deshabilitado, fin
        try:
            if btn.first.is_disabled():
                break
        except Exception:
            pass

        btn.first.click()
        page.wait_for_timeout(settle_ms)

        # opcional: scroll un poco para forzar render
        page.evaluate("window.scrollTo(0, document.body.scrollHeight)")
        page.wait_for_timeout(300)


def prepare_heb_catalog(page, max_rounds: int, settle_ms: int):
    # HEB: click en "Mostrar más" en vez de infinite scroll
    # IMPORTANTE: deja que cargue JS
    page.wait_for_load_state("networkidle", timeout=60000)
    page.wait_for_timeout(800)

    # Debug mode: parar en ronda 1 para ver los primeros productos
    debug_round = int(os.getenv("DEBUG_STOP_ROUND", "0"))
    load_more_heb_growing(
        page,
        max_clicks=min(max_rounds, 80),
        settle_ms=settle_ms,
        debug_stop_at_round=debug_round if debug_round > 0 else None,
    )

    # Scroll progresivo para cargar todas las imágenes (lazy loading)
    print("Cargando todas las imágenes...")
    page.evaluate("window.scrollTo(0, 0)")
    page.wait_for_timeout(500)

    # Scroll progresivo hacia abajo en pasos
    total_height = page.evaluate("document.body.scrollHeight")
    viewport_height = page.viewport_size["height"]
    current_position = 0

    while current_position < total_height:
        page.evaluate(f"window.scrollTo(0, {current_position})")
        page.wait_for_timeout(300)  # Dar tiempo a que carguen imágenes
        current_position += viewport_height // 2  # Scroll de media pantalla

    # Volver al inicio
    page.evaluate("window.scrollTo(0, 0)")
    page.wait_for_timeout(1000)

    # Captura de pantalla después de cargar todos los productos
    page.screenshot(path="heb_catalogo_completo.png", full_page=True)
    print("Screenshot guardado: heb_catalogo_completo.png")


def prepare_bodega_catalog(page, resp, settle_ms: int):
    # NO networkidle
    page.wait_for_load_state("domcontentloaded", timeout=90000)
    close_popups_best_effort(page)

    # Espera “algo” que sí exista: links a productos (VTEX suele usar /p)
    # Importante: state="attached" (NO visible), porque a veces están en carrusel/viewport
    page.wait_for_selector('a[href*="/p"]', state="attached", timeout=90000)

    # Scroll infinito para cargar más (si aplica)
    #load_more_bodega_aurrera(page, max_rounds=max_rounds, settle_ms=settle_ms)

    # (opcional) carga de imágenes + screenshot como ya lo tienes
    print("Cargando todas las imágenes...")
    page.evaluate("window.scrollTo(0, 0)")
    page.wait_for_timeout(500)

    viewport_height = page.viewport_size["height"]
    current_position = 0
    while True:
        total_height = page.evaluate("document.body.scrollHeight")
        if current_position >= total_height:
            break
        page.evaluate(f"window.scrollTo(0, {current_position})")
        page.wait_for_timeout(300)
        current_position += max(200, viewport_height // 2)

    page.evaluate("window.scrollTo(0, 0)")
    page.wait_for_timeout(1000)
    page.screenshot(path="bodega_aurrera_catalogo.png", full_page=True)
    print("Screenshot guardado: bodega_aurrera_catalogo.png")
    dump_response_info(resp, "bodega_response")
    dump_debug(page, "bodega_after_goto")



def save_outputs(items, out_json="productos.json", out_csv="productos.csv", include_raw=False):
    # JSON siempre completo
    with open(out_json, "w", encoding="utf-8") as f:
        json.dump(items, f, ensure_ascii=False, indent=2)

    # CSV: definimos columnas
    fieldnames = ["sku", "name", "price_regular", "price_offer", "is_offer", "is_special", "url"]
    if include_raw:
        fieldnames.append("raw")

    with open(out_csv, "w", encoding="utf-8", newline="") as f:
        writer = csv.DictWriter(
            f,
            fieldnames=fieldnames,
            extrasaction="ignore",
        )
        writer.writeheader()
        writer.writerows(items)


    # dedupe final por SKU (por seguridad)
    dedup = {}
    for it in items:
        if it.get("sku"):
            dedup[it["sku"]] = it
    return list(dedup.values())



def scrape(url: str, headless: bool = True, max_rounds: int = 80, settle_ms: int = 850) -> list[dict]:
    with sync_playwright() as p:
        browser = p.chromium.launch(headless=headless, slow_mo=0 if headless else 40)
        context = browser.new_context(
            locale="es-MX",
            timezone_id="America/Mexico_City",
            user_agent=(
                "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
                "AppleWebKit/537.36 (KHTML, like Gecko) "
                "Chrome/122.0.0.0 Safari/537.36"
            ),
            viewport={"width": 1366, "height": 768},
        )
        
        page = context.new_page()
        resp = page.goto(url, wait_until="domcontentloaded", timeout=60000)
        page.wait_for_timeout(1500)
        close_popups_best_effort(page)

        # Solo en headed/debug: deja que tú resuelvas si aparece el challenge
        # if not headless:
        #     wait_if_identity_challenge(page, timeout_ms=180000)

        if not headless:
            context.storage_state(path="debug/storage_state.json")
            print("[DEBUG] storage_state guardado: debug/storage_state.json")
            
        #dump_debug(page, "after_goto")  # ahora sí: debe ser catálogo real

        
        host = urlparse(url).netloc.lower()


        if "adomicilio.merco.mx" in host:
            infinite_scroll(page, max_rounds=max_rounds, settle_ms=settle_ms)

        elif "heb.com.mx" in host:
            prepare_heb_catalog(page, max_rounds=max_rounds, settle_ms=settle_ms)

        elif "bodegaaurrera.com.mx" in host:
            prepare_bodega_catalog(page, resp, settle_ms=settle_ms)



        items = extract_products(page, url)
        #dump_items_jsonl(items, "heb_items_debug.jsonl")   # todos
        browser.close()

    # dedupe final por SKU; si no hay sku, dedupe por url
    dedup = {}
    for it in items:
        k = it.get("sku") or it.get("url")
        if k:
            dedup[k] = it
    return list(dedup.values())



def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--url", default=DEFAULT_URL)
    ap.add_argument("--headless", action="store_true", help="Corre sin abrir navegador")
    ap.add_argument("--debug", action="store_true", help="Guarda debug.html/debug.png")
    ap.add_argument("--max-rounds", type=int, default=80, help="Rondas máximas de scroll")
    ap.add_argument("--csv-raw", action="store_true", help="Incluye columna raw en el CSV")
    args = ap.parse_args()

    # Reutilizamos scrape() para obtener items
    items = scrape(url=args.url, headless=args.headless, max_rounds=args.max_rounds, settle_ms=850)


    # Si quieres debug, volvemos a abrir una vez (opcional). Para no duplicar scrapes,
    # aquí lo dejo simple: si necesitas debug visual, corre tu main.py anterior.
    if args.debug:
        # Genera una captura rápida (abre y screenshot sin scrollear extra)
        with sync_playwright() as p:
            browser = p.chromium.launch(headless=args.headless, slow_mo=0 if args.headless else 40)
            context = browser.new_context(viewport={"width": 1366, "height": 768})
            page = context.new_page()
            page.goto(args.url, wait_until="domcontentloaded", timeout=60000)
            page.wait_for_timeout(1500)
            close_popups_best_effort(page)
            #debug_heb(page)
            
            #dump_items_jsonl(items, "heb_items_debug_10.jsonl", limit=10)  # muestra rápida

            page.screenshot(path="debug.png", full_page=True)
            with open("debug.html", "w", encoding="utf-8") as f:
                f.write(page.content())
            browser.close()

    save_outputs(items, include_raw=args.csv_raw)

    print(f"\nProductos extraídos: {len(items)}")
    print(json.dumps(items[:5], ensure_ascii=False, indent=2))




def dump_items_jsonl(items, path="heb_items_debug.jsonl", limit=None):
    n = len(items) if limit is None else min(limit, len(items))
    with open(path, "w", encoding="utf-8") as f:
        for it in items[:n]:
            f.write(json.dumps(it, ensure_ascii=False) + "\n")
    print(f"Dump OK: {path} ({n} items)")



def debug_heb(page):
                print("URL final:", page.url)
                print("Title:", page.title())
                print("Anchors total:", page.locator("a").count())
                print("Anchors con /p:", page.locator('a[href*="/p"]').count())
                print("Anchors que terminan en /p:", page.locator('a[href$="/p"]').count())

                # Saca algunos hrefs para ver el patrón real
                hrefs = page.locator("a[href]").evaluate_all(
                    "els => els.map(a => a.getAttribute('href')).filter(Boolean).slice(0, 30)"
                )
                print("Primeros 30 hrefs:", hrefs)

                # Screenshot para ver si te está saliendo captcha / bloqueo / página vacía
                page.screenshot(path="heb_debug.png", full_page=True)
                print("Guardé screenshot: heb_debug.png")


def money_to_float(s: str):
    if not s:
        return None
    s = s.strip().replace("$", "").replace(",", "")
    try:
        return float(s)
    except:
        return None


def safe_text(loc):
    try:
        return (loc.inner_text() or "").strip()
    except Exception:
        return ""




def load_more_heb_growing(page, max_clicks: int = 50, settle_ms: int = 900, debug_stop_at_round: int = None):
    """
    HEB: estrategia combinada de infinite scroll + detectar si hay botón 'Ver más'
    debug_stop_at_round: si se especifica, para en esa ronda y muestra los links
    """
    prev = 0
    stable_rounds = 0
    
    for k in range(max_clicks):
        close_popups_best_effort(page)
        
        # Contar SOLO productos reales (dentro de galleryItem)
        now = page.locator('div[class*="galleryItem"]').count()
        
        # Scroll agresivo hacia abajo
        page.evaluate("""
            window.scrollBy(0, 3500);
            document.documentElement.scrollTop += 3500;
        """)
        page.wait_for_timeout(int(settle_ms * 0.6))
        
        # Scroll con mouse wheel para activar lazy loading
        page.mouse.wheel(0, 3000)
        page.wait_for_timeout(int(settle_ms * 0.4))
        
        # Intentar buscar y clickear botón de "Ver más" / "Mostrar más" / "Cargar más"
        btn_clicked = False
        for btn_text in ["Ver más", "Mostrar más", "Cargar más", "Más productos"]:
            try:
                btn = page.locator(f'text="{btn_text}"').first
                if btn.count() > 0 and btn.is_visible(timeout=500):
                    page.evaluate("window.scrollTo(0, document.body.scrollHeight)")
                    page.wait_for_timeout(300)
                    btn.click(timeout=2000)
                    btn_clicked = True
                    page.wait_for_timeout(settle_ms)
                    print(f"Clickeó botón: {btn_text}")
                    break
            except Exception:
                pass
        
        # Actualizar contador después del scroll/click
        page.wait_for_timeout(int(settle_ms * 0.5))
        new_count = page.locator('div[class*="galleryItem"]').count()
        
        # Verificar si aumentó
        if new_count > now:
            print(f"HEB ronda {k+1}: {new_count} productos (+{new_count - now})")
            stable_rounds = 0
            prev = new_count
        else:
            stable_rounds += 1
            print(f"HEB ronda {k+1}: {new_count} productos (sin cambios, stable={stable_rounds})")
        
        # DEBUG: parar en ronda específica y mostrar links
        if debug_stop_at_round and k + 1 >= debug_stop_at_round:
            print(f"\n=== DEBUG: Parando en ronda {k+1} ===")
            print(f"Total de galleryItems (productos reales): {new_count}\n")
            
            # Mostrar productos desde galleryItem
            gallery_items = page.locator('div[class*="galleryItem"]')
            print("Productos encontrados (en orden):")
            for i in range(min(gallery_items.count(), 50)):
                card = gallery_items.nth(i)
                link = card.locator('a[href*="/p"]').first
                if link.count() > 0:
                    href = link.get_attribute("href") or ""
                    aria = link.get_attribute("aria-label") or ""
                    # Extraer nombre del h3 si existe
                    h3 = card.locator("h3").first
                    name = h3.inner_text().strip() if h3.count() > 0 else ""
                    print(f"{i+1}. {href} | {name or aria}")
            
            if gallery_items.count() > 50:
                print(f"... y {gallery_items.count() - 50} productos más")
            break
        
        # Si llevamos 5 rondas sin cambios, terminar
        if stable_rounds >= 5:
            print(f"Scroll finalizado: {new_count} productos detectados")
            break
        
        prev = new_count



def extract_heb_by_gallery_items(page, base_url="https://www.heb.com.mx"):
    items = []
    seen = set()

    # Usar el mismo selector que en load_more_heb_growing
    cards = page.locator('div[class*="galleryItem"]')
    n = cards.count()
    print("HEB galleryItem cards:", n)

    for i in range(n):
        card = cards.nth(i)

        a = card.locator('a[href*="/p"]').first
        href = (a.get_attribute("href") or "").strip() if a.count() else ""
        if not href:
            # si un card no tiene link, lo saltamos (raro)
            continue

        url = href if href.startswith("http") else urljoin(base_url, href)
        m = RE_PID.search(url)
        sku = m.group(1) if m else None

        key = sku or url
        if key in seen:
            continue
        seen.add(key)

        # nombre: viene en h3/span, pero el texto del <a> también sirve
        name = safe_text(card.locator('h3 span').first)
        if not name:
            name = safe_text(a)

        block = safe_text(card)

        prices = RE_PRICE.findall(block)
        price_regular = money_to_float(prices[0]) if len(prices) >= 1 else None
        price_offer   = money_to_float(prices[1]) if len(prices) >= 2 else None

        up = block.upper()
        is_offer = any(x in up for x in ["OFERTA", "PROMO", "PROMOC", "AHORRA", "DESCUENTO", "REBAJADO"])
        is_special = any(x in up for x in ["PRIME", "ESPECIAL", "EXCLUSIVO"])

        items.append({
            "sku": sku,
            "name": name or None,
            "price_regular": price_regular,
            "price_offer": price_offer,
            "is_offer": is_offer,
            "is_special": is_special,
            "url": url,
            "raw": block,
        })

    return items


def load_more_bodega_aurrera(page, max_rounds: int = 50, settle_ms: int = 900):
    """
    Bodega Aurrera: scroll infinito para cargar más productos
    """
    prev = 0
    stable_rounds = 0
    
    for k in range(max_rounds):
        close_popups_best_effort(page)
        
        # Contar productos actuales
        now = page.locator('article[data-testid*="product"]').count()
        if now == 0:
            # Fallback: contar por otros selectores comunes
            now = page.locator('div[data-testid*="product-card"]').count()
        
        # # Scroll agresivo hacia abajo
        # page.evaluate("""
        #     window.scrollBy(0, 3500);
        #     document.documentElement.scrollTop += 3500;
        # """)
        # page.wait_for_timeout(int(settle_ms * 0.6))

        page.evaluate("() => window.scrollTo(0, document.documentElement.scrollHeight)")
        page.wait_for_timeout(settle_ms)

        
        # Actualizar contador
        page.wait_for_timeout(int(settle_ms * 0.5))
        new_count = page.locator('article[data-testid*="product"]').count()
        if new_count == 0:
            new_count = page.locator('div[data-testid*="product-card"]').count()
        
        if new_count > now:
            print(f"Bodega Aurrera ronda {k+1}: {new_count} productos (+{new_count - now})")
            stable_rounds = 0
            prev = new_count
        else:
            stable_rounds += 1
            print(f"Bodega Aurrera ronda {k+1}: {new_count} productos (sin cambios, stable={stable_rounds})")
        
        if stable_rounds >= 5:
            print(f"Scroll finalizado: {new_count} productos detectados")
            break
        
        prev = new_count


def extract_bodega_aurrera_products(page, base_url="https://www.bodegaaurrera.com.mx"):
    items = []
    seen = set()

    cards = page.locator('div[role="group"][data-item-id]')
    n = cards.count()
    print(f"Bodega Aurrera cards (productos) encontradas: {n}")

    for i in range(n):
        card = cards.nth(i)

        # SKU: lo más estable es data-dca-id (viene en la card)
        sku = (card.get_attribute("data-dca-id") or "").strip()
        if not sku:
            # fallback: link-identifier del anchor dentro del card
            sku = (card.locator('a[link-identifier]').first.get_attribute("link-identifier") or "").strip()

        if not sku or sku in seen:
            continue
        seen.add(sku)

        a = card.locator('a[link-identifier][href*="/ip/"]').first
        href = (a.get_attribute("href") or "").strip()
        url = href if href.startswith("http") else urljoin(base_url, href)

        title_el = card.locator('span[data-automation-id="product-title"]').first
        name = (title_el.text_content() or "").strip()
        if not name:
            name = (a.text_content() or "").strip() or "(sin nombre)"

        price_el = card.locator('[data-automation-id="product-price"]').first
        price_text = (price_el.text_content() or "").strip()

        prices = RE_PRICE.findall(price_text)  # asegúrate que RE_PRICE soporte comas
        price_regular = money_to_float(prices[0]) if len(prices) >= 1 else None
        price_offer   = money_to_float(prices[1]) if len(prices) >= 2 else None

        # IMPORTANTE: NO guardes raw gigante, o guárdalo opcional
        items.append({
            "sku": sku,
            "name": name,
            "price_regular": price_regular,
            "price_offer": price_offer,
            "url": url,
        })

    return items




def dump_debug(page, label: str = "debug_page"):
    # Carpeta debug
    Path("debug").mkdir(exist_ok=True)

    # HTML renderizado (lo que Playwright "ve")
    html_path = Path("debug") / f"{label}.html"
    html_path.write_text(page.content(), encoding="utf-8")

    # Screenshot
    png_path = Path("debug") / f"{label}.png"
    page.screenshot(path=str(png_path), full_page=True)

    print(f"[DEBUG] HTML: {html_path}")
    print(f"[DEBUG] PNG : {png_path}")

def dump_response_info(resp, label: str = "debug_response"):
    if resp is None:
        return
    Path("debug").mkdir(exist_ok=True)
    info_path = Path("debug") / f"{label}.txt"

    lines = []
    lines.append(f"status: {resp.status}")
    lines.append(f"url   : {resp.url}")
    try:
        headers = resp.headers
        lines.append("headers:")
        for k, v in headers.items():
            lines.append(f"  {k}: {v}")
    except Exception as e:
        lines.append(f"headers: <error reading headers: {e}>")

    info_path.write_text("\n".join(lines), encoding="utf-8")
    print(f"[DEBUG] RESP: {info_path}")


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
