from __future__ import annotations

from gspread.utils import rowcol_to_a1, a1_range_to_grid_range

from domain.value_objects.purchase_history import PurchaseHistoryItem
from infrastructure.repositories.purchase_history_sheet_repository import SheetsPurchaseHistoryRepository


HEADER_ROW = (
    ["ASIN", "画像", "使用資材", "", "資材名称", "資材発注数", "商品発注数", "初期残数", "発注開始日"]
    + ["URL", "商品名", "詳細", "価格", "ロットサイズ", "LT", "残数", "発注数", "最終発注日"]
    + ["最終発注数量", "発注ポイント", "過去1ヶ月", "現在\n取扱", "発注", "発注数目安", "chatwork文章", "chatwork添付", ""]
    + ["発注資材名称", "注文日", "注文番号", "個数", "残量"]
)


class FakeWorksheet:
    def __init__(self, rows: list[list[str]]) -> None:
        self.rows = [list(r) for r in rows]
        self.row_count = len(self.rows)
        self.added_rows = 0

    def get_all_values(self) -> list[list[str]]:
        return [list(r) for r in self.rows]

    def _grid(self, a1_range: str) -> tuple[int, int, int, int]:
        g = a1_range_to_grid_range(a1_range)
        return g["startRowIndex"], g["endRowIndex"], g["startColumnIndex"], g["endColumnIndex"]

    def get(self, a1_range: str) -> list[list[str]]:
        r0, r1, c0, c1 = self._grid(a1_range)
        return [row[c0:c1] for row in self.rows[r0:r1]]

    def add_rows(self, count: int) -> None:
        self.added_rows += count
        self.row_count += count
        width = len(self.rows[0]) if self.rows else 0
        self.rows.extend([""] * width for _ in range(count))

    def update(self, a1_range: str, values: list[list[str]], **_: object) -> None:
        r0, _r1, c0, _c1 = self._grid(a1_range)
        for offset, value_row in enumerate(values):
            row = self.rows[r0 + offset]
            for col_offset, value in enumerate(value_row):
                row[c0 + col_offset] = value


def _sheet_with_history(existing: list[tuple[str, str, str, str]]) -> FakeWorksheet:
    width = len(HEADER_ROW)
    rows = [[""] * width, list(HEADER_ROW)]
    i0 = HEADER_ROW.index("発注資材名称")
    for name, date, order_number, quantity in existing:
        row = [""] * width
        row[i0 : i0 + 4] = [name, date, order_number, quantity]
        rows.append(row)
    return FakeWorksheet(rows)


def _repository(worksheet: FakeWorksheet) -> SheetsPurchaseHistoryRepository:
    repository = SheetsPurchaseHistoryRepository.__new__(SheetsPurchaseHistoryRepository)
    repository.sheet_url = "https://example.com"
    repository.sheet_name = "使用資材"
    repository.open_worksheet = lambda *_args, **_kwargs: worksheet
    return repository


def _item(material_name: str, quantity: int) -> PurchaseHistoryItem:
    return PurchaseHistoryItem(
        purchase_date="2026-09-21",
        order_number="Y0806-260921001",
        material_name=material_name,
        product_name="现货opp袋",
        url="https://detail.1688.com/offer/589263041549.html",
        detail="12*20(100个)*普通5丝",
        quantity=quantity,
        price=0.022,
    )


class Test購入履歴の追記列:
    """購入履歴の書き込み範囲を Z:AD と直書きしていたため、個数（AE列）が空のまま記録された。

    2026-09-21 の OPP袋3 50,000枚（Y0806-260921001）で発覚。
    個数が空の行は latest_quantity_by_material() から落ちるため、
    「前回いくつ発注したか」が参照できなくなる。
    """

    def test_個数まで書き込む(self) -> None:
        worksheet = _sheet_with_history([("サンクスカード", "2026-08-28", "Y0806-260828001", "50000")])
        _repository(worksheet).append(_item("OPP袋3", 50000))

        i0 = HEADER_ROW.index("発注資材名称")
        assert worksheet.rows[3][i0 : i0 + 5] == ["OPP袋3", "2026-09-21", "Y0806-260921001", "50000", ""]

    def test_資材名称など左側の列は汚さない(self) -> None:
        worksheet = _sheet_with_history([])
        _repository(worksheet).append(_item("OPP袋3", 50000))

        i0 = HEADER_ROW.index("発注資材名称")
        assert all(cell == "" for cell in worksheet.rows[2][:i0])

    def test_列が右へずれても個数に書き込む(self) -> None:
        shifted = ["余分な列1", "余分な列2"] + HEADER_ROW
        worksheet = FakeWorksheet([[""] * len(shifted), shifted])
        _repository(worksheet).append(_item("OPP袋3", 50000))

        i0 = shifted.index("発注資材名称")
        assert worksheet.rows[2][i0 : i0 + 5] == ["OPP袋3", "2026-09-21", "Y0806-260921001", "50000", ""]

    def test_書き込んだ個数を前回発注量として読み戻せる(self) -> None:
        worksheet = _sheet_with_history([])
        repository = _repository(worksheet)
        repository.append(_item("OPP袋3", 50000))

        assert repository.latest_quantity_by_material()["OPP袋3"] == 50000
