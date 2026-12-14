"""Пересчёт количества из рецепта в единицы магазина."""
import re
from decimal import Decimal, ROUND_CEILING
from html import unescape


def purchase_quantity(item: dict, amount: Decimal, unit: str = "г", exact: bool = False) -> Decimal | None:
    """Сколько купить в единицах магазина; exact=True — без округления до целых упаковок."""
    def whole(value: Decimal) -> Decimal:
        """Округляет до целых упаковок, если нужно."""
        return value if exact else value.to_integral_value(rounding=ROUND_CEILING)

    if unit == "уп":
        return whole(amount) if item.get("unit") == "шт" else None
    bulk = "кг" if unit == "г" else "л"
    if item.get("unit") == bulk:
        return (amount / 1000).quantize(Decimal("0.01"), rounding=ROUND_CEILING)
    if unit == "мл" and item.get("unit") == "шт":
        volume = re.search(r"\b(\d+(?:[.,]\d+)?)\s*(мл|л)\b", unescape(item["name"]).lower())
        if volume:
            size = Decimal(volume[1].replace(",", ".")) * (1000 if volume[2] == "л" else 1)
            if size > 0:
                return whole(amount / size)
    weight = item.get("weight")
    if item.get("unit") != "шт" or not isinstance(weight, dict):
        return None
    scale = {bulk: 1000, unit: 1}.get(weight.get("unit"))
    value = weight.get("value")
    if scale is None or type(value) not in (int, float):
        return None
    pack = Decimal(str(value)) * scale
    if pack.is_finite() and pack > 0:
        return whole(amount / pack)
    return None
