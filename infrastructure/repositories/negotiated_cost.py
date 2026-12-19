from __future__ import annotations

from gspread import Worksheet
from gspread.utils import ValueInputOption, ValueRenderOption, rowcol_to_a1
from sales_data.infrastructure.sheets.layout import DATE_LABEL_ROW, FIRST_VALUE_ROW

from domain.value_objects.negotiated_cost import NegotiatedCost
from infrastructure.repositories.purchase_management_sheet_repository import SheetsPurchaseManagementRepository
from usecases.negotiated_cost import CostChanges, Row, column, plan_cost


def _read_target(ws: Worksheet, asin: str, key: str, header_row: int, first: int) -> tuple[list[str], list[Row]]:
    headers = ws.row_values(header_row)
    ids = ws.col_values(column(headers, key) + 1)
    numbers = [n for n, value in enumerate(ids, 1) if n >= first and str(value).strip() == asin]
    if not numbers:
        raise ValueError(f"{ws.title}に該当商品がありません")
    ranges = [f"A{n}:{rowcol_to_a1(n, len(headers))}" for n in numbers]
    rows = ws.batch_get(ranges, value_render_option=ValueRenderOption.formula)
    if len(rows) != len(numbers) or any(len(block) != 1 for block in rows):
        raise RuntimeError(f"{ws.title}の取得結果を確認できません")
    return headers, [(n, block[0]) for n, block in zip(numbers, rows)]


def _write_prices(ws: Worksheet, updates: dict[str, float]) -> None:
    if updates:
        ws.batch_update([{"range": a1, "values": [[price]]} for a1, price in updates.items()],
                        value_input_option=ValueInputOption.raw)


class SheetsCostRepository:
    def __init__(self, management: Worksheet, sales: Worksheet) -> None:
        self.management = management
        self.sales = sales

    def plan(self, deal: NegotiatedCost) -> CostChanges:
        header = SheetsPurchaseManagementRepository.HEADER_ROW
        management = _read_target(self.management, deal.asin, "ASIN", header, header + 1)
        sales = _read_target(self.sales, deal.asin, "ASIN_SELL", DATE_LABEL_ROW, FIRST_VALUE_ROW)
        return plan_cost(deal, *management, *sales)

    def write(self, changes: CostChanges) -> None:
        _write_prices(self.management, changes.management)
        _write_prices(self.sales, changes.sales)
