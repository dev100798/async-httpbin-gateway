# Async httpbin gateway

A FastAPI gateway that forwards four requests to a configurable httpbin instance.
It uses Python 3.12, HTTPX and Pydantic. Pytest and Ruff cover local verification.

## Run with Docker

With Docker Engine and Docker Compose v2 or later running, execute this command
from the project root.

```powershell
docker compose up --build
```

The gateway listens at `http://127.0.0.1:8000`. Compose sets `UPSTREAM_URL` to
`http://httpbin:8080` on its internal network and checks readiness through
`GET /get`. The httpbin service has no published host port.

Stop the Compose project with `docker compose down`.

## Local development

Install Python 3.12 and run the following commands from the project root in
PowerShell. The tests use a mocked upstream and can run without Docker.

```powershell
py -3.12 -m venv .venv
.\.venv\Scripts\python.exe -m pip install --cache-dir .pip-cache -r requirements-dev.txt
.\.venv\Scripts\python.exe -m pytest -q
.\.venv\Scripts\python.exe -m ruff check .
.\.venv\Scripts\python.exe -m ruff format --check .
```

To run the gateway outside Docker, start a local httpbin in one terminal and
leave it running.

```powershell
docker compose run --rm --no-deps -p 127.0.0.1:18080:8080 httpbin
```

Start the gateway in another terminal. Use `UPSTREAM_URL` to select any reachable
HTTP(S) httpbin base URL. The local gateway in this example listens at
`http://127.0.0.1:8001`.

```powershell
$env:UPSTREAM_URL = 'http://127.0.0.1:18080'
.\.venv\Scripts\python.exe -m uvicorn app.main:app --port 8001
```

## Requests

These examples use `curl.exe` in Windows PowerShell and target the Compose
gateway on port 8000. Substitute port 8001 for the local gateway above.

```powershell
curl.exe --fail-with-body 'http://127.0.0.1:8000/get?foo=bar&foo=baz&empty='
'{"foo":"bar"}' | curl.exe --fail-with-body --json '@-' 'http://127.0.0.1:8000/post'
curl.exe --fail-with-body 'http://127.0.0.1:8000/html'

New-Item -ItemType Directory -Force .tmp | Out-Null
curl.exe --fail --no-buffer --output .tmp/stream.bin 'http://127.0.0.1:8000/stream/32768'
(Get-Item .tmp/stream.bin).Length
```

| Route | Response |
| --- | --- |
| `GET /get` | The upstream JSON object with `patched` set to `true`. The query string and upstream JSON number literals are preserved. |
| `POST /post` | The upstream `form` and `origin` fields. The complete JSON value is forwarded to httpbin, including scalar values and `null`. |
| `GET /html` | UTF-8 HTML with each standalone lowercase `so` replaced by `#so#`. Upstream must declare `text/html`. |
| `GET /stream/{n}` | Binary chunks from httpbin. The example requests 32,768 bytes and `--no-buffer` disables curl output buffering. |

The assessment asks for arbitrary JSON input and identifies `form` as the
submitted data. The bundled httpbin echoes JSON under `json` and leaves `form`
empty for JSON requests. The gateway sends the original JSON bytes and returns
the two named upstream fields, `form` and `origin`. The upstream still applies
its own limits to the JSON numbers it accepts.

The bundled httpbin caps stream responses at 102,400 bytes. The gateway
forwards the requested count and streams whatever the upstream returns.

Invalid JSON input returns `400`. Invalid byte counts return `422`. Upstream
timeouts return `504`. Connection or protocol errors, non-success statuses,
invalid upstream JSON and incompatible upstream HTML media types return `502`.
A streaming response with `Content-Encoding` nominated by `Connection` also
returns `502` before streaming starts. If an upstream stream fails after headers
have been sent, the gateway aborts the stream and releases the connection.
