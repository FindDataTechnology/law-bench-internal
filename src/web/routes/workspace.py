"""Compatibility alias — moved to packs.legal.web.workspace."""
import importlib as _importlib
import sys as _sys

_sys.modules[__name__] = _importlib.import_module("packs.legal.web.workspace")
