import pytest
from data_ops_utils import select_registry_batch


def test_first_batch_is_first_n_symbols():
    batch, start, end = select_registry_batch(["A", "B", "C", "D", "E"], 1, 2)
    assert batch == ["A", "B"]
    assert (start, end) == (1, 2)


def test_next_batch_does_not_repeat_previous_batch():
    symbols = ["A", "B", "C", "D", "E"]
    first, _, first_end = select_registry_batch(symbols, 1, 2)
    second, second_start, second_end = select_registry_batch(symbols, first_end + 1, 2)
    assert first == ["A", "B"]
    assert second == ["C", "D"]
    assert second_start == 3 and second_end == 4
    assert not (set(first) & set(second))


def test_last_batch_is_clamped_to_registry_length():
    batch, start, end = select_registry_batch(["A", "B", "C"], 3, 20)
    assert batch == ["C"]
    assert (start, end) == (3, 3)


def test_empty_registry_returns_empty_batch():
    assert select_registry_batch([], 1, 10) == ([], 0, 0)


def test_invalid_start_or_size_is_rejected():
    with pytest.raises(ValueError):
        select_registry_batch(["A"], 0, 1)
    with pytest.raises(ValueError):
        select_registry_batch(["A"], 1, 0)


def test_sector_breakdown_counts_classified_and_unclassified():
    import pandas as pd
    from data_ops_utils import sector_breakdown
    frame = pd.DataFrame({"sector": ["Financials", "Energy", "Financials", None, "", "None"]})
    counts, unclassified = sector_breakdown(frame)
    assert counts == {"Energy": 1, "Financials": 2}
    assert unclassified == 3


def test_sector_filter_returns_only_selected_sector():
    import pandas as pd
    from data_ops_utils import filter_sector_frame
    frame = pd.DataFrame({"symbol": ["BBCA", "ADRO", "BBRI", "ABBA"],
                          "sector": ["Financials", "Energy", "Financials", None]})
    result = filter_sector_frame(frame, "Financials")
    assert result.symbol.tolist() == ["BBCA", "BBRI"]


def test_sector_filter_can_show_unclassified_or_all():
    import pandas as pd
    from data_ops_utils import filter_sector_frame
    frame = pd.DataFrame({"symbol": ["BBCA", "ADRO", "ABBA"],
                          "sector": ["Financials", "Energy", None]})
    assert filter_sector_frame(frame, "Belum diklasifikasikan").symbol.tolist() == ["ABBA"]
    assert filter_sector_frame(frame, "All").symbol.tolist() == ["BBCA", "ADRO", "ABBA"]

def test_clean_optional_text_converts_nan_to_none():
    import numpy as np
    from data_ops_utils import clean_optional_text
    assert clean_optional_text(np.nan) is None
    assert clean_optional_text(None) is None

def test_clean_optional_text_trims_strings_and_blank_values():
    from data_ops_utils import clean_optional_text
    assert clean_optional_text("  Main  ") == "Main"
    assert clean_optional_text("   ") is None
    assert clean_optional_text("NaN") is None
