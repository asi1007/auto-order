from pathlib import Path
from decimal import Decimal

from domain.value_objects.purchase_info_sheet import PurchaseInfoItem
from usecases.yp_weekly_audit import ExportLine, SalesCost, audit


def test_audit_uses_quantity_tier_and_grouped_shipping_once() -> None:
    supplier = PurchaseInfoItem("B000000001", "商品", "https://detail.1688.com/offer/1.html",
                                "白\nA4", 2, 0.55, {"200": 0.43})
    lines = [
        ExportLine("Y001", "", supplier.purchase_url + "?from=test", "白 A4", 1000,
                   Decimal("0.43"), Decimal(30), Decimal(430), True),
        ExportLine("Y002", "", supplier.purchase_url, "白 A4", 1000,
                   Decimal("0.43"), Decimal(20), Decimal(430), True),
    ]
    results = audit(lines, [supplier], {"B000000001": SalesCost(Decimal("1.25"), Decimal(25))})
    assert [row.status for row in results] == ["一致", "一致", "一致"]
    assert results[-1].actual == Decimal("1.25")


def test_does_not_treat_estimated_or_unallocated_freight_as_confirmed() -> None:
    first = PurchaseInfoItem("B000000001", "A", "https://detail.1688.com/offer/1.html", "白", 1, 5, {})
    other = PurchaseInfoItem("B000000002", "B", first.purchase_url, "黒", 1, 5, {})
    lines = [
        ExportLine("Y001", "", first.purchase_url, "白", 10, Decimal(5), Decimal(8), Decimal(100), True),
        ExportLine("Y001", "", other.purchase_url, "黒", 10, Decimal(5), None, None, True),
        ExportLine("Y002", "", first.purchase_url, "白", 10, Decimal(4), None, None, False),
    ]
    results = audit(lines, [first, other], {})
    assert [row.status for row in results] == ["一致", "一致", "提出差異", "配賦不可", "未決済"]


def test_does_not_compare_submitted_unit_price_when_settled_amount_changed() -> None:
    source = PurchaseInfoItem("B000000001", "A", "https://detail.1688.com/offer/1.html", "白", 1, 5, {})
    line = ExportLine("Y001", "", source.purchase_url, "白", 10, Decimal(5), Decimal(0), Decimal(47), True)
    results = audit([line], [source], {"B000000001": SalesCost(Decimal(0), None)})
    assert results[0].actual == Decimal("4.7")
    assert results[0].status == "差異"
    assert results[-1].status == "一致"


def test_export_retains_continuation_rows_and_uses_settlement_date(tmp_path: Path) -> None:
    from datetime import date

    from openpyxl import Workbook
    from infrastructure.yp_weekly_export import EXPORT_FIELDS, read_export

    book = Workbook()
    book.active.append(EXPORT_FIELDS)
    book.active.append(("完了", "2026-11-30", "2026-12-07", "Y001", "https://detail.1688.com/offer/1.html",
                        None, "颜色:白; 尺码:A4", 10, 5, 8, 100, 0))
    book.active.append((None, None, None, None, "https://detail.1688.com/offer/1.html",
                        None, "颜色:黒; 尺码:A4", 10, 5))
    book.active.append(("処理待ち", "2026-12-08", None, "Y002", "https://detail.1688.com/offer/1.html",
                        None, "白 A4", 10, 5, 6, 0, 0))
    book.active.append(("キャンセル済み", "2026-12-08", None, "Y003", "", None, "", 10, 5))
    path = tmp_path / "orders.xlsx"
    book.save(path)

    lines = read_export(path, date(2026, 12, 7), date(2026, 12, 13))
    assert [(line.order, line.spec, line.freight, line.settled) for line in lines] == [
        ("Y001", "白  A4", Decimal(0), True),
        ("Y001", "黒  A4", None, True),
        ("Y002", "白 A4", None, False),
    ]
    assert lines[-1].quoted_freight == Decimal(6)
