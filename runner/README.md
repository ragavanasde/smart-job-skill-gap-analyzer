# Trusted Local Coding Runner

This runner launches ordinary host subprocesses. It provides **no genuine
security isolation** and must never execute candidate submissions, public
input, or other untrusted code. Subprocess limits and ordinary containers do
not make it a secure sandbox. A genuinely isolated execution service is
deferred to Phase 14.

The runner refuses startup unless all of the following are true:

- `ENVIRONMENT=development`
- `CODE_EXECUTION_ENABLED=true`
- `UNSAFE_LOCAL_EXECUTION_ACKNOWLEDGED=true`
- `EXECUTION_SERVICE_TOKEN` is a unique high-entropy value of at least 32
  characters and is not a known placeholder

Generate the token with an appropriate operating-system or cryptographic
secret generator. Do not store it in source control, shell history, frontend
configuration, logs, or documentation.

Start the runner only on the literal loopback interface:

```powershell
.venv\Scripts\python.exe -m uvicorn runner.app:app --host 127.0.0.1 --port 8090
```

Configure the FastAPI process with the same opt-in flags and token plus:

```text
EXECUTION_SERVICE_URL=http://127.0.0.1:8090
```

The backend refuses redirects and non-loopback destinations. The runner also
rejects non-loopback clients and requires authentication for health and
execution requests. Production deployment must keep execution disabled.
