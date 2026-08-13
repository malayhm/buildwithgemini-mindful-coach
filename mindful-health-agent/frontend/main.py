"""Minimal FastAPI proxy for a deployed A2A agent (Agent Runtime, agents-cli 1.1.0+).

The browser talks ONLY to this proxy (same origin, no CORS, no GCP creds in the
browser). The proxy authenticates with Application Default Credentials and
forwards chat to the deployed agent over the A2A protocol, returning replies as
structured parts the chat UI knows how to show:

  * {"kind": "text", "text": ...}  -> a normal chat bubble
  * {"kind": "a2ui", "data": ...}  -> one A2UI message (beginRendering /
    surfaceUpdate); static/index.html renders these as a card.
"""

import base64
import json
import os
import re
import uuid

import google.auth
import google.auth.transport.requests
import httpx
from a2a.client import ClientConfig, ClientFactory
from a2a.types import (
    AgentCard,
    FilePart,
    Message,
    Part,
    Role,
    TaskArtifactUpdateEvent,
    TextPart,
    TransportProtocol,
)
from fastapi import FastAPI, Request
from fastapi.responses import JSONResponse
from fastapi.staticfiles import StaticFiles

RESOURCE = os.environ["AGENT_ENGINE_RESOURCE_NAME"]
AGENT_DIRECTORY = os.environ.get("AGENT_DIRECTORY", "app")
LOCATION = RESOURCE.split("/locations/")[1].split("/")[0]

A2A_BASE = (
    f"https://{LOCATION}-aiplatform.googleapis.com/reasoningEngines/v1/"
    f"{RESOURCE}/api/a2a/{AGENT_DIRECTORY}"
)
A2A_CARD_URL = f"{A2A_BASE}/.well-known/agent-card.json"
_A2UI_MIME = "application/json+a2ui"
_A2A_DATAPART_RE = re.compile(r"<a2a_datapart_json>(.*?)</a2a_datapart_json>", re.DOTALL)

_creds, _ = google.auth.default(
    scopes=["https://www.googleapis.com/auth/cloud-platform"]
)


def _auth_headers() -> dict[str, str]:
    _creds.refresh(google.auth.transport.requests.Request())
    return {
        "Authorization": f"Bearer {_creds.token}",
        "Content-Type": "application/json",
    }


app = FastAPI()


@app.exception_handler(Exception)
async def _json_errors(request: Request, exc: Exception):
    return JSONResponse(
        status_code=200,
        content={
            "parts": [{"kind": "text", "text": f"Error: {type(exc).__name__}: {exc}"}]
        },
    )


_contexts: dict[str, str] = {}
_card: AgentCard | None = None


async def _get_card(client: httpx.AsyncClient) -> AgentCard:
    global _card
    if _card is None:
        resp = await client.get(A2A_CARD_URL)
        resp.raise_for_status()
        card = AgentCard(**resp.json())
        if not card.url:
            card.url = A2A_BASE
        _card = card
    return _card


def _extract_parts(parts: list) -> list[dict]:
    out: list[dict] = []
    for p in parts:
        root = getattr(p, "root", p)
        text_val = getattr(root, "text", None) or (root.get("text") if isinstance(root, dict) else None)

        if not text_val and (isinstance(root, FilePart) or hasattr(root, "file")):
            file_obj = getattr(root, "file", None)
            raw_b = getattr(file_obj, "bytes", None)
            if raw_b:
                if isinstance(raw_b, str):
                    try:
                        text_val = base64.b64decode(raw_b).decode("utf-8")
                    except Exception:
                        text_val = raw_b
                elif isinstance(raw_b, bytes):
                    text_val = raw_b.decode("utf-8", errors="ignore")

        if text_val:
            matches = _A2A_DATAPART_RE.findall(text_val)
            if matches:
                for match_str in matches:
                    try:
                        data_obj = json.loads(match_str)
                        meta = data_obj.get("metadata", {})
                        if meta.get("mimeType") == _A2UI_MIME:
                            out.append({"kind": "a2ui", "data": data_obj.get("data")})
                    except Exception:
                        pass
                clean_text = _A2A_DATAPART_RE.sub("", text_val).strip()
                if clean_text:
                    out.append({"kind": "text", "text": clean_text})
            else:
                out.append({"kind": "text", "text": text_val})
            continue

        data_val = getattr(root, "data", None) or (root.get("data") if isinstance(root, dict) else None)
        if data_val is not None:
            meta = getattr(root, "metadata", None) or (root.get("metadata") if isinstance(root, dict) else {}) or {}
            mime = meta.get("mimeType") if isinstance(meta, dict) else None
            if mime == _A2UI_MIME:
                out.append({"kind": "a2ui", "data": data_val})
            continue

    return out


@app.post("/chat")
async def chat(req: Request):
    body = await req.json()
    message = body.get("message", "")
    user_id = body.get("user_id") or "web-user"
    parts: list[dict] = []

    async with httpx.AsyncClient(headers=_auth_headers(), timeout=120) as client:
        card = await _get_card(client)
        factory = ClientFactory(
            ClientConfig(
                supported_transports=[
                    TransportProtocol.jsonrpc,
                    TransportProtocol.http_json,
                ],
                httpx_client=client,
            )
        )
        a2a_client = factory.create(card)

        msg = Message(
            message_id=str(uuid.uuid4()),
            role=Role.user,
            parts=[Part(root=TextPart(text=message))],
            context_id=_contexts.get(user_id),
        )

        last_task = None
        async for event in a2a_client.send_message(msg):
            if isinstance(event, tuple):
                task, update = event
            else:
                task, update = getattr(event, "task", None), event

            if task is not None:
                last_task = task
                if getattr(task, "context_id", None):
                    _contexts[user_id] = task.context_id

            if isinstance(update, TaskArtifactUpdateEvent):
                parts.extend(_extract_parts(getattr(update.artifact, "parts", [])))
            elif isinstance(update, Message):
                parts.extend(_extract_parts(getattr(update, "parts", [])))
            elif hasattr(update, "parts"):
                parts.extend(_extract_parts(getattr(update, "parts", [])))
            elif hasattr(update, "history"):
                for m in getattr(update, "history", []):
                    parts.extend(_extract_parts(getattr(m, "parts", [])))

        # Fallback check on final task object
        if not parts and last_task is not None:
            status_msg = getattr(getattr(last_task, "status", None), "message", None)
            if status_msg:
                parts.extend(_extract_parts(getattr(status_msg, "parts", [])))

            if not parts:
                for artifact in getattr(last_task, "artifacts", None) or []:
                    parts.extend(_extract_parts(getattr(artifact, "parts", [])))

            if not parts and hasattr(last_task, "history"):
                for m in getattr(last_task, "history", []):
                    role_val = str(getattr(m, "role", "")).lower()
                    if "agent" in role_val or "model" in role_val or "assistant" in role_val:
                        parts.extend(_extract_parts(getattr(m, "parts", [])))

    if not parts:
        parts = [{"kind": "text", "text": "(The agent didn't return a reply.)"}]
    return JSONResponse({"parts": parts})


STATIC_DIR = os.path.join(os.path.dirname(__file__), "static")
app.mount("/", StaticFiles(directory=STATIC_DIR, html=True), name="static")


if __name__ == "__main__":
    import uvicorn

    uvicorn.run(app, host="0.0.0.0", port=int(os.environ.get("PORT", 8088)))
