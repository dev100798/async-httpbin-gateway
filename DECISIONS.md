# Engineering decisions

- FastAPI lifespan owns a shared HTTPX async client for connection reuse and orderly shutdown.
- Configuration comes from `UPSTREAM_URL`. Compose supplies the internal httpbin address.
- The client allows 3 seconds for connect and pool acquisition and 10 seconds for read and write.
- Upstream timeouts map to 504. Connection, protocol, status and response validation failures map to 502.
- GET forwards the raw query string and uses a Pydantic model that keeps arbitrary JSON fields.
- POST validates JSON and sends the original bytes. Local httpbin echoes JSON in `json`, and the gateway returns the actual `form` and `origin`.
- HTML uses a word-boundary substitution and is re-encoded as UTF-8 with fresh entity headers.
- Streaming sends upstream byte chunks directly and forwards a content encoding only when safe.
- The optional enhancement watches ASGI disconnects while opening and relaying a stream and shields upstream closure.
- An upstream failure after headers aborts the response while resource cleanup still runs.
- The gateway delegates byte-count limits to httpbin. It uses fixed timeouts and leaves retry policies to callers.
- In production, add request-size limits, upstream latency metrics and capacity-based pool tuning.
