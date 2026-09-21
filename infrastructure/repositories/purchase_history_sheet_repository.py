from __future__ import annotations

from infrastructure.repositories.base_sheets_repository import BaseSheetsRepository
from domain.value_objects.purchase_history import PurchaseHistoryItem
from usecases.last_orders import LastOrder, build_last_orders
from gspread.utils import rowcol_to_a1


HISTORY_HEADERS = ("発注資材名称", "注文日", "注文番号", "個数", "残量")
HISTORY_FIRST_HEADER = HISTORY_HEADERS[0]


class SheetsPurchaseHistoryRepository(BaseSheetsRepository):
    def __init__(self, credentials_file: str, sheet_url: str, sheet_name: str = "使用資材", client=None):
        super().__init__(credentials_file=credentials_file, client=client)
        self.sheet_url = sheet_url
        self.sheet_name = sheet_name

    def last_orders(self) -> dict[str, LastOrder]:
        return build_last_orders(self._history_rows())

    def latest_quantity_by_material(self) -> dict[str, int]:
        return {name: last_order.quantity for name, last_order in self.last_orders().items()}

    def _history_rows(self) -> list[tuple[str, str, str, str]]:
        worksheet = self.open_worksheet(self.sheet_url, self.sheet_name)
        data = worksheet.get_all_values()
        if len(data) < 2:
            return []

        headers = [str(h).strip() for h in data[1]]
        indices = [headers.index(name) for name in ("発注資材名称", "注文日", "注文番号", "個数")]
        return [
            tuple(str(row[i]) for i in indices)
            for row in data[2:]
            if len(row) > max(indices)
        ]

    def append(self, item: PurchaseHistoryItem) -> None:
        worksheet = self.open_worksheet(self.sheet_url, self.sheet_name)
        data = worksheet.get_all_values()
        if len(data) < 2:
            raise Exception("シートに列名がありません（2行目にヘッダーが必要です）")

        headers = [str(h).strip() for h in data[1]]
        start_col_idx, end_col_idx_inclusive = self._find_history_column_span(headers)
        header_slice = headers[start_col_idx : end_col_idx_inclusive + 1]

        start_row = 3
        has_existing_rows = worksheet.row_count >= start_row
        range_values = (
            worksheet.get(self._block_range(start_col_idx, end_col_idx_inclusive, start_row, worksheet.row_count))
            if has_existing_rows
            else []
        )

        last_filled_offset = -1
        for idx, row in enumerate(range_values):
            if any(str(cell).strip() for cell in row):
                last_filled_offset = idx

        target_row = start_row + last_filled_offset + 1
        if target_row > worksheet.row_count:
            worksheet.add_rows(target_row - worksheet.row_count)

        value_by_header = {
            "購入日": item.purchase_date,
            "注文日": item.purchase_date,
            "注文番号": item.order_number,
            "発注資材名称": item.material_name,
            "商品名": item.product_name,
            "URL": item.url,
            "詳細": item.detail,
            "数量": str(item.quantity),
            "発注数": str(item.quantity),
            "個数": str(item.quantity),
            "価格": str(item.price),
            "単価": str(item.price),
        }

        row_values = []
        for header_name in header_slice:
            matched = ""
            for key, value in value_by_header.items():
                if key and key in header_name:
                    matched = value
                    break
            row_values.append(matched)

        worksheet.update(self._block_range(start_col_idx, end_col_idx_inclusive, target_row, target_row), [row_values])

    @staticmethod
    def _find_history_column_span(headers: list[str]) -> tuple[int, int]:
        # 列位置を直書きすると、左側に列が増えたときに黙って別の列へ書き込む。
        # 2026-09-21 に個数（AE列）が範囲外になり、発注ログの個数が空で記録された。
        if HISTORY_FIRST_HEADER not in headers:
            raise Exception(f"購入履歴の列が見つかりません: {HISTORY_FIRST_HEADER}")
        indices = [headers.index(name) for name in HISTORY_HEADERS if name in headers]
        return min(indices), max(indices)

    @staticmethod
    def _block_range(start_col_idx: int, end_col_idx_inclusive: int, start_row: int, end_row: int) -> str:
        start_a1 = rowcol_to_a1(start_row, start_col_idx + 1)
        end_a1 = rowcol_to_a1(end_row, end_col_idx_inclusive + 1)
        return f"{start_a1}:{end_a1}"
