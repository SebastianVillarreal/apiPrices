import json
import argparse

# IMPORTA tu función process_pdf del OCR RAW
# Si tu archivo se llama tiles_vision_raw.py, ajusta este import:
from save_to_db import save_struct_to_sqlserver
from tiles_vision_raw import process_pdf

from llm_structurer import extract_tile_with_llm

def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--pdf", required=True)
    ap.add_argument("--poppler", default=None)
    ap.add_argument("--dpi", type=int, default=220)
    ap.add_argument("--from-page", type=int, default=None)
    ap.add_argument("--to-page", type=int, default=None)
    ap.add_argument("--out-raw", default="folletos_raw.json")
    ap.add_argument("--out-struct", default="folletos_struct.json")
    ap.add_argument("--model", default="gpt-4.1-mini")
    ap.add_argument("--debug-tiles", default=None)
    ap.add_argument("--limit", type=int, default=0, help="Procesa solo N tiles (0 = todos)")
    args = ap.parse_args()

    # 1) OCR RAW por tiles
    tiles = process_pdf(
        pdf_path=args.pdf,
        poppler_path=args.poppler,
        dpi=args.dpi,
        max_pixels=60_000_000,
        first_page=args.from_page,
        last_page=args.to_page,
        debug_out=args.debug_tiles
    )

    # guarda raw
    with open(args.out_raw, "w", encoding="utf-8") as f:
        json.dump(tiles, f, ensure_ascii=False, indent=2)

    # 2) LLM structuring
    struct = []
    to_process = tiles if args.limit <= 0 else tiles[:args.limit]

    for t in to_process:
        result = extract_tile_with_llm(t, model=args.model)

        # opcional: descarta tiles sin items/promos
        if (not result.get("items")) and (not result.get("promos")):
            continue

        struct.append(result)

    with open(args.out_struct, "w", encoding="utf-8") as f:
        json.dump(struct, f, ensure_ascii=False, indent=2)

    print(f"Tiles RAW: {len(tiles)} -> estructurados: {len(struct)}")
    print(f"RAW: {args.out_raw}")
    print(f"STRUCT: {args.out_struct}")
    save_struct_to_sqlserver(args.out_struct,  file_name=args.out_struct)   

if __name__ == "__main__":
    main()
