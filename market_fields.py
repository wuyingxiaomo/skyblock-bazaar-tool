"""Display and range rules shared by the four market tables."""

import math

UNIT_SCALE = {"默认": 1, "k": 1_000, "m": 1_000_000, "b": 1_000_000_000}


def parse_limit(text, unit="默认"):
    """An explicit suffix takes precedence over the unit selected in the UI."""
    text = str(text).strip().lower()
    if not text:
        return None
    if text[-1] in "kmb":
        text, unit = text[:-1], text[-1]
    value = float(text) * UNIT_SCALE.get(unit, 1)
    if not math.isfinite(value):
        raise ValueError("请输入有限的数字")
    return value


def format_number(value, unit="默认"):
    if value is None:
        return "-"
    scaled = value / UNIT_SCALE.get(unit, 1)
    if 0 < abs(scaled) < 0.005:
        return f"{scaled:.3g}"
    return f"{scaled:,.2f}".rstrip("0").rstrip(".")


def filter_market(rows, sources, bounds, has_auction):
    """Read Tk variables once per column, not once per market row."""
    bazaar = sources.get("bazaar", True)
    auction = has_auction and sources.get("auction", True)
    if not (bazaar or auction):
        return []
    active = []
    for key, low, high, unit in bounds:
        if not (auction if key == "item_ah" else bazaar):
            continue
        try:
            low, high = parse_limit(low, unit), parse_limit(high, unit)
        except ValueError:
            # Older settings can contain malformed entries; the editor flags them.
            continue
        if low is not None or high is not None:
            active.append((key, low, high))

    result = []
    for row in rows:
        if not (auction if row.get("item_ah") is not None else bazaar):
            continue
        for key, low, high in active:
            value = row.get(key)
            if value is None or (low is not None and value < low) or (high is not None and value > high):
                break
        else:
            result.append(row)
    return result


def sort_market(rows, key, reverse):
    """Always put unavailable metrics after real values, including zero."""
    present, missing = [], []
    for row in rows:
        (missing if row.get(key) is None else present).append(row)
    present.sort(key=lambda row: row[key], reverse=reverse)
    rows[:] = present + missing
