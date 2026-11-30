"""cross_ref: one syntax, pure parsing."""

import pytest

from src.bench import cross_ref


def test_local_key_stays_local():
    assert cross_ref.parse_ref("stock:600519", known_domains={"finance"}) == (None, "stock:600519")


def test_qualified_key():
    assert cross_ref.parse_ref("finance/stock:600519", known_domains={"finance"}) == (
        "finance", "stock:600519")


def test_unknown_domain_rejected():
    with pytest.raises(cross_ref.CrossRefError):
        cross_ref.parse_ref("nope/stock:1", known_domains={"finance"})


def test_empty_halves_rejected():
    with pytest.raises(cross_ref.CrossRefError):
        cross_ref.parse_ref("finance/", known_domains={"finance"})
    with pytest.raises(cross_ref.CrossRefError):
        cross_ref.parse_ref("/stock:1", known_domains={"finance"})


def test_format_roundtrip():
    assert cross_ref.format_ref(None, "a:1") == "a:1"
    assert cross_ref.format_ref("finance", "a:1") == "finance/a:1"
