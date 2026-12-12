# Engineering decisions

- FastAPI lifespan owns a shared HTTPX async client for connection reuse and orderly shutdown.
- Configuration comes from `UPSTREAM_URL`. Compose supplies the internal httpbin address.
- The client allows 3 seconds for connect and pool acquisition and 10 seconds for read and write.
- Upstream timeouts map to 504. Connection, protocol, status and response validation failures map to 502.
- GET forwards the raw query string and validates upstream JSON with Pydantic while preserving number literals.
- POST checks JSON syntax without converting number literals and forwards the original bytes.
- The PDF names `form` and `origin`. The gateway returns their actual values, and local httpbin echoes submitted JSON under `json`.
- HTML requires `text/html` and uses a word-boundary substitution before re-encoding as UTF-8.
- Streaming relays raw chunks and rejects `Connection` nominations of `Content-Encoding` before sending headers.
- The optional enhancement watches ASGI disconnects while opening and relaying a stream and shields upstream closure.
- An upstream failure after headers aborts the response while resource cleanup still runs.
- The gateway delegates byte-count limits to httpbin. It uses fixed timeouts and leaves retry policies to callers.
- In production, add request-size limits, upstream latency metrics and capacity-based pool tuning.
