"""Copy the pages of the two Python web editions into this folder, where the Go program takes them from.

Run it after changing a page in study_tracker.py or study_tracker_vista.py:   python go/pages/sync.py
(The tests check that the copies are the same as the originals.)
"""
import importlib.util
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent.parent


def page_of(script):
    spec = importlib.util.spec_from_file_location(script.stem, script)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module.PAGE


def pages():
    return {"minimal.html": page_of(ROOT / "study_tracker.py"), "vista.html": page_of(ROOT / "study_tracker_vista.py")}


if __name__ == "__main__":
    for name, text in pages().items():
        (HERE / name).write_bytes(text.encode("utf-8"))
        print("wrote", HERE / name)
