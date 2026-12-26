"""Domain-pack registration at the application edge.

``src/bench`` must stay domain-free: it never imports a concrete pack. Pack
modules register asset kinds / checkers as a side effect of import, so the
generic loader lives here and both apps (kernel-only and full legal deployment)
call it once at the edge.

Pack directory names with dashes (``finance-data``) are not importable syntax,
hence ``importlib.import_module``.
"""

from __future__ import annotations

import importlib

# Every pack shipped in this repo. Adding a new domain pack registers it here (or
# through a future manifest-driven dynamic loader) — never inside src/bench and
# never inside legal business route modules.
_INSTALLED_PACK_MODULES = (
    "packs.legal.asset_catalog",
    "packs.legal.checks",
    "packs.finance-data.asset_catalog",
    "packs.finance-data.checks",
    "packs.gov",
    "packs.gov.checks",
    "packs.erp",
)


def register_installed_packs() -> None:
    """Import installed domain packs so their registration side effects run."""
    for module_name in _INSTALLED_PACK_MODULES:
        importlib.import_module(module_name)


register_installed_packs()