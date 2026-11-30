#!/usr/bin/env python3
"""Convert a SEMICeu Core Vocabulary TTL into our alignment JSON.

The EU Core vocabularies (Business / Person / Location / Public Organisation)
ship as Turtle. We only need the class/property terms and their English
labels/comments — enough to register the standard and align our entities to it.
`parse_ttl` is pure so it can be tested offline; the CLI fetches nothing (pass
a local file) and writes deterministically.

Run:
    uv run python scripts/fetch_eu_core_vocab.py \\
        --ttl core-public-organisation-ap.ttl --standard EU-Core-Public-Organisation \\
        --namespace http://data.europa.eu/m8g/ --out data/standard_alignment/eu_core_po.json
"""

from __future__ import annotations

import argparse
import json
import re
from pathlib import Path

_TAG = re.compile(r"<[^>]+>")
_LABEL = re.compile(r'rdfs:label\s+"([^"]+)"@en')
_COMMENT = re.compile(r'rdfs:comment\s+"((?:[^"\\]|\\.)*)"@en', re.S)
_DOMAIN = re.compile(r"rdfs:domain\s+(<([^>]+)>|([\w]+:[\w-]+))")
_RANGE = re.compile(r"rdfs:range\s+(<([^>]+)>|([\w]+:[\w-]+))")


def _clean(text: str) -> str:
    return " ".join(_TAG.sub("", text).split())


def _term_id(subject: str, namespace: str) -> str:
    """Local id, sanitized: alignment keys join with '#'/':' so ids cannot carry them."""
    raw = subject[len(namespace):] if subject.startswith(namespace) else subject.rsplit("/", 1)[-1]
    return re.sub(r"[^A-Za-z0-9_.-]", "_", raw)


def _prefixed(match) -> str:
    if match.group(2):
        return match.group(2)
    return match.group(3) or ""


def parse_ttl(text: str, *, namespace: str) -> dict:
    """Classes + properties from a SEMICeu AP TTL. Pure."""
    classes, properties = [], []
    # statements are separated by a '.' at end of line
    for block in re.split(r"\n\s*\n", text):
        head = re.match(r"\s*<([^>]+)>\s+a\s+(owl:Class|owl:ObjectProperty|owl:DatatypeProperty)", block)
        if not head:
            continue
        subject, kind = head.group(1), head.group(2)
        label_m, comment_m = _LABEL.search(block), _COMMENT.search(block)
        label = label_m.group(1) if label_m else _term_id(subject, namespace)
        comment = _clean(comment_m.group(1)) if comment_m else ""
        if kind == "owl:Class":
            classes.append({"id": _term_id(subject, namespace), "label": label, "comment": comment})
        else:
            props = {"id": _term_id(subject, namespace), "label": label, "comment": comment}
            if (m := _DOMAIN.search(block)):
                props["domain"] = _prefixed(m)
            if (m := _RANGE.search(block)):
                props["range"] = _prefixed(m)
            properties.append(props)
    return {"classes": classes, "properties": properties}


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__,
                                 formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--ttl", required=True)
    ap.add_argument("--standard", required=True)
    ap.add_argument("--namespace", required=True)
    ap.add_argument("--source-url", default="")
    ap.add_argument("--edition", default="")
    ap.add_argument("--out", required=True)
    args = ap.parse_args(argv)

    text = Path(args.ttl).read_text(encoding="utf-8")
    parsed = parse_ttl(text, namespace=args.namespace)
    doc = {
        "_provenance": {"source_url": args.source_url, "publisher": "SEMICeu",
                        "edition": args.edition, "license": "CC BY 4.0"},
        "standard": args.standard,
        "namespace": args.namespace,
        "classes": parsed["classes"],
        "properties": parsed["properties"],
    }
    Path(args.out).write_text(json.dumps(doc, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
    print(f"{args.standard}: {len(parsed['classes'])} classes, {len(parsed['properties'])} properties -> {args.out}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
