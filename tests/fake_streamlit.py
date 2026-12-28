"""Minimal fake of the streamlit API so app.py can be smoke-executed without streamlit installed."""
import types, sys, contextlib


class SS(dict):
    __getattr__ = dict.get

    def __setattr__(self, k, v):
        self[k] = v


class Ctx:
    def __enter__(self): return self
    def __exit__(self, *a): return False
    def __getattr__(self, n): return make(n)


CALLS = []


def make(name):
    def f(*a, **k):
        CALLS.append(name)
        if name == "columns":
            n = a[0] if isinstance(a[0], int) else len(a[0])
            return [Ctx() for _ in range(n)]
        if name == "tabs":
            return [Ctx() for _ in a[0]]
        if name in ("expander", "container", "spinner", "form"):
            return Ctx()
        if name == "radio" or name == "selectbox":
            opts = a[1] if len(a) > 1 else k.get("options")
            i = k.get("index", 0) or 0
            return list(opts)[i] if opts else None
        if name == "multiselect":
            return k.get("default", [])
        if name in ("checkbox",):
            return k.get("value", False)
        if name in ("button", "download_button"):
            return False
        if name in ("text_area",):
            return a[1] if len(a) > 1 else ""
        if name == "number_input":
            return k.get("value", 0)
        if name == "date_input":
            return k.get("value")
        if name == "file_uploader":
            return None
        if name == "dataframe":
            return types.SimpleNamespace(selection=types.SimpleNamespace(rows=[0]))
        return Ctx()
    return f


def install():
    m = types.ModuleType("streamlit")
    m.session_state = SS()
    m.sidebar = Ctx()
    m.cache_data = lambda *a, **k: (lambda f: f)
    m.rerun = lambda: None
    m.__getattr__ = lambda n: make(n)
    sys.modules["streamlit"] = m
    return m
