from collections import defaultdict
from dataclasses import dataclass
from decimal import Decimal
import re
import unicodedata
from urllib.parse import urlsplit

from domain.value_objects.purchase_info_sheet import PurchaseInfoItem


@dataclass(frozen=True)
class ExportLine:
    order: str
    asin: str
    url: str
    spec: str
    quantity: int
    unit_price: Decimal | None
    freight: Decimal | None
    goods_total: Decimal | None
    settled: bool
    quoted_freight: Decimal | None = None


@dataclass(frozen=True)
class SalesCost:
    domestic_yen: Decimal | None
    yen_per_cny: Decimal | None


@dataclass(frozen=True)
class Comparison:
    kind: str
    order: str
    asin: str
    status: str
    actual: Decimal | None = None
    expected: Decimal | None = None
    detail: str = ""


def _normal(value: str) -> str:
    return re.sub(r"\s+", "", unicodedata.normalize("NFKC", value)).casefold()


def _supplier_key(url: str, spec: str) -> tuple[str, str]:
    parsed = urlsplit(url.strip())
    return (parsed.netloc.casefold() + parsed.path.rstrip("/"), _normal(spec))


def _match_supplier(line: ExportLine, suppliers: list[PurchaseInfoItem]) -> PurchaseInfoItem | None:
    key = _supplier_key(line.url, line.spec)
    candidates = [
        source for source in suppliers
        if (not line.asin or line.asin == source.asin)
        and (line.url or line.asin) and _supplier_key(source.purchase_url, source.color_size_spec if line.spec else "")[1] == key[1]
        and (not line.url or _supplier_key(source.purchase_url, "")[0] == key[0])
    ]
    return candidates[0] if len(candidates) == 1 else None


def _agreed_total(values: list[Decimal | None]) -> Decimal | None:
    unique = {value for value in values if value is not None}
    return unique.pop() if len(unique) == 1 else None


def _compare_unit_price(
    line: ExportLine, item: PurchaseInfoItem | None, group: list[ExportLine]
) -> Comparison:
    asin = item.asin if item else line.asin
    if item is None:
        return Comparison("単価", line.order, asin, "特定不可", line.unit_price, detail=line.spec)
    price = line.unit_price
    total = _agreed_total([entry.goods_total for entry in group])
    if line.settled:
        if len(group) == 1 and total is not None:
            price = total / line.quantity
        elif total is None or any(entry.unit_price is None for entry in group) or sum(
            entry.unit_price * entry.quantity for entry in group if entry.unit_price is not None
        ) != total:
            return Comparison("単価", line.order, asin, "配賦不可", detail=line.spec)
    expected = Decimal(str(item.get_best_price(line.quantity)))
    if price is None or expected <= 0:
        return Comparison("単価", line.order, asin, "単価なし", price, expected or None, line.spec)
    status = "一致" if abs(price - expected) < Decimal("0.005") else "差異"
    if not line.settled:
        status = f"提出{status}"
    return Comparison("単価", line.order, asin, status, price, expected, line.spec)


def _selling_quantity(line: ExportLine, item: PurchaseInfoItem) -> Decimal:
    return Decimal(line.quantity * item.sales_units_per_purchase_unit) / max(item.quantity_per_item, 1)


def _compare_freight_order(
    group: list[ExportLine], matches: list[PurchaseInfoItem | None]
) -> Comparison | tuple[str, str, Decimal, Decimal, tuple[str, str]]:
    order = group[0].order
    known = {item.asin for item in matches if item}
    asin = next(iter(known)) if len(known) == 1 else ""
    if not all(line.settled for line in group):
        return Comparison("国内送料", order, asin, "未決済", _agreed_total([line.quoted_freight for line in group]),
                          detail="実績未確定。表示額は提出運賃（注文合計・元）")
    freight = _agreed_total([line.freight for line in group])
    if freight is None:
        return Comparison("国内送料", order, asin, "送料なし", detail="確定送料が空欄か注文明細で不一致")
    if len(group) != 1 or matches[0] is None:
        return Comparison("国内送料", order, asin, "配賦不可", freight, detail="注文合計（元）。明細・ASIN別配賦の根拠なし")
    item = matches[0]
    return order, item.asin, freight, _selling_quantity(group[0], item), _supplier_key(item.purchase_url, item.color_size_spec)


def audit(
    lines: list[ExportLine], suppliers: list[PurchaseInfoItem], sales_costs: dict[str, SalesCost]
) -> list[Comparison]:
    orders: dict[str, list[ExportLine]] = defaultdict(list)
    for line in lines:
        if line.quantity <= 0:
            raise ValueError(f"発注数量が不正です: {line.order}")
        orders[line.order].append(line)

    unit_results: list[Comparison] = []
    freight_results: list[Comparison] = []
    freights: dict[str, list[tuple[str, Decimal, Decimal, tuple[str, str]]]] = defaultdict(list)
    for group in orders.values():
        matches = [_match_supplier(line, suppliers) for line in group]
        unit_results.extend(_compare_unit_price(line, item, group) for line, item in zip(group, matches, strict=True))
        freight = _compare_freight_order(group, matches)
        if isinstance(freight, Comparison):
            freight_results.append(freight)
        else:
            order, asin, amount, quantity, key = freight
            freights[asin].append((order, amount, quantity, key))

    for asin, items in freights.items():
        order = ", ".join(item[0] for item in items)
        sale = sales_costs.get(asin)
        if len({item[3] for item in items}) != 1 or len({
            _supplier_key(source.purchase_url, source.color_size_spec)
            for source in suppliers if source.asin == asin and source.supplier_priority is None
        }) > 1:
            freight_results.append(Comparison("国内送料", order, asin, "配賦不可", detail="複数部材の送料とセット数の配賦要確認"))
            continue
        amount = sum(item[1] for item in items)
        quantity = sum(item[2] for item in items)
        if sale is None or sale.domestic_yen is None or (amount != 0 and not sale.yen_per_cny):
            freight_results.append(Comparison("国内送料", order, asin, "比較値なし", amount / quantity,
                                               sale.domestic_yen if sale else None, "実績は元/販売単位"))
            continue
        actual = amount * (sale.yen_per_cny or Decimal(1)) / quantity
        status = "一致" if abs(actual - sale.domestic_yen) < Decimal("0.01") else "差異"
        freight_results.append(Comparison("国内送料", order, asin, status, actual, sale.domestic_yen, "円/販売単位"))
    return unit_results + freight_results
