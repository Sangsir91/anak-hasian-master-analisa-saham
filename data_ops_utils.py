"""Pure helpers for safe sequential EOD batching."""
from __future__ import annotations
from typing import Sequence, TypeVar

T = TypeVar("T")

def select_registry_batch(symbols: Sequence[T], start_position: int, batch_size: int) -> tuple[list[T], int, int]:
    """Return a 1-based inclusive start/end batch without repeating earlier batches.

    `start_position` is 1-based. The returned end position is inclusive.
    An empty registry returns ([], 0, 0).
    """
    values = list(symbols)
    if not values:
        return [], 0, 0
    if start_position < 1 or start_position > len(values):
        raise ValueError("start_position di luar rentang registry")
    if batch_size < 1:
        raise ValueError("batch_size harus minimal 1")
    start_idx = start_position - 1
    end_idx = min(start_idx + batch_size, len(values))
    return values[start_idx:end_idx], start_position, end_idx


def sector_breakdown(frame, sector_column: str = "sector") -> tuple[dict[str, int], int]:
    """Return classified sector counts and unclassified row count.

    Missing values are never guessed or assigned to a sector.
    """
    if sector_column not in frame.columns:
        return {}, len(frame)
    values = frame[sector_column].astype("string").str.strip()
    valid = values.notna() & values.ne("") & ~values.str.lower().isin(["none", "nan", "null"])
    counts = values[valid].value_counts().sort_index().astype(int).to_dict()
    return counts, int((~valid).sum())


def filter_sector_frame(frame, selected_sector: str, sector_column: str = "sector"):
    """Filter a frame by sector; accepts 'All' and 'Belum diklasifikasikan'."""
    if selected_sector == "All":
        return frame.copy()
    if sector_column not in frame.columns:
        return frame.iloc[0:0].copy()
    values = frame[sector_column].astype("string").str.strip()
    valid = values.notna() & values.ne("") & ~values.str.lower().isin(["none", "nan", "null"])
    if selected_sector == "Belum diklasifikasikan":
        return frame[~valid].copy()
    return frame[valid & values.eq(selected_sector)].copy()

def clean_optional_text(value):
    """Normalize nullable spreadsheet values to TEXT or Python None.

    Pandas may keep blank Excel cells as float NaN even after DataFrame.where(..., None).
    Passing that NaN to PostgreSQL COALESCE against a TEXT column causes a type mismatch.
    """
    import pandas as pd

    if value is None:
        return None
    try:
        if pd.isna(value):
            return None
    except (TypeError, ValueError):
        pass
    text_value = str(value).strip()
    if not text_value or text_value.lower() in {"nan", "none", "null", "<na>"}:
        return None
    return text_value
