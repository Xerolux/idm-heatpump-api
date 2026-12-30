"""Passive heating counter diagnostics. Never correct a controller reading."""

from collections.abc import Mapping
from math import isfinite


def compare_heat(
    current: Mapping[str, float], baseline: Mapping[str, float] | None = None
) -> dict[str, float]:
    """Compare kWh readings, or gains between two paired observations.

    Percentages are relative to Modbus heating. Analytics totals span all
    operating modes. Heating COP uses only the heating-mode electricity.
    """
    fields = (
        "modbus",
        "web",
        "defrost",
        "analytics",
        "electric",
        "heating",
        "heating_electric",
        "total",
        "meter",
    )
    values: dict[str, float] = {}
    for key in fields:
        end = current.get(key)
        start = 0.0 if baseline is None else baseline.get(key)
        if end is None or start is None or isinstance(end, bool) or isinstance(start, bool):
            continue
        if isfinite(end) and isfinite(start) and 0 <= start <= end:
            values[key] = end - start
    result = {f"{key}_kwh": round(value, 5) for key, value in values.items()}
    for key, reference in (
        ("web", "modbus"),
        ("meter", "total"),
        ("heating", "modbus"),
        ("analytics", "modbus"),
    ):
        if key in values and reference in values:
            diff = values[key] - values[reference]
            result[f"{key}_minus_{reference}_kwh"] = round(diff, 5)
            if values[reference] > 0:
                result[f"{key}_vs_{reference}_pct"] = round(100 * diff / values[reference], 5)
    if baseline is not None:
        for key, denominator in (("analytics", "electric"), ("heating", "heating_electric")):
            if key in values and values.get(denominator, 0) > 0:
                result[f"{key}_cop"] = round(values[key] / values[denominator], 4)
    return result
