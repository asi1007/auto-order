from collections import Counter, defaultdict
from decimal import Decimal, ROUND_HALF_UP

from sales_data.domain.value_objects.purchase_yield import PurchaseYield

from domain.value_objects.purchase_info_sheet import PurchaseInfoItem, PurchaseInfoSheet
from usecases.yp_weekly_audit import ExportLine, _agreed_total, _compare_unit_price, _supplier_key


def _round_lot(quantity: Decimal) -> int:
    step = Decimal(10) ** max(0, quantity.adjusted() - 1)
    if quantity >= 30 * step:
        step *= 5
    rounded = (quantity / step).to_integral_value(rounding=ROUND_HALF_UP)
    return max(1, int(rounded * step))


def _request_quantities(history: list[dict], requested: int, usual: int | None) -> list[int]:
    if usual is None:
        counts = Counter(row["quantity"] for row in history).most_common(2)
        if not counts or counts[0][1] < 2 or (len(counts) > 1 and counts[0][1] == counts[1][1]):
            return []
        usual = counts[0][0]
    if usual <= 0:
        raise ValueError("通常発注量は仕入単位の正の整数で指定してください")
    double = _round_lot(Decimal(usual) * 2)
    half = _round_lot(Decimal(usual) / 2)
    return list(dict.fromkeys([usual, double, half, requested]))


def _history(item: PurchaseInfoItem, lines: list[ExportLine]) -> tuple[list[dict], list[str]]:
    orders: dict[str, list[ExportLine]] = defaultdict(list)
    for line in lines:
        orders[line.order].append(line)
    target = _supplier_key(item.purchase_url, item.color_size_spec)
    history, unconfirmed = [], []
    for number, group in orders.items():
        matches = [line for line in group if (not line.asin or line.asin == item.asin)
                   and _supplier_key(line.url, line.spec) == target]
        if not matches:
            continue
        if len(matches) != 1 or not all(line.settled and line.quantity > 0 for line in group):
            unconfirmed.append(number)
            continue
        line = matches[0]
        price = _compare_unit_price(line, item, group).actual
        if price is None or price <= 0:
            unconfirmed.append(number)
            continue
        history.append({
            "order": number, "quantity": line.quantity,
            "submitted_unit": line.unit_price, "paid_unit": price,
            "mixed": len(group) > 1,
            "submitted_freight": _agreed_total([row.quoted_freight for row in group]),
            "paid_freight": _agreed_total([row.freight for row in group]),
        })
    return history, unconfirmed


def _quote(quantity: int, reference: Decimal, unit: Decimal | None, freight: Decimal | None) -> dict | None:
    if freight is not None and (unit is None or not freight.is_finite() or freight < 0):
        raise ValueError("送料は見積単価と併せて0以上の金額を指定してください")
    if unit is None:
        return None
    if not unit.is_finite() or unit <= 0:
        raise ValueError("見積単価は正の金額を指定してください")
    goods = unit * quantity
    return {
        "unit": unit, "goods": goods, "goods_saving": reference - goods,
        "freight": freight, "including_freight": goods + freight if freight is not None else None,
    }


def compare_supplier_prices(
    sheet: PurchaseInfoSheet, asin: str, quantity: int, lines: list[ExportLine],
    *, quote: Decimal | None = None, freight: Decimal | None = None, usual: int | None = None,
) -> dict:
    sources = sheet.get_order_items_by_asin(asin)
    if len(sources) != 1:
        raise ValueError("現行の仕入明細を1件に絞れません。仕入情報の優先度と部材を確認してください")
    item = sources[0]
    if not item.purchase_url.strip() or not item.color_size_spec.strip():
        raise ValueError("仕入先URLまたは規格が未登録です")
    if quantity <= 0 or item.quantity_per_item <= 0:
        raise ValueError("販売数と1商品当たり発注数は正の整数が必要です")
    units = PurchaseYield(item.sales_units_per_purchase_unit).purchase_quantity(quantity, item.quantity_per_item)
    price = Decimal(str(item.get_best_price(units)))
    if not price.is_finite() or price <= 0:
        raise ValueError("仕入情報の単価を確認してください")
    history, unconfirmed = _history(item, lines)
    paid = [entry["paid_unit"] for entry in history]
    return {
        "product": f"https://www.amazon.co.jp/dp/{asin}", "supplier": item.purchase_url,
        "spec": item.color_size_spec, "sales_quantity": quantity, "purchase_quantity": units,
        "sheet_unit": price, "sheet_total": price * units,
        "settled_orders": len(history), "settled_quantity": sum(row["quantity"] for row in history),
        "min_paid_unit": min(paid, default=None), "max_paid_unit": max(paid, default=None),
        "at_least_requested": sum(row["quantity"] >= units for row in history),
        "below_sheet_orders": [row["order"] for row in history if row["paid_unit"] < price],
        "reduced_at_settlement": [row["order"] for row in history
                                  if row["submitted_unit"] is not None and row["paid_unit"] < row["submitted_unit"]],
        "request_quantities": _request_quantities(history, units, usual),
        "quote": _quote(units, price * units, quote, freight),
        "unconfirmed_orders": unconfirmed, "history": history,
    }
