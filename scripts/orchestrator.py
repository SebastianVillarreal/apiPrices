from urllib.parse import urlparse

from scraper_merco import scrape, fetch_html_dump, parse_bodega_html_dump


def select_source(url: str) -> str | None:
    host = urlparse(url).netloc.lower()
    if "adomicilio.merco.mx" in host:
        return "MERCO"
    if "heb.com.mx" in host:
        return "HEB"
    if "bodegaaurrera.com.mx" in host:
        return "AURRERA"
    return None


def run_scrape(
    url: str,
    headless: bool,
    max_rounds: int,
    settle_ms: int,
    html_dump: bool = False,
    dump_path: str | None = None,
) -> list[dict]:
    if html_dump:
        fetch_html_dump(url=url, dump_path=dump_path or "debug/html_dump.html", headless=headless)
    return scrape(url=url, headless=headless, max_rounds=max_rounds, settle_ms=settle_ms)


def run_parse_bodega_html(file_path: str) -> list[dict]:
    return parse_bodega_html_dump(file_path)
