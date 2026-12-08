from unittest.mock import patch, Mock
import pytest
from domain.value_objects.purchase_info_sheet import PurchaseInfoItem, PurchaseInfoSheet
from domain.value_objects.sales_sheet import SalesItem, SalesSheet
from domain.services.order_merge_service import OrderMergeService
from infrastructure.purchase_management_recorder import _to_purchase_management_items_by_asin
from infrastructure.repositories.purchase_info_sheet_repository import SheetsPurchaseInfoSheetRepository


def test_split_pack_orders_bags_and_records_sales_sets() -> None:
    item = PurchaseInfoItem('ASIN', 'valve', 'https://detail.1688.com/offer/679543361577.html', '12個袋', 1, 4.18, {}, sales_units_per_purchase_unit=3)
    orders = OrderMergeService().merge(SalesSheet([SalesItem('ASIN', 1002)]), PurchaseInfoSheet([item]))
    assert orders[0].form_quantity == 334
    assert float(orders[0].unit_price_for_form) == 4.18
    with patch('infrastructure.purchase_management_recorder.convert_cny_to_jpy', side_effect=lambda n:n*24):
        record = _to_purchase_management_items_by_asin(orders, order_number='order')[0]
    assert record.quantity == 1002
    assert record.unit_price == pytest.approx(4.18 / 3)
    assert record.quantity * record.unit_price == pytest.approx(1396.12)


def test_split_pack_rounds_up_whole_bag() -> None:
    item = PurchaseInfoItem('ASIN', 'valve', 'u', '12個袋', 1, 4.18, {}, sales_units_per_purchase_unit=3)
    orders = OrderMergeService().merge(SalesSheet([SalesItem('ASIN', 1000)]), PurchaseInfoSheet([item]))
    assert orders[0].order_quantity == 334
    with patch('infrastructure.purchase_management_recorder.convert_cny_to_jpy', return_value=33):
        record = _to_purchase_management_items_by_asin(orders, order_number='order')[0]
    assert record.quantity == 1002


def test_repository_reads_split_yield_by_header_even_after_discount_columns() -> None:
    ws=Mock();ws.get_all_values.return_value=[[''],['ASIN','Col2','Col3','URL','題名','色・サイズ等指定','1商品辺り発注数','Col8','Col9','ASIN','最低数量','価格','100個以上','1仕入単位から作れる商品数'],['ASIN','','','u','valve','12個袋','1','','','','1','4.18','','3']]
    client=Mock();client.open_by_url.return_value.worksheet.return_value=ws
    item=SheetsPurchaseInfoSheetRepository('x',client=client).read('url').items[0]
    assert item.sales_units_per_purchase_unit == 3
    assert '1仕入単位から作れる商品数' not in item.bulk_discounts
