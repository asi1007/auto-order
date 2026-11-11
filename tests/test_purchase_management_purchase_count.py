from unittest.mock import Mock

from domain.value_objects.purchase_management import PurchaseManagementItem
from infrastructure.repositories.purchase_management_sheet_repository import SheetsPurchaseManagementRepository


def _build_repository(headers: list[str]):
    mock_worksheet = Mock()
    mock_worksheet.row_values.return_value = headers
    mock_worksheet.row_count = 100
    mock_worksheet.col_count = len(headers)
    mock_worksheet.id = 123
    mock_worksheet.get.side_effect = [
        [["x"]],                      # key column scan
        [[""] * (len(headers) + 1)],  # prev row formulas (none)
    ]

    mock_spreadsheet = Mock()
    mock_spreadsheet.worksheet.return_value = mock_worksheet
    mock_spreadsheet.fetch_sheet_metadata.return_value = {"sheets": []}

    mock_client = Mock()
    mock_client.open_by_url.return_value = mock_spreadsheet

    repository = SheetsPurchaseManagementRepository(
        "dummy.json",
        "https://example.com/sheet",
        sheet_name="仕入管理",
        client=mock_client,
    )
    return repository, mock_worksheet, mock_spreadsheet


def _build_item(purchase_count: int | None) -> PurchaseManagementItem:
    return PurchaseManagementItem(
        purchase_date="2026-09-14",
        order_number="0914-1",
        asin="A1",
        product_name="新商品",
        url="",
        detail="",
        quantity=10,
        purchase_count=purchase_count,
    )


def _repeat_cell_requests(mock_spreadsheet) -> list[dict]:
    requests: list[dict] = []
    for call in mock_spreadsheet.batch_update.call_args_list:
        for request in call[0][0].get("requests", []):
            if "repeatCell" in request:
                requests.append(request["repeatCell"])
    return requests


def test_appends_purchase_count_column_when_missing():
    headers = ["ASIN", "商品名", "購入数"]
    repository, mock_worksheet, _ = _build_repository(headers)

    repository.append(_build_item(1))

    mock_worksheet.update_cell.assert_called_once_with(4, 4, "仕入回数")
    update_values = mock_worksheet.update.call_args[0][1]
    assert update_values[0][3] == 1


def test_writes_purchase_count_into_existing_column():
    headers = ["ASIN", "商品名", "購入数", "仕入回数"]
    repository, mock_worksheet, _ = _build_repository(headers)

    repository.append(_build_item(3))

    mock_worksheet.update_cell.assert_not_called()
    update_values = mock_worksheet.update.call_args[0][1]
    assert update_values[0][3] == 3


def test_first_purchase_paints_product_name_cell_red():
    headers = ["ASIN", "商品名", "購入数", "仕入回数"]
    repository, _, mock_spreadsheet = _build_repository(headers)

    repository.append(_build_item(1))

    painted = [
        r for r in _repeat_cell_requests(mock_spreadsheet)
        if "backgroundColor" in r["cell"]["userEnteredFormat"]
    ]
    assert len(painted) == 1
    target = painted[0]["range"]
    # 商品名は2列目（0-based で 1）
    assert target["startColumnIndex"] == 1
    assert target["endColumnIndex"] == 2
    assert painted[0]["cell"]["userEnteredFormat"]["backgroundColor"]["red"] == 1.0


def test_repeat_purchase_does_not_paint_product_name_cell():
    headers = ["ASIN", "商品名", "購入数", "仕入回数"]
    repository, _, mock_spreadsheet = _build_repository(headers)

    repository.append(_build_item(2))

    assert [
        r for r in _repeat_cell_requests(mock_spreadsheet)
        if "backgroundColor" in r["cell"]["userEnteredFormat"]
    ] == []


def test_unknown_purchase_count_leaves_column_empty_and_no_paint():
    headers = ["ASIN", "商品名", "購入数", "仕入回数"]
    repository, mock_worksheet, mock_spreadsheet = _build_repository(headers)

    repository.append(_build_item(None))

    update_values = mock_worksheet.update.call_args[0][1]
    assert update_values[0][3] == ""
    assert [
        r for r in _repeat_cell_requests(mock_spreadsheet)
        if "backgroundColor" in r["cell"]["userEnteredFormat"]
    ] == []


def test_update_purchase_counts_fills_only_the_purchase_count_column():
    headers = ["ASIN", "商品名", "購入数", "仕入回数"]
    repository, mock_worksheet, mock_spreadsheet = _build_repository(headers)

    repository.update_purchase_counts([(5, 1), (7, 2)])

    update_range = mock_worksheet.update.call_args[0][0]
    update_values = mock_worksheet.update.call_args[0][1]
    # ヘッダーは4行目なのでデータは5行目から。対象外の6行目は空欄
    assert update_range == "D5:D7"
    assert update_values == [[1], [""], [2]]
    # 過去分の書き戻しでは商品名を赤くしない
    assert [
        r for r in _repeat_cell_requests(mock_spreadsheet)
        if "backgroundColor" in r["cell"]["userEnteredFormat"]
    ] == []


def test_update_purchase_counts_does_nothing_without_updates():
    headers = ["ASIN", "商品名", "購入数", "仕入回数"]
    repository, mock_worksheet, _ = _build_repository(headers)

    repository.update_purchase_counts([])

    mock_worksheet.update.assert_not_called()


def test_purchase_count_column_is_formatted_as_a_plain_number():
    """隣の列から日付書式を引き継ぐと 1 が「1899/12/31」と表示されてしまう"""
    headers = ["ASIN", "商品名", "購入数", "仕入回数"]
    repository, _, mock_spreadsheet = _build_repository(headers)

    repository.append(_build_item(2))

    number_formats = [
        r for r in _repeat_cell_requests(mock_spreadsheet)
        if "numberFormat" in r["cell"]["userEnteredFormat"]
    ]
    assert len(number_formats) == 1
    assert number_formats[0]["range"]["startColumnIndex"] == 3
    assert number_formats[0]["range"]["startRowIndex"] == 4
    assert number_formats[0]["cell"]["userEnteredFormat"]["numberFormat"]["pattern"] == "0"
