from __future__ import annotations

import logging
from itertools import zip_longest

from gspread.utils import ValueRenderOption, rowcol_to_a1

from domain.services.purchase_count import PurchaseRecord, resolve_purchase_date
from infrastructure.repositories.base_sheets_repository import BaseSheetsRepository


logger = logging.getLogger(__name__)


class SheetsPurchaseCountHistoryRepository(BaseSheetsRepository):
    MANAGEMENT_HEADER_ROW = 4
    ARCHIVE_SHEET_NAME = "過去仕入れログ"
    ARCHIVE_HEADER_ROW = 1
    ASIN_HEADER = "ASIN"
    # 「過去仕入れログ」は行によって値が1列左にずれており、ステータス列に購入日が入っている行がある。
    # 実在しうる日付シリアルを先頭から探すことで、どちらの並びでも購入日を拾う。
    ARCHIVE_DATE_HEADERS = ("ステータス", "購入日")
    MANAGEMENT_DATE_HEADERS = ("購入日",)

    def __init__(
        self,
        credentials_file: str,
        sheet_url: str,
        management_sheet_name: str,
        client=None,
        archive_sheet_name: str | None = None,
    ):
        super().__init__(credentials_file=credentials_file, client=client)
        self._spreadsheet = self.client.open_by_url(sheet_url)
        self._management_sheet_name = management_sheet_name
        self._archive_sheet_name = archive_sheet_name or self.ARCHIVE_SHEET_NAME

    def load(self) -> list[PurchaseRecord]:
        # 在庫切れ行は「過去仕入れログ」へアーカイブされるため、両方を見ないと回数が巻き戻る。
        archived = self.load_archived()
        current = [record for _, record in self.load_management_rows()]
        return archived + current

    def load_archived(self) -> list[PurchaseRecord]:
        rows = self._read_rows(
            self._archive_sheet_name, self.ARCHIVE_HEADER_ROW, self.ARCHIVE_DATE_HEADERS
        )
        return [record for _, record in rows]

    def load_management_rows(self) -> list[tuple[int, PurchaseRecord]]:
        return self._read_rows(
            self._management_sheet_name, self.MANAGEMENT_HEADER_ROW, self.MANAGEMENT_DATE_HEADERS
        )

    def _read_rows(
        self, sheet_name: str, header_row: int, date_headers: tuple[str, ...]
    ) -> list[tuple[int, PurchaseRecord]]:
        worksheet = self._open_worksheet(sheet_name)
        if worksheet is None:
            return []

        headers = [str(h).strip() for h in worksheet.row_values(header_row)]
        asin_column = self._find_column(headers, self.ASIN_HEADER)
        date_columns = [self._find_column(headers, name) for name in date_headers]
        date_columns = [c for c in date_columns if c is not None]
        if asin_column is None or not date_columns:
            logger.warning("「%s」に ASIN 列または購入日 列がありません", sheet_name)
            return []

        columns = self._fetch_columns(worksheet, header_row, [asin_column] + date_columns)
        return self._to_rows(columns[0], columns[1:], first_row=header_row + 1)

    def _open_worksheet(self, sheet_name: str):
        try:
            return self._spreadsheet.worksheet(sheet_name)
        except Exception as e:
            logger.warning("仕入回数の集計対象シートを開けませんでした（%s）: %s", sheet_name, e)
            return None

    def _fetch_columns(self, worksheet, header_row: int, column_indexes: list[int]) -> list[list]:
        start_row = header_row + 1
        last_row = int(worksheet.row_count)
        ranges = [self._column_range(start_row, last_row, index) for index in column_indexes]
        # 購入日は表示形式が月日だけの列があるため、必ず未整形（シリアル値）で取る。
        fetched = worksheet.batch_get(ranges, value_render_option=ValueRenderOption.unformatted)
        return [list(fetched[i]) if i < len(fetched) else [] for i in range(len(column_indexes))]

    @staticmethod
    def _column_range(start_row: int, last_row: int, column_index: int) -> str:
        start_a1 = rowcol_to_a1(start_row, column_index + 1)
        end_a1 = rowcol_to_a1(max(last_row, start_row), column_index + 1)
        return f"{start_a1}:{end_a1}"

    @classmethod
    def _to_rows(
        cls, asin_values: list, date_columns: list[list], *, first_row: int
    ) -> list[tuple[int, PurchaseRecord]]:
        rows: list[tuple[int, PurchaseRecord]] = []
        for offset, cells in enumerate(zip_longest(asin_values, *date_columns, fillvalue=[])):
            asin = cls._first_cell(cells[0])
            if not asin:
                continue
            purchase_date = resolve_purchase_date([cls._first_cell(cell) for cell in cells[1:]])
            rows.append((first_row + offset, PurchaseRecord(asin=asin, purchase_date=purchase_date)))
        return rows

    @staticmethod
    def _first_cell(cell) -> str:
        if not cell:
            return ""
        return str(cell[0]).strip()

    @staticmethod
    def _find_column(headers: list[str], header_name: str) -> int | None:
        for index, name in enumerate(headers):
            if name == header_name:
                return index
        return None
