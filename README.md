# URL Enrichment Pipeline

A FastAPI service that takes a URL, runs it through **scrape → parse → score**,
and streams each step's result to the browser over Server-Sent Events.

`POST /enrich` returns `202` immediately. If the browser disconnects, the
pipeline keeps running and the final state is retrievable via `GET /jobs/{id}`.

---

## Setup from scratch

**Prerequisites:** Python 3.11+, pip, outbound DNS.

```bash
# 1. Get the code
git clone <your-repo-url> enrichment-pipeline
cd enrichment-pipeline

# 2. Virtualenv
python3 -m venv .venv
source .venv/bin/activate          # macOS / Linux
# .\.venv\Scripts\Activate.ps1     # Windows PowerShell

# 3. Install
pip install --upgrade pip
pip install -r requirements.txt

# 4. Verify
python -c "from main import app; print('OK -', len(app.routes), 'routes')"

# 5. Run
uvicorn main:app --reload
```

Open <http://127.0.0.1:8000/> and submit a URL.

> Stick to **one uvicorn worker** — the job store and pub/sub are in-process.

---

## Endpoints

| Method | Path                  | Purpose                                                          |
|-------:|-----------------------|------------------------------------------------------------------|
| `GET`  | `/`                   | Browser UI.                                                      |
| `POST` | `/enrich`             | Enqueue a job. `202` with `job_id`.                              |
| `GET`  | `/jobs/{id}/stream`   | SSE: `step_started` / `step_completed` / `step_failed` / `done`. |
| `GET`  | `/jobs/{id}`          | Aggregate state — works after disconnect.                        |

Interactive docs: <http://127.0.0.1:8000/docs>.

```bash
curl -s -X POST http://127.0.0.1:8000/enrich \
  -H 'Content-Type: application/json' -d '{"url":"https://example.com"}'
curl -N http://127.0.0.1:8000/jobs/<id>/stream
curl    http://127.0.0.1:8000/jobs/<id>
```

---

## Response envelope

Every JSON response (success **and** error, including 404 / 422 / 500) uses:

```json
{ "success": true,  "data": {...}, "error": null,                  "meta": {"timestamp": "..."} }
{ "success": false, "data": null,  "error": {"code","message","details"}, "meta": {...} }
```

Switch on `error.code` (stable string), not `error.message`. SSE frames are
**not** envelope-wrapped — the `event:` / `data:` framing serves the same role.

---

## Error codes

`VALIDATION_ERROR` (422), `INVALID_URL` (400), `SSRF_BLOCKED` (400),
`JOB_NOT_FOUND` (404), `NOT_FOUND` (404), `METHOD_NOT_ALLOWED` (405),
`SCRAPE_TIMEOUT`, `SCRAPE_HTTP_ERROR`, `SCRAPE_NETWORK_ERROR`,
`SCRAPE_TOO_MANY_REDIRECTS`, `PARSE_ERROR`, `SCORE_ERROR`,
`INTERNAL_ERROR` (500). Full enum in `app/errors.py`.

> A target site returning 4xx is **not** `SCRAPE_HTTP_ERROR` — it's recorded
> as `status_code` and the score step penalises the page.

---

## SSRF protection

Blocks non-`http(s)` schemes, URLs with credentials, and any hostname that
resolves to a private / loopback / link-local / multicast / reserved address
(incl. `169.254.169.254` cloud metadata). Validated at submission **and** at
each redirect hop.

To run against `localhost` in dev only:

```bash
ENRICH_ALLOW_PRIVATE_ADDRESSES=true uvicorn main:app --reload
```

---

## Configuration

All settings are env vars prefixed with `ENRICH_` (or in a `.env` file):

| Var                                  | Default | Purpose                              |
|--------------------------------------|---------|--------------------------------------|
| `ENRICH_HTTP_TIMEOUT_SECONDS`        | `15.0`  | Total scrape timeout.                |
| `ENRICH_HTTP_CONNECT_TIMEOUT_SECONDS`| `5.0`   | Connect-phase timeout.               |
| `ENRICH_HTTP_MAX_REDIRECTS`          | `5`     | Cap on redirect hops.                |
| `ENRICH_HTTP_USER_AGENT`             | …       | UA on the scrape request.            |
| `ENRICH_PARSE_MAX_OUTBOUND_LINKS`    | `10`    | Outbound links cap.                  |
| `ENRICH_ALLOW_PRIVATE_ADDRESSES`     | `false` | **Dev only.** Bypass SSRF guard.     |
| `ENRICH_LOG_LEVEL`                   | `INFO`  | Logging level.                       |

---

## Project layout

```
enrichment-pipeline/
├── main.py                  # FastAPI app entry
├── requirements.txt
├── static/index.html        # Browser UI (no build step)
└── app/
    ├── api.py               # Routes
    ├── config.py            # Settings (pydantic-settings)
    ├── errors.py            # AppError + ErrorCode
    ├── handlers.py          # Global exception handlers
    ├── responses.py         # ApiResponse envelope
    ├── jobs.py              # In-memory JobStore
    ├── pubsub.py            # In-process pub/sub + replay buffer
    ├── orchestrator.py      # Pipeline runner (background task)
    ├── models.py            # Pydantic v2 models
    ├── pipeline/{scrape,parse,score}.py
    └── security/ssrf.py     # SSRF guard
```

---

## Tech choices

- **FastAPI + Pydantic v2** — required by the brief; typed models on every
  boundary, no raw dicts.
- **In-process `asyncio.Queue` pub/sub** with replay buffer — single-process
  app; tiny interface (`publish`, `subscribe`) makes swapping in Redis later
  mechanical.
- **SSE over WebSockets** — one-way flow, native browser reconnection,
  trivially debuggable with `curl -N`.
- **`asyncio.create_task` per job** — non-blocking submission; strong refs
  held in a module-level set so the GC doesn't kill in-flight tasks.
- **Manual redirect following in scrape** — every hop is SSRF-validated
  before httpx connects.

## Remaining trade-offs

No persistence, no retry/backoff, no `robots.txt`, no tests, no rate limiting,
no request-ID middleware, no structured logs, no graceful shutdown of
in-flight tasks, single-process only.
