"""Capability Registry (Blueprint 6.7): capabilities/registry.json is tracked in git."""
import json
import time
from pathlib import Path

REQUIRED = ("name", "version", "status", "source", "spec", "native_modules", "tests", "independence")
STATUSES = {"built", "verified", "integrated", "retired"}


class CapabilityRegistry:
    def __init__(self, path="capabilities/registry.json"):
        self.path = Path(path)

    def all(self):
        try:
            return json.loads(self.path.read_text()).get("capabilities", [])
        except (OSError, ValueError):
            return []

    def get(self, name):
        return next((c for c in self.all() if c.get("name") == name), None)

    def upsert(self, entry):
        missing = [k for k in REQUIRED if k not in entry]
        if missing:
            raise ValueError(f"missing fields: {missing}")
        if entry["status"] not in STATUSES:
            raise ValueError("invalid status")
        entry = {**entry, "updated": time.strftime("%Y-%m-%d")}
        items = [c for c in self.all() if c.get("name") != entry["name"]] + [entry]
        self.path.parent.mkdir(parents=True, exist_ok=True)
        self.path.write_text(json.dumps({"capabilities": sorted(items, key=lambda c: c["name"])}, indent=1,
                                        ensure_ascii=False) + "\n")
        return entry
