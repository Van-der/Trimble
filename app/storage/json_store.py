"""Shutdown snapshot persistence.

Scope note: this writes **on shutdown only**. A crash between snapshots loses
the session, and that is a stated tradeoff rather than an oversight -- spec 6
calls persistence preferred, not mandatory.

The production shape would be a dirty flag set under the product lock plus a
single background writer that debounce-flushes outside the critical section.
It is deliberately not built here: snapshotting synchronously on every write
would funnel every writer through one file and defeat the per-product locking
the whole design rests on.

The write itself is atomic -- temp file plus ``os.replace`` -- so a crash
mid-write cannot leave a corrupted state file behind.
"""
import json
import os
from pathlib import Path


class JsonStore:
    def __init__(self, path: str | Path):
        self.path = Path(path)
        self.dirty = False

    def mark_dirty(self) -> None:
        self.dirty = True

    def save(self, products: dict, reservations: dict) -> None:
        tmp = self.path.with_suffix(self.path.suffix + ".tmp")
        payload = {"products": products, "reservations": reservations}
        tmp.write_text(json.dumps(payload, indent=2), encoding="utf-8")
        os.replace(tmp, self.path)  # atomic on POSIX and Windows
        self.dirty = False

    def load(self) -> tuple[dict, dict] | None:
        if not self.path.exists():
            return None
        data = json.loads(self.path.read_text(encoding="utf-8"))
        return data.get("products", {}), data.get("reservations", {})
