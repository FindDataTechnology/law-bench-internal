"""GB 32100-2015 统一社会信用代码（USCC）校验 —— 公开定义的算法实现。

国家工商/信用代码是公开规则：18 位，第 18 位为校验码，字符集与加权取模算法
均为标准公开内容（不是任何专有目录）。本模块只实现该校验，不含任何"目录正文"。

字符集：0-9 A-Z 去掉 I O S V Z（共 31 个）。
权重（第 1..17 位）：1,3,9,27,19,26,16,17,20,29,25,13,8,24,10,30,28。
校验值 = 31 - (Σ value(ci)*Wi mod 31)；若得 31 则 0；第 18 位须等于 charset[校验值]。

纯函数：无网络、无 I/O。
"""

from __future__ import annotations

#: 31 个合法字符（顺序即其数值）。
CHARSET = "0123456789ABCDEFGHJKLMNPQRTUWXY"
#: 第 1..17 位的权重。
WEIGHTS = (1, 3, 9, 27, 19, 26, 16, 17, 20, 29, 25, 13, 8, 24, 10, 30, 28)
_VALUE = {c: i for i, c in enumerate(CHARSET)}


def _check_char(first17: str) -> str:
    total = sum(_VALUE[c] * w for c, w in zip(first17, WEIGHTS))
    v = 31 - (total % 31)
    if v == 31:
        v = 0
    return CHARSET[v]


def validate_uscc(code: str) -> tuple[bool, str]:
    """Return ``(ok, reason)`` for a USCC.

    ``ok`` False with a human reason on: wrong length, illegal character, or
    check-digit mismatch. Never trusts the caller's claims about the body.
    """
    if not isinstance(code, str) or len(code) != 18:
        return False, "长度必须为 18 位"
    bad = [c for c in code.upper() if c not in _VALUE]
    if bad:
        return False, f"含非法字符：{''.join(sorted(set(bad)))}（不允许 I O S V Z）"
    code = code.upper()
    expected = _check_char(code[:17])
    if code[17] != expected:
        return False, f"校验位不匹配：期望 {expected}，实际 {code[17]}"
    return True, "ok"


def make_uscc(first17: str) -> str:
    """Compute the 18th check char for a given body (used by tests/fixtures)."""
    first17 = first17.upper()
    for c in first17:
        if c not in _VALUE:
            raise ValueError(f"body contains illegal char {c!r}")
    return first17 + _check_char(first17)
