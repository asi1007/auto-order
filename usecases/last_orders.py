from __future__ import annotations

import unicodedata
from dataclasses import dataclass


HistoryRow = tuple[str, str, str, str]

NAME_WIDTH = 20


@dataclass(frozen=True)
class LastOrder:
    material_name: str
    order_date: str
    quantity: int
    order_number: str


def build_last_orders(history_rows: list[HistoryRow]) -> dict[str, LastOrder]:
    # 注文日は「9/17」「2026-07-29」が混在していて日付順に並べられない。
    # ログは発注のたびに末尾へ追記されるため、行の並び順を新しさとして扱う。
    last_orders: dict[str, LastOrder] = {}
    for material_name, order_date, order_number, quantity in history_rows:
        name = str(material_name).strip()
        number = str(order_number).strip()
        count = _to_quantity(quantity)
        if not name or not number or count is None:
            continue
        last_orders[name] = LastOrder(
            material_name=name,
            order_date=str(order_date).strip(),
            quantity=count,
            order_number=number,
        )
    return last_orders


def format_last_orders(last_orders: dict[str, LastOrder], material_names: list[str]) -> str:
    names = [str(name).strip() for name in material_names if str(name).strip()] or list(last_orders)
    lines = [_format_line(name, last_orders.get(name)) for name in names]
    return "\n".join(lines)


def _format_line(material_name: str, last_order: LastOrder | None) -> str:
    label = _pad(material_name, NAME_WIDTH)
    if last_order is None:
        return f"{label} 前回 なし"
    return f"{label} 前回 {last_order.order_date}  {last_order.quantity:,}（{last_order.order_number}）"


def _pad(text: str, width: int) -> str:
    # 資材名称に全角が混ざるため、文字数で揃えると桁がずれる
    return text + " " * max(width - _display_width(text), 1)


def _display_width(text: str) -> int:
    return sum(2 if unicodedata.east_asian_width(ch) in "WF" else 1 for ch in text)


def _to_quantity(value: str) -> int | None:
    text = str(value).strip().replace(",", "")
    if not text:
        return None
    try:
        return int(float(text))
    except ValueError:
        return None
