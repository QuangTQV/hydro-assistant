from hydro.services.text import contains_quote, normalize, sparse_weights, term_index, terms


def test_normalize_unifies_unicode_case_and_spaces() -> None:
    decomposed = "Máy   PHÁT\n"
    assert normalize(decomposed) == "máy phát"


def test_terms_include_syllable_bigrams_for_compound_words() -> None:
    counts = terms("Nhiệt độ bạc hướng")
    assert counts["bạc_hướng"] == 1
    assert counts["nhiệt"] == 1


def test_term_index_is_stable_and_31_bit() -> None:
    assert term_index("tuabin") == term_index("tuabin")
    assert 0 <= term_index("tuabin") < 2**31


def test_sparse_weights_saturate_repeated_terms() -> None:
    once = sparse_weights("van")[term_index("van")]
    many = sparse_weights("van van van van van van")[term_index("van")]
    assert once < many < 2.2 * 1.0001


def test_contains_quote_ignores_line_breaks_and_case() -> None:
    assert contains_quote("Bước 1: Kiểm tra\náp lực dầu", "kiểm tra áp lực dầu")
    assert not contains_quote("Bước 1: Kiểm tra áp lực dầu", "kiểm tra áp lực nước")
