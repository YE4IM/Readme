#!/usr/bin/env python3
"""Changelog entry point for the shared release-document checker."""

import importlib.util
import sys
from pathlib import Path

TARGET = Path(__file__).resolve().parents[2] / "releases" / "scripts" / "check-release-docs.py"


def _load_shared():
    spec = importlib.util.spec_from_file_location("_shared_check_release_docs", str(TARGET))
    if spec is None or spec.loader is None:
        raise ImportError(f"cannot load {TARGET}")
    saved = {
        key: globals().get(key)
        for key in ("__name__", "__file__", "__doc__", "__package__", "__loader__", "__spec__")
    }
    module = sys.modules.get(saved["__name__"])
    globals()["__name__"] = spec.name
    globals()["__file__"] = str(TARGET)
    try:
        if module is not None and module.__dict__ is globals():
            spec.loader.exec_module(module)
        else:
            code = spec.loader.get_code(spec.name)
            if code is None:
                raise ImportError(f"cannot load code for {TARGET}")
            exec(code, globals())
    finally:
        for key, value in saved.items():
            if value is None:
                globals().pop(key, None)
            else:
                globals()[key] = value


_load_shared()

if __name__ == "__main__":
    raise SystemExit(main())
