from __future__ import annotations

from dataclasses import dataclass
from decimal import Decimal, InvalidOperation
from typing import Protocol

from gspread.utils import rowcol_to_a1
from sales_data.domain.value_objects.import_tax import import_tax
from sales_data.infrastructure.sheets.cost_keys import (
    LOWEST_CURRENCY_KEY, LOWEST_PRICE_KEY, LOWEST_URL_KEY, SUPPLIER_CURRENCY_KEY,
    SUPPLIER_LOCAL_PRICE_KEY, SUPPLIER_PRICE_KEY, SUPPLIER_URL_KEY, TAX_KEY,
)

from domain.value_objects.negotiated_cost import NegotiatedCost
from usecases.yp_weekly_audit import _supplier_key

Row = tuple[int, list]


@dataclass(frozen=True)
class CostChanges:
    management: dict[str, float]
    sales: dict[str, float]


class CostRepository(Protocol):
    def plan(self, deal: NegotiatedCost) -> CostChanges: ...
    def write(self, changes: CostChanges) -> None: ...


def column(headers: list[str], label: str) -> int:
    columns = [i for i, h in enumerate(headers) if h.strip() == label]
    if len(columns) != 1:
        raise ValueError(f"列が一意ではありません: {label}")
    return columns[0]


@dataclass(frozen=True)
class CostRow:
    headers: list[str]
    number: int
    values: list

    def cell(self, key: str) -> str:
        i = column(self.headers, key)
        return str(self.values[i]).strip() if i < len(self.values) else ""

    def amount(self, key: str) -> Decimal:
        try:
            value = Decimal(self.cell(key).replace(",", ""))
        except InvalidOperation as exc:
            raise ValueError(f"{key} は数値である必要があります。数式は上書きしません") from exc
        if not value.is_finite():
            raise ValueError(f"異常値: {key}")
        return value

    def changes(self, prices: dict[str, Decimal]) -> dict[str, float]:
        return {
            rowcol_to_a1(self.number, column(self.headers, key) + 1): float(value)
            for key, value in prices.items() if self.amount(key) != value
        }


def plan_cost(deal: NegotiatedCost, management_headers: list[str], lots: list[Row],
              sales_headers: list[str], sales: list[Row]) -> CostChanges:
    history = [CostRow(management_headers, n, row) for n, row in lots]
    history = [r for r in history if r.cell("ASIN") == deal.asin]
    matches = [r for r in history if r.cell("注文番号") == deal.order_number]
    if len(matches) != 1 or matches[0].number != max(r.number for r in history):
        raise ValueError("仕入管理の該当注文が重複・未登録、または後続ロットがあります")
    lot = matches[0]
    if lot.amount("購入数") != deal.quantity or lot.cell("通貨") != "CNY":
        raise ValueError("注文の購入数または通貨が違います")
    targets = [CostRow(sales_headers, n, row) for n, row in sales]
    targets = [r for r in targets if r.cell("ASIN_SELL") == deal.asin]
    if len(targets) != 1:
        raise ValueError("売上/日の対象行を特定できません")
    target = targets[0]
    source = lot.cell("購入先")
    if not source or "\n" in source or any(
        _supplier_key(target.cell(key), "") != _supplier_key(source, "")
        for key in (LOWEST_URL_KEY, SUPPLIER_URL_KEY)
    ):
        raise ValueError("仕入管理の購入先と売上/日の仕入先・最安購入先を確認してください")
    if any(target.cell(key) != "CNY" for key in (LOWEST_CURRENCY_KEY, SUPPLIER_CURRENCY_KEY)):
        raise ValueError("売上/日の通貨が違います")
    yen = deal.yen(lot.amount("現地価格"), lot.amount("購入価格"))
    tax = import_tax(float(yen))
    if tax is None:
        raise ValueError("税額を算出できません")
    return CostChanges(
        lot.changes({"現地価格": deal.unit, "購入価格": yen}),
        target.changes({SUPPLIER_LOCAL_PRICE_KEY: deal.unit, SUPPLIER_PRICE_KEY: yen,
                        LOWEST_PRICE_KEY: yen, TAX_KEY: Decimal(str(tax))}),
    )


def sync_cost(deal: NegotiatedCost, repository: CostRepository, *, apply: bool) -> CostChanges:
    changes = repository.plan(deal)
    if apply and (changes.management or changes.sales):
        repository.write(changes)
        remaining = repository.plan(deal)
        if remaining.management or remaining.sales:
            raise RuntimeError("割引後の金額を再照合できません。発注や記録を繰り返さず差分を確認してください")
    return changes
