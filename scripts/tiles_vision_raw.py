import json
import math
import argparse
from typing import List, Dict, Any, Optional, Tuple

import numpy as np
import cv2
from google.cloud import vision
from pdf2image import convert_from_path


DEFAULT_DPI = 220
DEFAULT_MAX_PIXELS = 60_000_000


def _pil_resample():
    try:
        from PIL import Image
        return Image.Resampling.LANCZOS
    except Exception:
        from PIL import Image
        return getattr(Image, "LANCZOS", Image.BICUBIC)


def downscale_if_needed(pil_image, max_pixels: int = DEFAULT_MAX_PIXELS):
    w, h = pil_image.size
    pixels = w * h
    if pixels <= max_pixels:
        return pil_image
    scale = math.sqrt(max_pixels / pixels)
    new_w = max(1, int(w * scale))
    new_h = max(1, int(h * scale))
    return pil_image.resize((new_w, new_h), resample=_pil_resample())


def pil_to_cv(pil_image) -> np.ndarray:
    arr = np.array(pil_image)
    if arr.ndim == 2:
        return arr
    return cv2.cvtColor(arr, cv2.COLOR_RGB2BGR)


def normalize_raw_text(text: str) -> str:
    return (
        text
        .replace("⁰","0").replace("¹","1").replace("²","2")
        .replace("³","3").replace("⁴","4").replace("⁵","5")
        .replace("⁶","6").replace("⁷","7").replace("⁸","8")
        .replace("⁹","9")
        .replace(",", ".")
    )


def ocr_tile(client: vision.ImageAnnotatorClient, tile_bgr: np.ndarray) -> str:
    ok, buf = cv2.imencode(".jpg", tile_bgr, [int(cv2.IMWRITE_JPEG_QUALITY), 88])
    if not ok:
        raise RuntimeError("No pude codificar tile a JPG.")
    image = vision.Image(content=buf.tobytes())
    resp = client.document_text_detection(image=image)
    if resp.error.message:
        raise RuntimeError(resp.error.message)
    if not resp.full_text_annotation:
        return ""
    return resp.full_text_annotation.text or ""


def find_tiles(page_bgr: np.ndarray) -> List[Tuple[int, int, int, int]]:
    h, w = page_bgr.shape[:2]

    gray = cv2.cvtColor(page_bgr, cv2.COLOR_BGR2GRAY)
    thr = cv2.adaptiveThreshold(
        gray, 255, cv2.ADAPTIVE_THRESH_GAUSSIAN_C,
        cv2.THRESH_BINARY_INV, 41, 7
    )

    kernel = cv2.getStructuringElement(cv2.MORPH_RECT, (7, 7))
    mor = cv2.morphologyEx(thr, cv2.MORPH_CLOSE, kernel, iterations=2)

    cnts, _ = cv2.findContours(mor, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_SIMPLE)

    rects = []
    for c in cnts:
        x, y, ww, hh = cv2.boundingRect(c)
        area = ww * hh
        if area < (w * h) * 0.03:
            continue
        if ww < w * 0.25 or hh < h * 0.12:
            continue
        if ww > w * 0.98 and hh > h * 0.98:
            continue
        rects.append((x, y, ww, hh))

    rects = sorted(rects, key=lambda r: (r[1], r[0]))
    filtered = []
    for r in rects:
        x, y, ww, hh = r
        keep = True
        for rr in filtered:
            x2, y2, w2, h2 = rr
            if x >= x2 and y >= y2 and (x + ww) <= (x2 + w2) and (y + hh) <= (y2 + h2):
                keep = False
                break
        if keep:
            filtered.append(r)

    return filtered


def process_pdf(
    pdf_path: str,
    poppler_path: Optional[str],
    dpi: int,
    max_pixels: int,
    first_page: Optional[int],
    last_page: Optional[int],
    debug_out: Optional[str] = None
) -> List[Dict[str, Any]]:
    client = vision.ImageAnnotatorClient()

    images = convert_from_path(
        pdf_path,
        dpi=dpi,
        poppler_path=poppler_path,
        first_page=first_page,
        last_page=last_page
    )

    out: List[Dict[str, Any]] = []
    page_start = first_page or 1

    for page_no, pil_img in enumerate(images, start=page_start):
        pil_img = downscale_if_needed(pil_img, max_pixels=max_pixels)
        page_bgr = pil_to_cv(pil_img)

        rects = find_tiles(page_bgr)

        if debug_out:
            dbg = page_bgr.copy()
            for (x, y, ww, hh) in rects:
                cv2.rectangle(dbg, (x, y), (x + ww, y + hh), (0, 0, 255), 3)
            cv2.imwrite(f"{debug_out}_page{page_no}.png", dbg)

        print(f"Página {page_no}: tiles detectados = {len(rects)}")

        for idx, (x, y, ww, hh) in enumerate(rects, start=1):
            pad = 6
            x0 = max(0, x + pad)
            y0 = max(0, y + pad)
            x1 = min(page_bgr.shape[1], x + ww - pad)
            y1 = min(page_bgr.shape[0], y + hh - pad)
            tile = page_bgr[y0:y1, x0:x1]

            raw = ocr_tile(client, tile)
            if not raw.strip():
                continue

            raw = normalize_raw_text(raw)

            out.append({
                "source": "merco",
                "page": page_no,
                "tile_id": idx,
                "raw_text": raw,
                "tile_bbox": [int(x0), int(y0), int(x1), int(y1)],
                "meta": {
                    "dpi": dpi,
                    "engine": "google_vision"
                }
            })

    return out


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--pdf", required=True)
    ap.add_argument("--poppler", default=None)
    ap.add_argument("--dpi", type=int, default=DEFAULT_DPI)
    ap.add_argument("--max-pixels", type=int, default=DEFAULT_MAX_PIXELS)
    ap.add_argument("--from-page", type=int, default=None)
    ap.add_argument("--to-page", type=int, default=None)
    ap.add_argument("--out", default="folletos_raw.json")
    ap.add_argument("--debug-tiles", default=None)
    args = ap.parse_args()

    items = process_pdf(
        pdf_path=args.pdf,
        poppler_path=args.poppler,
        dpi=args.dpi,
        max_pixels=args.max_pixels,
        first_page=args.from_page,
        last_page=args.to_page,
        debug_out=args.debug_tiles
    )

    with open(args.out, "w", encoding="utf-8") as f:
        json.dump(items, f, ensure_ascii=False, indent=2)

    print(f"\nTotal tiles OCR: {len(items)}")
    print(f"JSON guardado en: {args.out}")


if __name__ == "__main__":
    main()
