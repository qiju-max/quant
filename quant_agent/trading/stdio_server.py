import json
import sys
from pathlib import Path

from .gateway import load_gateway_from_file, parse_order_request, _preview_to_dict


def serve(config_path: Path) -> None:
    gateway = load_gateway_from_file(config_path)
    for line in sys.stdin:
        raw = line.strip()
        if not raw:
            continue
        try:
            request = json.loads(raw)
            response = _handle(gateway, request)
        except Exception as exc:
            response = {"id": None, "ok": False, "error": str(exc)}
        print(json.dumps(response, ensure_ascii=False), flush=True)


def _handle(gateway, request: dict) -> dict:
    method = request.get("method")
    params = request.get("params") or {}
    response = {"id": request.get("id"), "ok": True}
    if method == "health":
        response["result"] = gateway.health()
    elif method == "list_models":
        response["result"] = gateway.list_models()
    elif method == "get_account":
        response["result"] = gateway.account(params["model_id"])
    elif method == "preview_order":
        response["result"] = _preview_to_dict(gateway.preview_order(parse_order_request(params)))
    elif method == "submit_order":
        response["result"] = gateway.submit_order(parse_order_request(params))
    else:
        response.update({"ok": False, "error": f"unknown method: {method}"})
    return response
