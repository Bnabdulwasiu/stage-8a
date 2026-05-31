import pytest
import os
from store import EventStore

LOG = "test_events.log"


@pytest.fixture(autouse=True)
def clean_log():
    yield
    if os.path.exists(LOG):
        os.remove(LOG)


def test_append_returns_stamped_event():
    s = EventStore(LOG)
    event = s.append({"type": "order", "amount": 99})
    assert "id" in event
    assert "createdAt" in event
    assert event["type"] == "order"


def test_get_returns_correct_event():
    s = EventStore(LOG)
    created = s.append({"msg": "hello"})
    fetched = s.get(created["id"])
    assert fetched == created


def test_get_unknown_id_returns_none():
    s = EventStore(LOG)
    assert s.get("nonexistent-id") is None


def test_stats():
    s = EventStore(LOG)
    s.append({"x": 1})
    s.append({"x": 2})
    stats = s.stats()
    assert stats["total"] == 2
    assert stats["bytes"] > 0


def test_recovery_rebuilds_index():
    # First instance: write two events
    s1 = EventStore(LOG)
    e1 = s1.append({"msg": "first"})
    e2 = s1.append({"msg": "second"})

    # Second instance: simulates a restart
    s2 = EventStore(LOG)
    assert s2.get(e1["id"]) == e1
    assert s2.get(e2["id"]) == e2
    assert s2.stats()["total"] == 2


def test_unicode_offsets_are_accurate():
    s = EventStore(LOG)
    e1 = s.append({"name": "José 日本語"})
    e2 = s.append({"name": "plain ascii"})
    # Both must be readable via seek — wrong byte offsets would corrupt reads
    assert s.get(e1["id"])["name"] == "José 日本語"
    assert s.get(e2["id"])["name"] == "plain ascii"