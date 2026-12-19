from dataclasses import replace
from decimal import Decimal as D

import pytest

from domain.value_objects.purchase_info_sheet import PurchaseInfoItem, PurchaseInfoSheet
from usecases.supplier_discount import compare_supplier_prices
from usecases.yp_weekly_audit import ExportLine


ITEM = PurchaseInfoItem("B000000001", "卓上", "https://detail.1688.com/offer/1.html",
                        "卓上\nA4", 1, 9.5, {})
LINE = ExportLine("Y1", "", ITEM.purchase_url + "?from=shop", "卓上 Ａ４", 100,
                  D("9.5"), D(0), D(950), True, D(150))


def compare(*lines: ExportLine, quantity: int = 150, quote: D | None = None,
            freight: D | None = None, items: tuple[PurchaseInfoItem, ...] = (ITEM,)) -> dict:
    return compare_supplier_prices(PurchaseInfoSheet(list(items)), ITEM.asin, quantity,
                                   list(lines), quote=quote, freight=freight)


def test_only_same_spec_and_supplier_with_confirmed_payment_count() -> None:
    result = compare(LINE, replace(LINE, order="Y2", goods_total=D(900)),
                     replace(LINE, order="Y3", settled=False),
                     replace(LINE, order="Y4", goods_total=D(0)),
                     replace(LINE, order="Y5", spec="壁掛 A4"),
                     replace(LINE, order="Y6", spec=""),
                     replace(LINE, order="Y7", url="https://other.example"),
                     replace(LINE, order="Y8", asin="B000000002"))
    assert result["settled_orders"] == 2
    assert result["settled_quantity"] == 200
    assert result["at_least_requested"] == 0
    assert result["min_paid_unit"] == D(9)
    assert result["max_paid_unit"] == D("9.5")
    assert result["unconfirmed_orders"] == ["Y3", "Y4"]
    assert result["history"][0]["submitted_freight"] == 150
    assert result["history"][0]["paid_freight"] == 0
    assert result["product"].endswith("/" + ITEM.asin)
    assert result["quote"] is None


def test_mixed_order_requires_verified_total_and_preserves_whole_order_freight() -> None:
    other = replace(LINE, spec="壁掛 A4", unit_price=D(11), goods_total=None, freight=None)
    result = compare(replace(LINE, goods_total=D(2050)), other,
                     replace(LINE, order="Y2", goods_total=D(2000)), replace(other, order="Y2"))
    assert result["settled_orders"] == 1
    assert result["settled_quantity"] == 100
    assert result["history"][0]["mixed"] is True
    assert result["unconfirmed_orders"] == ["Y2"]


def test_best_tier_per_purchase_unit_and_quote_with_known_freight() -> None:
    primary = replace(ITEM, sales_units_per_purchase_unit=3, bulk_discounts={"50": 9}, supplier_priority=1)
    backup = replace(ITEM, purchase_url="https://other.example", supplier_priority=2)
    result = compare(LINE, quantity=151, items=(backup, primary), quote=D("8.5"), freight=D(3))
    assert result["purchase_quantity"] == 51
    assert result["at_least_requested"] == 1
    assert result["sheet_total"] == 459
    assert result["quote"]["goods_saving"] == D("25.5")
    assert result["quote"]["including_freight"] == D("436.5")


def test_unknown_freight_or_price_is_not_zero() -> None:
    result = compare(quote=D("9.15"))
    assert result["quote"]["including_freight"] is None
    assert result["min_paid_unit"] is None
    assert result["settled_orders"] == 0
    with pytest.raises(ValueError):
        compare(items=(replace(ITEM, unit_price=0),))


@pytest.mark.parametrize("bad", [D(0), D(-1), D("NaN"), D("Infinity")])
def test_invalid_quote_is_rejected(bad: D) -> None:
    with pytest.raises(ValueError):
        compare(quote=bad)


def test_refuses_ambiguous_source_or_unit() -> None:
    for items in ((), (ITEM, ITEM), (replace(ITEM, quantity_per_item=0),), (replace(ITEM, color_size_spec=""),)):
        with pytest.raises(ValueError):
            compare(items=items)
    with pytest.raises(ValueError):
        compare(freight=D(3))
    with pytest.raises(ValueError):
        compare(quantity=0)


def test_order_sizes_start_with_usual_then_double_half_and_requested() -> None:
    usual = replace(LINE, quantity=1000, goods_total=D(9500))
    result = compare(usual, replace(usual, order="Y2"), replace(LINE, order="Y3"),
                     replace(LINE, order="Y4", settled=False), quantity=1500)
    assert result["request_quantities"] == [1000, 2000, 500, 1500]
    assert result["below_sheet_orders"] == []
    discounted = replace(usual, order="Y2", goods_total=D(9200))
    assert compare(usual, discounted, quantity=1000)["below_sheet_orders"] == ["Y2"]


def test_ambiguous_or_single_history_does_not_guess_normal_lot() -> None:
    assert compare(LINE)["request_quantities"] == []
    assert compare(LINE, replace(LINE, order="Y2", quantity=150))["request_quantities"] == []


def test_settlement_discount_and_previously_lower_price_are_distinct() -> None:
    result = compare(replace(LINE, unit_price=D(10)), replace(LINE, order="Y2", unit_price=D(9), goods_total=D(900)))
    assert result["below_sheet_orders"] == ["Y2"]
    assert result["reduced_at_settlement"] == ["Y1"]
    assert result["history"][0]["submitted_unit"] == D(10)
    assert result["history"][0]["paid_unit"] == D("9.5")


def test_manual_usual_uses_purchase_units_and_rounds_without_losing_requested_quantity() -> None:
    result = compare_supplier_prices(PurchaseInfoSheet([ITEM]), ITEM.asin, 750, [], usual=750)
    assert result["request_quantities"] == [750, 1500, 400]
    result = compare_supplier_prices(PurchaseInfoSheet([ITEM]), ITEM.asin, 999, [], usual=999)
    assert result["request_quantities"] == [999, 2000, 500]
