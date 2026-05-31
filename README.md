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

````
Recovered 3 events from log.
INFO:     Application startup complete.
INFO:     Uvicorn running on http://127.0.0.1:8000
````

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
curl -X POST http://127.0.0.1:8000/events -H "Content-Type: application/json" -d "{\"type\": \"user_signup\", \"username\": \"alice\"}"
```

Response (201):

```json
{
  "id": "287477b0-5ab0-4d6c-8e7a-657888801cc2",
  "createdAt": "2025-01-01T10:00:00+00:00",
  "type": "user_signup",
  "username": "alice"
}
```
ID would be used to retrieve process from the log

### GET /events/:id — read an event back

```bash
curl http://127.0.0.1:8000/events/287477b0-5ab0-4d6c-8e7a-657888801cc2
```

Response (200):

```json
{
  "id": "287477b0-5ab0-4d6c-8e7a-657888801cc2",
  "createdAt": "2025-01-01T10:00:00+00:00",
  "type": "user_signup",
  "username": "alice"
}
```

If the id does not exist:

```bash
curl http://127.0.0.1:8000/events/not-a-real-id
```

```json
{"detail": "Event not found"}
```

### GET /stats — total events and file size

```bash
curl http://127.0.0.1:8000/stats
```

```json
{"total": 3, "bytes": 312}
```

---

## Core Concepts

### Why append-only is safer than overwriting

When you overwrite a file in place, you are modifying bytes that already
exist on disk. If the server crashes halfway through that write, the original
data is gone and the new data is incomplete. You have lost both.

With append-only, new data goes to the end of the file — bytes that were
previously empty. A crash can only affect the line currently being written.
Every line before it was written in a previous operation and sits at completely
different bytes on disk. A crash cannot reach unless if they are manually edited in the scope of this implementation.

So the worst case with append-only is one torn line at the very end of the
file, but recovery mode is written to skip this. With in-place overwriting, the worst case is
corrupted data in the middle of your file with no way to recover it, The data at write position can be lost, and the data to replace it can also be lost.

### Why an index makes reads fast

Without an index, to find one event you have to read every line in the file
from the beginning, parse each one as JSON, check the id field, and discard
it if it does not match. If you have one million events, you do that one
million times in the worst case. The time complexity is O(n) — it gets slower as the
file grows.

The index is a Python dictionary that maps each event id to its exact byte
position in the file. Dictionary lookups are O(1) — a hash function computes
the location directly, no scanning. Then f.seek(offset) tells the OS to jump
the file cursor to that exact byte, and f.read(length) reads only the bytes
for that one event. The rest of the file is never touched.

---

## Recovery Log Screenshot

![Recovery screenshot](recovery-log.png)

---

## What I Struggled With

The unicode bug was the hardest thing to debug because it did not break
immediately. Everything worked fine with plain English text. The bug only
appeared when I stored a name with accented characters or non-latin scripts.

The problem was that I was measuring line length in characters instead of
bytes. In UTF-8, one character is not always one byte. The letter e with
an accent is 2 bytes. A Japanese character is 3 bytes. So my offset
calculations were wrong for any event containing unicode, which meant
f.seek() landed at the wrong position and read garbage for every event
stored after it.

The fix was to encode the line to bytes first, then measure:

```python
line = (json.dumps(event) + "\n").encode("utf-8")
length = len(line)   # byte length now, not character length
```

The f.tell() problem in recovery was also unexpected. I assumed I could
call f.tell() inside the loop to get each line's offset. It turns out Python
buffers file reads internally, so f.tell() does not return the position of
the current line — it returns somewhere further ahead in the buffer. I had
to track the offset manually by starting at 0 and adding len(line) for
every line I read, whether it was valid JSON or not.

---

## What I Learned

I came into this project knowing how to use databases, But now i understand the work they do underneath to maintain data consistency after events .

The biggest thing I learned is that append-only is not just a design choice —
it is a physical safety guarantee. Because new writes go to different bytes
than existing data, a crash literally cannot corrupt what came before. I had
never thought about storage at the byte level before this.

I also learned what O(1) actually means in practice. Not just as a definition
in a data structures class, but as a real thing — a system that responds in
the same time whether it has ten events or ten million.

---

## Resources I Used

- FastAPI Lifespan Events docs: https://fastapi.tiangolo.com/advanced/events/
- Designing Data-Intensive Applications, Chapter 3 — this is where I first
  saw the WAL pattern explained
- Claude — I used it to understand concepts like why byte offsets matter
  for unicode, and what f.tell() actually does at the OS level

---

## Why This Made Me a Better Backend Developer

Before this project, databases seemed like a black box to me. I knew how to write
SQL and hook it up to an ORM. I had no idea what happened when the server crashed
or why some queries were slow.

Now I understand that every database that survives crashes does so because
of a log. PostgreSQL has a WAL. Kafka is a log. Git is a log. They all use
the same pattern I just built, just at larger scale with more optimisations
on top.

I also understand why indexes work faster than line-line checkups — mapping a value to a
physical location so the database does not have to scan.