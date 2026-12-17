"""Runtime paths for source and PyInstaller builds."""

import json
import os
import sys
import tempfile


SOURCE_DIR = os.path.dirname(os.path.abspath(__file__))
RESOURCE_DIR = getattr(sys, "_MEIPASS", SOURCE_DIR) if getattr(sys, "frozen", False) else SOURCE_DIR

if getattr(sys, "frozen", False):
    BASE_DIR = os.path.dirname(os.path.abspath(sys.executable))
else:
    BASE_DIR = SOURCE_DIR

DATA_DIR = os.path.join(BASE_DIR, "bazaar_config")


def ensure_data_dir():
    os.makedirs(DATA_DIR, exist_ok=True)


def write_settings(path, settings):
    """Replace a page's settings only after the whole JSON file has been written."""
    ensure_data_dir()
    content = json.dumps(settings, ensure_ascii=False, indent=2)
    temp = tempfile.NamedTemporaryFile(mode="w", encoding="utf-8", dir=os.path.dirname(path),
                                       prefix=".settings_", delete=False)
    try:
        with temp:
            temp.write(content)
        os.replace(temp.name, path)
    finally:
        if os.path.exists(temp.name):
            os.unlink(temp.name)


def resource_path(*parts):
    return os.path.join(RESOURCE_DIR, *parts)


def data_path(*parts):
    return os.path.join(DATA_DIR, *parts)
