# Run — Exposure stage 1

Build and start (no manual setup, no outbound network at run time):

```sh
docker build -t exposure-stage1 .
docker run --rm -e PORT=8000 -p 8000:8000 exposure-stage1
curl localhost:8000/health
```

The image is started with `-e PORT=<port>` and a port mapping; the
service listens on `$PORT` (default 8000). State is written to
`/app/data/state.json` inside the container (atomic replace + fsync
before each mutating response), so it survives a container restart
with the disk kept.

Without Docker (Python 3.12+, standard library only):

```sh
PORT=8000 python3 app.py
python3 -m unittest -v   # own spec tests, spins up its own instance
```
