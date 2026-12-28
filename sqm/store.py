"""Local persistence: one JSON file next to the app (real data only; sample data is never saved; photos are not saved)."""
import json, os

PATH = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "data", "sqm_data.json")


def load():
    try:
        with open(PATH, encoding="utf-8") as f:
            o = json.load(f)
        return o.get("data"), o.get("settings"), o.get("notes", {})
    except Exception:
        return None, None, {}


def save(data, settings, notes):
    if data.get("meta", {}).get("sample"):
        return  # sample data is demo only: never persisted
    os.makedirs(os.path.dirname(PATH), exist_ok=True)
    clean = {k: ([{kk: vv for kk, vv in r.items() if kk != "_photo"} for r in v] if isinstance(v, list) else v) for k, v in data.items()}
    with open(PATH, "w", encoding="utf-8") as f:
        json.dump(dict(data=clean, settings=settings, notes=notes), f, ensure_ascii=False)


def wipe():
    try:
        os.remove(PATH)
    except OSError:
        pass
