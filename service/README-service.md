# Rehearsal HTTP Service

Minimal stdlib-only HTTP service with `/health` and `/add` endpoints.

## Build
```bash
docker build -t rehearse .
```

## Run
```bash
docker run --rm --network none -p 8000:8000 rehearse
```

## Endpoints
- `GET /health` → `{"status":"ok"}`
- `GET /add?a=1&b=2` → `{"result":3}`

## Test
```bash
python -m unittest test_app
```
