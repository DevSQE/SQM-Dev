"""Local persistence: one JSON file next to the app (real data only; sample data is never saved; pictures from import files are not saved).
Photos added by hand are saved as files in data/photos."""
import hashlib, io, json, os, shutil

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


def _photo_path(key):
    return os.path.join(os.path.dirname(PATH), "photos", hashlib.sha1(key.encode("utf-8")).hexdigest() + ".jpg")


def shrink_photo(raw):
    """Any picture -> upright JPEG of at most 1600 px. Raises when it is not a picture."""
    from PIL import Image, ImageOps
    with Image.open(io.BytesIO(raw)) as im:
        im = ImageOps.exif_transpose(im).convert("RGB")
        im.thumbnail((1600, 1600))
        out = io.BytesIO()
        im.save(out, "JPEG", quality=85)
    return out.getvalue()


def save_photo(key, data):
    os.makedirs(os.path.dirname(_photo_path(key)), exist_ok=True)
    with open(_photo_path(key), "wb") as f:
        f.write(data)


def load_photo(key):
    try:
        with open(_photo_path(key), "rb") as f:
            return f.read()
    except OSError:
        return None


def delete_photo(key):
    try:
        os.remove(_photo_path(key))
    except OSError:
        pass


def wipe():
    shutil.rmtree(os.path.join(os.path.dirname(PATH), "photos"), ignore_errors=True)
    try:
        os.remove(PATH)
    except OSError:
        pass
