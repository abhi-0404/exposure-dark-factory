# Exposure service — stage 1

Pure Python 3.12 standard library; nothing is installed beyond the base image, so the
container needs no network at run time.

## Build and start (from a clean clone)

```sh
cd stage-1
docker build -t exposure-stage-1 .
docker run --rm -p 8080:8080 -e PORT=8080 -v exposure-data:/data exposure-stage-1
```

Check it: `curl -i http://localhost:8080/health` → `200`.

- `PORT` — port to listen on (default 8080); map it with `-p <host>:<port>`.
- `/data` — journal directory (declared as a volume). Every state-changing response is on
  disk (fsync) before it is sent, so the state survives `docker kill` / power loss; restart
  with the same volume (or `docker start` the same container) and the service replays it.
- `DATA_DIR` — override the journal directory (default `/data`).

## Layout

- `server.py` — HTTP transport (threaded, keep-alive); hands each request to `api.App`.
- `journal.py` — fsynced append-only request journal with atomic rewrite.
- `api.py` — routing, auth, validation, idempotency, state transfer.
- `engine/` — pure domain logic (exposures, plans, summary).

## Run without Docker

```sh
cd stage-1
PORT=8080 DATA_DIR=./data python server.py
```
