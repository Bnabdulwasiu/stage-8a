from contextlib import asynccontextmanager
from fastapi import FastAPI, HTTPException
from store import EventStore

store = EventStore()   # recovery runs here at import time

@asynccontextmanager
async def lifespan(app: FastAPI):
    # store is already initialised above; nothing extra needed
    yield

app = FastAPI(lifespan=lifespan)


@app.post("/events", status_code=201)
async def create_event(body: dict):
    event = store.append(body)
    return event


@app.get("/events/{event_id}")
async def read_event(event_id: str):
    event = store.get(event_id)
    if event is None:
        raise HTTPException(status_code=404, detail="Event not found")
    return event


@app.get("/stats")
async def get_stats():
    return store.stats()