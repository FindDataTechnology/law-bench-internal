#!/usr/bin/env python3
"""Extract ISO 20022 message structure (ids + top-level elements) from XSDs.

ISO 20022 publishes the message schemas free of charge; we store **structure
only** — message id, root element and the first level of child element names —
never the full schema text (same rule as UBL: reference, do not embed).

Run:
    uv run python scripts/fetch_iso20022.py --out data/standard_alignment/iso20022_messages.json \\
        pain.001.001.09.xsd pacs.008.001.08.xsd camt.053.001.08.xsd
"""

from __future__ import annotations

import argparse
import json
import re
import xml.etree.ElementTree as ET
from pathlib import Path

XS = "{http://www.w3.org/2001/XMLSchema}"


def parse_xsd(text: str, *, message_id: str) -> dict:
    """Pure: one XSD text -> {id, root, top_level_elements}. No schema text kept."""
    root = ET.fromstring(text)
    doc = root.find(f"{XS}element")
    if doc is None:
        raise ValueError("schema has no top-level xs:element")
    root_name = doc.get("name", "")
    types = {t.get("name"): t for t in root.findall(f"{XS}complexType") if t.get("name")}

    def _children(elem):
        return [c.get("name") for c in elem.iter(f"{XS}element") if c.get("name")]

    # ISO schemas wrap the message: <element name="Document" type="Document"/> and
    # the Document type holds one message element (e.g. CstmrCdtTrfInitn).
    doc_type = types.get(doc.get("type") or "")
    message_name, top = "", []
    if doc_type is not None:
        inner = doc_type.find(f".//{XS}element")
        if inner is not None:
            message_name = inner.get("name") or ""
            inner_type = types.get(inner.get("type") or "")
            if inner_type is not None:
                top = _children(inner_type)
    if not top:
        top = _children(doc)
    return {"id": message_id, "root": root_name, "message": message_name,
            "top_level_elements": top}


def message_id_from_filename(path: Path) -> str:
    m = re.match(r"([a-z]+\.\d{3}\.\d{3}\.\d{2})", path.name)
    if not m:
        raise ValueError(f"not an ISO 20022 message schema name: {path.name}")
    return m.group(1)


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__,
                                 formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("xsd", nargs="+")
    ap.add_argument("--out", required=True)
    args = ap.parse_args(argv)

    messages = []
    for name in args.xsd:
        p = Path(name)
        parsed = parse_xsd(p.read_text(encoding="utf-8"),
                           message_id=message_id_from_filename(p))
        parsed["source_url"] = f"https://www.iso20022.org/sites/default/files/documents/messages/{p.name.split('.')[0]}/schemas/{p.name}"
        messages.append(parsed)
    doc = {
        "_provenance": {
            "publisher": "ISO 20022 (iso20022.org)",
            "license_note": "ISO 20022 message schemas are published free of charge for use; "
                            "this file stores structure (ids, element names) only, not schema text.",
            "fetched_at": "2026-12-01",
        },
        "standard": "ISO-20022",
        "messages": messages,
    }
    Path(args.out).write_text(json.dumps(doc, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
    for m in messages:
        print(f"{m['id']}: root={m['root']} elements={len(m['top_level_elements'])}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
