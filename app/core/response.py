from typing import Any, Dict, Optional


def ok(data: Any = None, meta: Optional[Dict[str, Any]] = None) -> Dict[str, Any]:
    payload: Dict[str, Any] = {"status": "ok", "data": data}
    if meta is not None:
        payload["meta"] = meta
    return payload


def error(message: str, code: str = "error", details: Any = None) -> Dict[str, Any]:
    err: Dict[str, Any] = {"code": code, "message": message}
    if details is not None:
        err["details"] = details
    return {"status": "error", "error": err}
