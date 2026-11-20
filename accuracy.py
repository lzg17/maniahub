"""Preserve recorded accuracy for calculations and format it for display."""

from decimal import Decimal


OSU_JUDGEMENTS = ("perfect", "great", "good", "ok", "meh", "miss")


def percent_text(value, *, fraction=True):
    decimal = Decimal(str(value))
    if not decimal.is_finite():
        raise ValueError("Expected finite score accuracy.")
    if fraction:
        sign, digits, exponent = decimal.as_tuple()
        decimal = Decimal((sign, digits, exponent + 2))
    if decimal.is_zero():
        return "0.00%"
    if not -20 <= decimal.adjusted() <= 20:
        return f"{decimal}%"
    text = format(decimal, "f")
    whole, _, decimals = text.partition(".")
    return f"{whole}.{decimals.rstrip('0').ljust(2, '0')}%"


def display_percent(value, *, fraction=True):
    percent = Decimal(percent_text(value, fraction=fraction).removesuffix("%"))
    return f"{percent:.2f}%"


def classic_accuracy(statistics, mods):
    codes = {mod.get("acronym") if isinstance(mod, dict) else mod for mod in mods}
    if "CL" not in codes or codes & {"SV2", "V2"}:
        return None
    counts = [statistics.get(key, 0) for key in OSU_JUDGEMENTS]
    if not all(type(count) is int and count >= 0 for count in counts) or not sum(counts):
        return None
    numerator = sum(count * weight for count, weight in zip(counts, (300, 300, 200, 100, 50, 0)))
    return numerator, sum(counts) * 300
