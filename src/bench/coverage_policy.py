"""Deliberate non-alignment policy: which entity kinds are *intentionally* not
mapped to an external ontology, and why.

Rules (change ``bench-truthful-coverage``, design D2):

1. A kind may be listed only when no public machine-readable ontology exists for
   it. A kind that *has* an ontology but is not aligned is a real gap and must
   stay counted as one.
2. Every entry carries a non-empty reason; a reviewer reads the reasons.
3. The unit of exemption is the **kind**, never a single entity — you cannot
   cherry-pick.
4. Exports (``/standards``, the estate ledger, the console) must return the
   deliberate detail alongside the count, and the unaligned gap must exclude it.

This module is code-owned on purpose: the policy is reviewed in the same diff as
the numbers it changes, and it travels with the image (no runtime file IO).
"""

from __future__ import annotations

#: ``domain key -> {entity kind -> why no external ontology applies}``.
DELIBERATE: dict[str, dict[str, str]] = {
    # Clauses are instances of a statute, not ontology classes; aligning each of
    # ~5000 articles to an external legal ontology is over-alignment. The law
    # level (the unit that has a counterpart in LKIF/Akoma) is aligned.
    "legal": {"clause": "条款是法规实例，逐条对齐外部本体属过度对齐；law 层已对齐"},
    # Accounting primitives have no public machine-readable ontology. UBL has no
    # generic Contract class; warehouses are logistics assets with no standard.
    "erp": {
        "account": "会计科目为平台自建原语，无公开机器可读本体",
        "journal_entry": "记账凭证为平台自建原语，无公开机器可读本体",
        "warehouse": "仓库为物流实体，无公开标准类",
        "agreement": "UBL 无通用 Contract 类（只有合同引用），不对齐",
    },
    # Policy concepts here are platform-curated, not from an external vocabulary.
    "gov": {"concept": "政策概念为平台自建，无外部本体可对齐"},
    # An index is a computed series, not a tradable instrument.
    "finance": {"index": "指数是计算结果，不是可交易工具，不对齐 FIBO 工具类"},
    # fd-observatory is our own data ontology: its families/concepts describe our
    # variables, not entities of an external standard.
    "fd-observatory": {
        "concept": "自建数据本体：概念描述我们的数据变量，无外部本体可对齐",
        "family": "自建数据本体：家族是我们自己的分组，无外部本体可对齐",
    },
}


def reasons_for(domain_key: str) -> dict[str, str]:
    """``kind -> reason`` for a domain; empty when it declares none."""
    return dict(DELIBERATE.get(domain_key) or {})
