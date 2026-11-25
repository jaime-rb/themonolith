from app.engines.exercise.normalization import normalize_answer


def test_normalize_case_whitespace_and_trailing_punctuation():
    assert normalize_answer("  Never Have I Seen.  ") == "never have i seen"


def test_normalize_typographic_apostrophes():
    assert normalize_answer("It\u2019s") == "it's"
    assert normalize_answer("DON\u2019T") == "don't"


def test_normalize_internal_punctuation_is_preserved():
    assert normalize_answer("it's") != normalize_answer("its")


def test_normalize_empty_values():
    assert normalize_answer(None) == ""
    assert normalize_answer("   ") == ""
