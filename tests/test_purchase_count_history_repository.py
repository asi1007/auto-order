from unittest.mock import Mock

from domain.services.purchase_count import PurchaseRecord
from infrastructure.repositories.purchase_count_history_sheet_repository import (
    SheetsPurchaseCountHistoryRepository,
)


def _worksheet(headers: list[str], asin_values, date_values, row_count: int = 50):
    worksheet = Mock()
    worksheet.row_values.return_value = headers
    worksheet.row_count = row_count
    worksheet.batch_get.return_value = [asin_values, date_values]
    return worksheet


def _build_repository(worksheets: dict[str, Mock]):
    spreadsheet = Mock()
    spreadsheet.worksheet.side_effect = lambda name: worksheets[name]

    client = Mock()
    client.open_by_url.return_value = spreadsheet

    return SheetsPurchaseCountHistoryRepository(
        "dummy.json",
        "https://example.com/sheet",
        management_sheet_name="仕入管理",
        client=client,
    )


def test_loads_records_from_archive_and_management_sheets():
    worksheets = {
        "過去仕入れログ": _worksheet(
            ["備考", "行番号", "画像", "ASIN", "商品名", "ステータス", "購入日"],
            [["A1"], ["A2"]],
            [[45000], [45010]],
        ),
        "仕入管理": _worksheet(
            ["ASIN", "商品名", "購入日"],
            [["A1"], ["A3"]],
            [[45100], [45200]],
        ),
    }

    records = _build_repository(worksheets).load()

    assert records == [
        PurchaseRecord(asin="A1", purchase_date="45000"),
        PurchaseRecord(asin="A2", purchase_date="45010"),
        PurchaseRecord(asin="A1", purchase_date="45100"),
        PurchaseRecord(asin="A3", purchase_date="45200"),
    ]


def test_skips_rows_without_asin():
    worksheets = {
        "過去仕入れログ": _worksheet(["ASIN", "購入日"], [[""], ["A2"]], [[45000], [45010]]),
        "仕入管理": _worksheet(["ASIN", "購入日"], [], []),
    }

    records = _build_repository(worksheets).load()

    assert records == [PurchaseRecord(asin="A2", purchase_date="45010")]


def test_keeps_row_with_missing_purchase_date():
    worksheets = {
        "過去仕入れログ": _worksheet(["ASIN", "購入日"], [["A1"], ["A2"]], [[45000]]),
        "仕入管理": _worksheet(["ASIN", "購入日"], [], []),
    }

    records = _build_repository(worksheets).load()

    assert records == [
        PurchaseRecord(asin="A1", purchase_date="45000"),
        PurchaseRecord(asin="A2", purchase_date=""),
    ]


def test_missing_archive_sheet_does_not_stop_loading_management_sheet():
    management = _worksheet(["ASIN", "購入日"], [["A1"]], [[45000]])

    spreadsheet = Mock()

    def _worksheet_by_name(name: str):
        if name == "仕入管理":
            return management
        raise Exception("WorksheetNotFound")

    spreadsheet.worksheet.side_effect = _worksheet_by_name
    client = Mock()
    client.open_by_url.return_value = spreadsheet

    repository = SheetsPurchaseCountHistoryRepository(
        "dummy.json",
        "https://example.com/sheet",
        management_sheet_name="仕入管理",
        client=client,
    )

    assert repository.load() == [PurchaseRecord(asin="A1", purchase_date="45000")]


def test_management_rows_carry_their_sheet_row_numbers():
    worksheets = {
        "過去仕入れログ": _worksheet(["ASIN", "購入日"], [], []),
        "仕入管理": _worksheet(["ASIN", "購入日"], [["A1"], [""], ["A3"]], [[45000], [], [45200]]),
    }

    rows = _build_repository(worksheets).load_management_rows()

    # ヘッダーは4行目なのでデータは5行目から。ASIN が空の6行目は飛ばす
    assert rows == [
        (5, PurchaseRecord(asin="A1", purchase_date="45000")),
        (7, PurchaseRecord(asin="A3", purchase_date="45200")),
    ]


def test_archived_rows_shifted_by_one_column_still_yield_purchase_date():
    """過去仕入れログは行により値が1列ずれており、ステータス列に購入日が入っている"""
    archive = Mock()
    archive.row_values.return_value = ["ASIN", "ステータス", "購入日"]
    archive.row_count = 50
    archive.batch_get.return_value = [
        [["A1"], ["A2"]],
        [["在庫無し"], [45853]],       # ステータス列（ずれた行では購入日）
        [[45741], ["#REF! ()"]],      # 購入日列（ずれた行では買付完了日やエラー）
    ]

    worksheets = {"過去仕入れログ": archive, "仕入管理": _worksheet(["ASIN", "購入日"], [], [])}

    records = _build_repository(worksheets).load()

    assert records == [
        PurchaseRecord(asin="A1", purchase_date="45741"),
        PurchaseRecord(asin="A2", purchase_date="45853"),
    ]
