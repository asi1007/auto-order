from unittest.mock import Mock

from domain.services.order_merge_service import OrderMergeService
from domain.value_objects.sales_sheet import SalesItem, SalesSheet
from infrastructure.repositories.purchase_info_sheet_repository import SheetsPurchaseInfoSheetRepository


def test_order_uses_first_ranked_supplier_and_keeps_required_components() -> None:
    header = [
        'ASIN', '', '', 'URL', '題名', '色・サイズ等指定', '1商品辺り発注数',
        'chatwork文章', 'chatwork添付', 'ASIN', '最低数量', '価格',
        *map(str, range(13, 28)), '発注優先度',
    ]
    suppliers = [
        ('backup', '2', '3.00'), ('main', '1', '4.60'), ('component', '', '1.00'),
    ]
    worksheet = Mock()
    worksheet.get_all_values.return_value = [
        [], header,
        *[
            ['SKU', '', '', url, url, 'black', '1', '', '', 'SKU', '1', price,
             *([''] * 15), priority]
            for url, priority, price in suppliers
        ],
    ]
    client = Mock()
    client.open_by_url.return_value.worksheet.return_value = worksheet
    purchases = SheetsPurchaseInfoSheetRepository('unused', client=client).read('url')
    orders = OrderMergeService().merge(SalesSheet([SalesItem('SKU', 1000)]), purchases)
    assert [(o.purchase_url, o.unit_price, o.order_quantity) for o in orders] == [
        ('main', 4.60, 1000), ('component', 1.00, 1000),
    ]
