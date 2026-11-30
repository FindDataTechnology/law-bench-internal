"""GB 32100-2015 USCC validator — pure tests (algorithm per public standard)."""

from __future__ import annotations

from src.bench import gb32100


def test_generated_valid_code_passes():
    # "91350100M000100Y" is a 17-char body; compute its check char and validate.
    body = "91350100M000100Y4"
    code = gb32100.make_uscc(body)
    ok, reason = gb32100.validate_uscc(code)
    assert ok, reason


def test_wrong_check_digit_fails():
    code = gb32100.make_uscc("91350100M000100Y4")
    wrong = code[:17] + ("0" if code[17] != "0" else "1")
    ok, reason = gb32100.validate_uscc(wrong)
    assert not ok and "校验位" in reason


def test_wrong_length_fails():
    ok, reason = gb32100.validate_uscc("91350100M000100Y")
    assert not ok and "18" in reason


def test_illegal_characters_fail():
    for bad in ("I", "O", "S", "V", "Z"):
        body = "9" + bad + "350100M000100Y45"  # 18 chars incl the illegal one
        ok, reason = gb32100.validate_uscc(body)
        assert not ok and "非法字符" in reason


def test_make_uscc_is_consistent_for_many_bodies():
    bodies = [
        "91350100M000100Y4", "91110000MA019CXK1", "91440101MA5D1234X",
        "1234567890ABCDEFG",
    ]
    for b in bodies:
        assert gb32100.validate_uscc(gb32100.make_uscc(b))[0]


def test_lowercase_is_normalized():
    code = gb32100.make_uscc("91350100M000100Y4")
    assert gb32100.validate_uscc(code.lower())[0]
