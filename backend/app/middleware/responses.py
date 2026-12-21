import json

from starlette.types import Message, Send

from app.core.context import request_id_var


def error_payload(code: str, message: str, details=None) -> dict:
    return {
        "code": code,
        "message": message,
        "details": details if details is not None else [],
        "request_id": request_id_var.get(),
    }


async def send_json_error(
    send: Send, status: int, code: str, message: str, details=None, headers=None
) -> None:
    body = json.dumps(error_payload(code, message, details)).encode()
    raw = [(b"content-type", b"application/json"), (b"content-length", str(len(body)).encode())]
    for k, v in (headers or {}).items():
        raw.append((k.lower().encode(), v.encode()))
    await send({"type": "http.response.start", "status": status, "headers": raw})
    msg: Message = {"type": "http.response.body", "body": body}
    await send(msg)
