import json
import uuid
from datetime import datetime, timezone
from pathlib import Path


class EventStore:
    def __init__(self, log_path: str = "events.log"):
        self.log_path = log_path
        # The in-memory index: { event_id: { offset: int, length: int } }
        self.index: dict[str, dict] = {}
        self._recover()

    def _recover(self):
        """On startup: stream the log file line by line, rebuild the index."""
        path = Path(self.log_path)
        if not path.exists():
            print("No existing log found. Starting fresh.")
            return

        recovered = 0
        skipped = 0
        offset = 0

        with open(self.log_path, "rb") as f:
            for line in f:                              # ← reads events.log line by line
                length = len(line)
                try:
                    event = json.loads(line.decode("utf-8"))   # ← tries to parse each line
                    if "id" not in event:
                        raise ValueError("Missing id field")
                    self.index[event["id"]] = {"offset": offset, "length": length}
                    recovered += 1
                except (json.JSONDecodeError, ValueError, UnicodeDecodeError):
                    skipped += 1                        # ← torn/corrupt line, skip it
                    print(f"Skipped corrupted line at offset {offset}")
                finally:
                    offset += length                    # ← move forward regardless

        print(f"Recovered {recovered} events from log. Skipped {skipped} corrupted lines.")

    def append(self, body: dict) -> dict:
        """Stamp the event, append to log, update index. Returns full event."""
        event = {
            "id": str(uuid.uuid4()),
            "createdAt": datetime.now(timezone.utc).isoformat(),
            **body,
        }
        line = (json.dumps(event, ensure_ascii=False) + "\n").encode("utf-8")

        with open(self.log_path, "ab") as f:   # ← "ab" = append binary, never overwrites
            offset = f.tell()                  # byte position before writing
            f.write(line)

        self.index[event["id"]] = {"offset": offset, "length": len(line)}
        return event

    def get(self, event_id: str) -> dict | None:
        """Look up index, seek directly to offset, read exactly length bytes."""
        entry = self.index.get(event_id)
        if entry is None:
            return None

        with open(self.log_path, "rb") as f:
            f.seek(entry["offset"])            # ← jump straight to the right line
            line = f.read(entry["length"])     # ← read exactly that many bytes

        return json.loads(line.decode("utf-8"))

    def stats(self) -> dict:
        """Total events and total bytes on disk."""
        total = len(self.index)
        try:
            bytes_ = Path(self.log_path).stat().st_size
        except FileNotFoundError:
            bytes_ = 0
        return {"total": total, "bytes": bytes_}