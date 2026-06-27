# Append-Only Event Store

A small HTTP service that stores events in an append-only log file and reads
them back by ID, even after a restart. Built with Python and FastAPI.

This project taught me how databases like PostgreSQL actually survive crashes
— they write to a log first.

---

## Architecture Diagram

There are two main paths — writing an event and reading one back.
Both go through the in-memory index and the log file, just in different directions.

```text
POST /events
                             ↓
                      ┌─────────────┐
                      │  FastAPI    │
                      │  route      │
                      └──────┬──────┘
                             ↓
                      ┌─────────────┐
                      │  EventStore │
                      │  .append()  │
                      └──────┬──────┘
                    ┌────────┴────────┐
                    ↓                 ↓
           ┌──────────────┐   ┌──────────────┐
           │  events.log  │   │    index     │
           │  (disk)      │   │    (RAM)     │
           │              │   │              │
           │  ...         │   │  "a1b2":{    │
           │  [event 6]   │   │   offset:461 │
           │  appended    │   │   length:89  │
           │  at byte 461 │   │  }           │
           └──────────────┘   └──────────────┘

                        GET /events/:id
                             ↓
                      ┌─────────────┐
                      │  EventStore │
                      │  .get()     │
                      └──────┬──────┘
                    ┌────────┴────────┐
                    ↓                 ↓
           ┌──────────────┐   ┌──────────────┐
           │  events.log  │   │    index     │
           │  (disk)      │   │    (RAM)     │
           │              │   │              │
           │  seek(461)   │ ← │  lookup id   │
           │  read(89)    │   │  → offset    │
           │              │   │  → length    │
           └──────────────┘   └──────────────┘
```

---

## Setup

### Requirements
- Python 3.10+
- pip

### Install

```bash
pip install -r requirements.txt
```

### Start the server

```bash
uvicorn main:app --reload
```

When the server starts you should see this in the terminal:

```
Recovered 3 events from log.
INFO:     Application startup complete.
INFO:     Uvicorn running on http://127.0.0.1:8000
```

If it says `No existing log found. Starting fresh.` that just means
it is your first time running it and events.log does not exist yet.

### Run the tests

```bash
$env:PYTHONPATH="."; pytest tests/ -v
```

---

## API Endpoints

### POST /events — create an event

```bash
curl -X POST http://127.0.0.1:8000/events \
  -H "Content-Type: application/json" \
  -d '{"type": "user.signed_up", "payload": {"username": "ada"}}'
```

**Response — 201 Created**

```json
{
  "id": "a1b2c3d4-...",
  "type": "user.signed_up",
  "payload": {"username": "ada"},
  "timestamp": "2025-06-01T12:00:00Z"
}
```

The event is appended to `events.log` and its byte offset is recorded
in the in-memory index under the returned `id`.

---

### GET /events/:id — read an event by ID

```bash
curl http://127.0.0.1:8000/events/a1b2c3d4-...
```

**Response — 200 OK**

```json
{
  "id": "a1b2c3d4-...",
  "type": "user.signed_up",
  "payload": {"username": "ada"},
  "timestamp": "2025-06-01T12:00:00Z"
}
```

The store looks up the byte offset in the index, seeks directly to that
position in `events.log`, and reads exactly `length` bytes — O(1) regardless
of how many events are in the log.

**Response — 404 Not Found** (if the ID does not exist in the index)

```json
{"detail": "Event not found"}
```

---

## How the Unicode Bug Was Fixed

Early versions measured event length using `len(line_str)` — the number of
characters. This worked fine for ASCII but broke for multi-byte characters:

```python
# WRONG — character count, not byte count
len("café")   # → 4  (characters)

# RIGHT — byte count matches what was written to disk
len("café".encode("utf-8"))  # → 5  (bytes)
```

When a multi-byte character like `é` was written, the stored `length` was
shorter than the actual bytes on disk. The next `seek + read` would cut the
event short and return corrupted JSON.

**Fix:** encode the line to UTF-8 bytes *before* measuring its length, so the
index always records the true byte count.

---

## Crash Recovery

On startup, `EventStore._recover()` streams `events.log` line by line in
binary mode. For each line it:

1. Measures the raw byte length
2. Decodes and parses the JSON
3. Adds `{ offset, length }` to the index

Lines that fail to parse (torn writes from an unexpected shutdown) are skipped.
The index is rebuilt from whatever clean records exist.
