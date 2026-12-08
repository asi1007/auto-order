from collections.abc import Callable, Mapping
from decimal import Decimal, ROUND_HALF_UP
from math import isfinite
import re
from typing import TypeGuard

from domain.value_objects.balance import Balance
from sales_data.infrastructure.sheets.layout import find_column

BALANCE_UNAVAILABLE = "イーウー利用可能残高：取得できず"
REORDER_DAYS = 72
TARGET_INVENTORY_HEADER = "目標売上在庫日数"
DAILY_SALES_HEADER = "週平均2周分"
UNIT_COST_HEADER = "原価"
REQUIRED_HEADERS = (
    "ASIN", "商品名", "発注量目安", DAILY_SALES_HEADER, UNIT_COST_HEADER,
    TARGET_INVENTORY_HEADER,
)


def format_balance_summary(fetch_balance: Callable[[], Balance]) -> str:
    try:
        balance = fetch_balance()
    except Exception:
        return BALANCE_UNAVAILABLE
    return f"イーウー利用可能残高：{balance.cny:,.2f}元 ／ JPY口座 {balance.jpy:,.0f}円"


def place_order_estimate_after_balance(balance: str, candidates: str) -> tuple[str, str]:
    summary, separator, details = candidates.partition("\n\n")
    if separator and summary.startswith("合計発注目安額"):
        return f"{balance} → {summary}", details
    return balance, candidates


def build_candidate_description(
    rows: list[list[object]], *, held_products: Mapping[str, str] | None = None
) -> tuple[int, str]:
    holds = held_products or {}
    headers, *products = rows
    asin_column = find_column(headers, "ASIN") - 1
    name_column = find_column(headers, "商品名") - 1
    quantity_column = find_column(headers, "発注量目安") - 1
    sales_column = find_column(headers, DAILY_SALES_HEADER) - 1
    cost_column = find_column(headers, UNIT_COST_HEADER) - 1
    inventory_column = find_column(headers, TARGET_INVENTORY_HEADER) - 1
    lines: list[str] = []
    held_details: dict[str, str] = {}
    total = 0
    priced_count = 0

    for row in products:
        asin = _cell(row, asin_column)
        if not isinstance(asin, str) or not re.fullmatch(r"[A-Z0-9]{10}", asin):
            continue
        days = _cell(row, inventory_column)
        is_held = asin in holds
        if not is_held and (not _is_number(days) or days > REORDER_DAYS):
            continue
        name = str(_cell(row, name_column) or holds.get(asin) or asin)
        quantity = _cell(row, quantity_column)
        sales = _cell(row, sales_column)
        amount = _order_amount(quantity, _cell(row, cost_column))
        line = _format_product_line(asin, name, quantity, sales, amount, days)
        if is_held:
            held_details.setdefault(asin, line)
            continue
        lines.append(line)
        if amount is not None:
            total += amount
            priced_count += 1

    held_lines = [
        held_details.get(asin) or _format_product_line(asin, name, None, None, None, None)
        for asin, name in holds.items()
    ]
    held_section = "\n\n保留中\n" + "\n".join(held_lines) if held_lines else ""
    if not lines:
        return 0, "該当商品なし" + held_section
    if not priced_count:
        summary = "合計発注目安額 未算出"
    else:
        summary = f"合計発注目安額 ¥{total:,}"
        missing_count = len(lines) - priced_count
        if missing_count:
            summary += f"（算出できた{priced_count}商品の小計、{missing_count}商品は金額未算出）"
    return len(lines), "\n".join([summary, "", *lines]) + held_section


def _format_product_line(
    asin: str, name: str, quantity: object, sales: object, amount: int | None, days: object
) -> str:
    link_label = name.replace("\n", " ").replace("[", "［").replace("]", "］")
    amount_label = f"発注額 ¥{amount:,}" if amount is not None else "発注額未算出"
    inventory_label = "目標売上在庫日数未取得"
    if _is_number(days):
        inventory_label = f"目標売上在庫 {days:.1f}日".replace(".0日", "日")
    return (
        f"- [{link_label}](https://www.amazon.co.jp/dp/{asin})"
        f"｜{_quantity_label(quantity)}｜{_daily_sales_label(sales)}"
        f"｜{_order_days_label(quantity, sales)}｜{amount_label}｜{inventory_label}"
    )


def _order_amount(quantity: object, cost: object) -> int | None:
    if not _is_number(quantity) or quantity < 0 or not _is_number(cost) or cost < 0:
        return None
    amount = Decimal(str(quantity)) * Decimal(str(cost))
    return int(amount.quantize(Decimal("1"), rounding=ROUND_HALF_UP))


def _order_days_label(quantity: object, sales: object) -> str:
    if not _is_number(quantity) or quantity < 0 or not _is_number(sales) or sales <= 0:
        return "発注日数算出不可"
    days = Decimal(str(quantity)) / Decimal(str(sales))
    rounded = days.quantize(Decimal("0.1"), rounding=ROUND_HALF_UP)
    return f"発注{rounded.normalize():f}日分"


def _daily_sales_label(value: object) -> str:
    if not _is_number(value):
        return "販売数未取得"
    rounded = Decimal(str(value)).quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)
    return f"{rounded.normalize():f}個/日"


def _cell(row: list[object], column: int) -> object:
    return row[column] if column < len(row) else None


def _is_number(value: object) -> TypeGuard[int | float]:
    return type(value) in (int, float) and isfinite(value)


def _quantity_label(value: object) -> str:
    if _is_number(value):
        return f"{value}個"
    if value in (None, ""):
        return "数量未設定"
    return "数量要確認"
