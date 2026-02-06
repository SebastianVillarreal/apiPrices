import os
import json
from typing import Dict, Any
from openai import OpenAI

client = OpenAI(api_key=os.getenv("OPENAI_API_KEY"))


SYSTEM_PROMPT = """
Eres un extractor de datos de folletos de supermercado.
Convierte texto OCR desordenado en JSON.

REGLAS:

- Devuelve SOLO JSON válido.
- No agregues explicaciones.
- No agregues texto fuera del JSON.

FORMATO OBLIGATORIO:

{
  "source": string,
  "page": int,
  "tile_id": int,
  "items": [
    {
      "description": string,
      "price": number,
      "price_raw": string | null
    }
  ],
  "promos": [
    {
      "promo_percent": int,
      "promo_scope": string,
      "promo_text": string
    }
  ]
}

REGLAS DE EXTRACCIÓN:

- Producto = descripción + precio.
- price = float con 2 decimales.
- Corrige OCR:
    $1199 -> 11.99
    $1999 -> 19.99
    $2599 -> 25.99
- Incluye unidad/tamaño si aparece (GR, ML, KILO, LITRO, etc).
- Ignora:
    vigencias, zonas, URLs, sellos ("EXCESO SODIO"), ruido.
- No inventes productos.
- Si no hay datos, devuelve arrays vacíos.
- Promociones con % → llenar promos.
"""


def extract_tile_with_llm(tile: Dict[str, Any], model: str = "gpt-4.1-mini") -> Dict[str, Any]:

    source = tile.get("source", "")
    page = int(tile.get("page", 0))
    tile_id = int(tile.get("tile_id", 0))
    raw_text = tile.get("raw_text", "")

    user_prompt = f"""
source={source}
page={page}
tile_id={tile_id}

raw_text:
\"\"\"
{raw_text}
\"\"\"
"""

    resp = client.chat.completions.create(
        model=model,
        messages=[
            {"role": "system", "content": SYSTEM_PROMPT},
            {"role": "user", "content": user_prompt}
        ],
        temperature=0.1,
    )

    text = resp.choices[0].message.content.strip()

    # Seguridad: recortar basura antes/después del JSON
    start = text.find("{")
    end = text.rfind("}")

    if start == -1 or end == -1:
        raise ValueError("Respuesta sin JSON válido:\n" + text)

    json_text = text[start:end+1]

    try:
        return json.loads(json_text)
    except Exception as e:
        print("ERROR parseando JSON:")
        print(json_text)
        raise e
