"""Simple JSON file database for competitor-pulse."""
import json
import os

DB_PATH = "data/db.json"

_default = {
    "targets": [],
    "checks": [],
    "snapshots": [],
    "changes": [],
    "groups": [],
}

db: dict = {}


def init_db():
    global db
    os.makedirs("data", exist_ok=True)
    if os.path.exists(DB_PATH):
        with open(DB_PATH) as f:
            loaded = json.load(f)
            db.update(loaded)
    else:
        db.update(_default)
        with open(DB_PATH, "w") as f:
            json.dump(_default, f, indent=2)
    print(f"[db] Loaded {len(db.get('targets', []))} targets, {len(db.get('changes', []))} changes")


def save_db():
    with open(DB_PATH, "w") as f:
        json.dump(db, f, indent=2)
