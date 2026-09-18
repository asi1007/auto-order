from unittest.mock import Mock

from domain.value_objects.purchase_management import PurchaseManagementItem
from infrastructure.repositories.purchase_management_sheet_repository import SheetsPurchaseManagementRepository


def _build_repository(headers: list[str], previous_row: list[str]):
    worksheet = Mock()
    worksheet.row_values.return_value = headers
    worksheet.row_count = 100
    worksheet.col_count = 200
    worksheet.id = 123
    worksheet.get.side_effect = [
        [["x"]],           # 最終行の走査
        [previous_row],    # 直前行（数式）
    ]
    worksheet.update = Mock()
    worksheet.add_rows = Mock()

    spreadsheet = Mock()
    spreadsheet.worksheet.return_value = worksheet
    spreadsheet.fetch_sheet_metadata.return_value = {"sheets": []}
    spreadsheet.batch_update = Mock()

    client = Mock()
    client.open_by_url.return_value = spreadsheet

    repository = SheetsPurchaseManagementRepository(
        "dummy.json",
        "https://example.com/sheet",
        sheet_name="仕入管理",
        client=client,
    )
    return repository, spreadsheet


def _copied_columns(spreadsheet) -> set[int]:
    columns: set[int] = set()
    for call in spreadsheet.batch_update.call_args_list:
        for request in call[0][0]["requests"]:
            copy_paste = request.get("copyPaste")
            if not copy_paste:
                continue
            destination = copy_paste["destination"]
            columns.update(range(destination["startColumnIndex"], destination["endColumnIndex"]))
    return columns


def _item(**overrides) -> PurchaseManagementItem:
    values = dict(
        purchase_date="2026-09-18",
        order_number="Y0806-260918001",
        asin="B0HK4BHLQG",
        product_name="ヘアバンド",
        url="https://detail.1688.com/offer/1.html",
        detail="",
        quantity=10,
        image_text="",
        remark_text="",
        delivery_category="",
        selling_price=None,
        unit_price=None,
        total_price=None,
        material_name="",
    )
    values.update(overrides)
    return PurchaseManagementItem(**values)


def test_画像が空でも直前行の画像はコピーしない():
    headers = ["ASIN", "画像", "状態"]
    previous_row = [
        "B0GSLDK2DJ",
        '=HYPERLINK("https://www.amazon.co.jp/dp/B0GSLDK2DJ", IMAGE("https://example.com/a.jpg"))',
        "=A5",
    ]
    repository, spreadsheet = _build_repository(headers, previous_row)

    repository.append(_item())

    assert 1 not in _copied_columns(spreadsheet)


def test_導出列は直前行からコピーする():
    headers = ["ASIN", "画像", "状態"]
    previous_row = [
        "B0GSLDK2DJ",
        '=HYPERLINK("https://www.amazon.co.jp/dp/B0GSLDK2DJ", IMAGE("https://example.com/a.jpg"))',
        "=A5",
    ]
    repository, spreadsheet = _build_repository(headers, previous_row)

    repository.append(_item())

    assert 2 in _copied_columns(spreadsheet)


def test_購入先が空でも直前行の仕入先URLはコピーしない():
    headers = ["ASIN", "購入先", "状態"]
    previous_row = [
        "B0GSLDK2DJ",
        '=HYPERLINK("https://detail.1688.com/offer/999.html", "前の商品")',
        "=A5",
    ]
    repository, spreadsheet = _build_repository(headers, previous_row)

    repository.append(_item(url=""))

    assert 1 not in _copied_columns(spreadsheet)
