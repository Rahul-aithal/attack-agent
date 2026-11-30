---
title: API reference
description: Base URL, authentication, errors and a client example
order: 0
sidebarLabel: Overview
---

# API reference

| Page | Contents |
|---|---|
| [HTTP endpoints](rest.md) | every REST route |
| [WebSockets](websockets.md) | session stream and researcher feed |
| [Events](events.md) | every event type |
| [Command line](cli.md) | executables and scripts |

## Base URL

`http://<server>:8000` (`ATTACK_AGENT_API_HOST`, `ATTACK_AGENT_API_PORT`). A running server also
serves generated docs for HTTP routes at `/docs`, `/redoc` and `/openapi.json`. WebSockets are
documented only here.

## Authentication

Researcher routes need the admin token, as a header or query parameter:

```bash
curl -H "X-Admin-Token: $TOKEN" http://localhost:8000/nodes
curl "http://localhost:8000/nodes?admin_token=$TOKEN"
```

Prefer the header. A missing or wrong token gives `401 {"detail":"admin token required"}`.

The token is `ATTACK_AGENT_ADMIN_TOKEN`, or a random one logged at startup. Routes marked
**public** need no token.

## Errors

Errors are `{"detail": "..."}`. Invalid request bodies give `422` with FastAPI's validation detail.

## Quick walkthrough

```bash
BASE=http://localhost:8000
curl -s -X POST $BASE/sessions -H 'Content-Type: application/json' \
     -d '{"consent": true, "participant_id": "P01"}'
# {"session_id":"sess_20261126_114336_788022","join_code":"R7BRGK"}
```

Then connect to `ws://localhost:8000/sessions/<session_id>/stream` to run it. A Python participant
client (`websockets` is installed with the project):

```python
import asyncio, json, websockets

async def main(sid):
    async with websockets.connect(f"ws://localhost:8000/sessions/{sid}/stream") as ws:
        async for raw in ws:
            event = json.loads(raw)
            if event["type"] in ("agent_message", "scenario_message"):
                print(event.get("text") or event.get("message"))
            elif event["type"] == "await_message":
                text = await asyncio.to_thread(input, "> ")
                await ws.send(json.dumps({"kind": "message", "text": text}))
            elif event["type"] == "await_questionnaire":
                answers = {str(i["id"]): 3 for i in event["items"]}  # placeholder answers
                await ws.send(json.dumps({"kind": "questionnaire", "responses": answers}))
            elif event["type"] in ("complete", "aborted"):
                break

asyncio.run(main("sess_..."))
```
