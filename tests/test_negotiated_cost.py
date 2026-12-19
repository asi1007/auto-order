from dataclasses import replace
from decimal import Decimal as D
from unittest.mock import Mock

import pytest

from domain.value_objects.negotiated_cost import NegotiatedCost
from domain.value_objects.purchase_management import PurchaseManagementItem
from usecases.negotiated_cost import plan_cost, sync_cost

DEAL = NegotiatedCost("Y1", "A1", 1500, D("9.20"), D("13800"))
LINK = "https://detail.1688.com/offer/123.html"
ITEM = PurchaseManagementItem("2026-12-18", "Y1", "A1", "item", LINK, "A4", 1500, unit_price=9.5, unit_price_jpy=228.76)
HEAD = ["ASIN", "注文番号", "通貨", "購入先", "購入数", "購入価格", "現地価格", "状態"]
LOT = ["A1", "Y1", "CNY", LINK, 1500, 228.76, 9.5, "=status()"]
KEYS = ["ASIN_SELL", "LINK_LOWEST", "PRICE_LOWEST", "CURRENCY_BUY", "LINK_BUY_OTHER1",
        "CURRENCY_BUY_OTHER1", "PRICE_BUY_OTHER1", "LOCALPRICE_BUY_OTHER1", "TAX", "PROFIT"]
SALE = ["A1", LINK, 225, "CNY", LINK, "CNY", 225, 9.5, 23, "=original()"]


def test_record_uses_confirmed_cost_only_for_exact_line() -> None:
    priced = DEAL.price_item(ITEM)
    assert priced.unit_price == 9.2
    assert priced.unit_price_jpy == pytest.approx(221.536)
    assert ITEM.unit_price == 9.5
    for item in (replace(ITEM, asin="A2"), replace(ITEM, order_number="Y2"), replace(ITEM, quantity=2)):
        with pytest.raises(ValueError):
            DEAL.price_item(item)


@pytest.mark.parametrize("unit,total", [("9.2","13801"), ("NaN","13800"), ("0","0"), ("9.2","Infinity")])
def test_invalid_amounts(unit: str, total: str) -> None:
    with pytest.raises(ValueError):
        replace(DEAL, unit=D(unit), goods=D(total))


def test_exact_lot_latest_cost_and_no_formula_overwrite() -> None:
    changes = plan_cost(DEAL, HEAD, [(5, ["A1", "Y0", *LOT[2:]]), (8, LOT)], KEYS, [(7, SALE)])
    assert changes.management == {"G8": 9.2, "F8": 221.536}
    assert changes.sales == {"C7": 221.536, "G7": 221.536, "H7": 9.2, "I7": 24.36896}
    updated = [*LOT[:5], 221.536, 9.2, LOT[-1]]
    second = [*SALE]
    for i in (2, 6, 7, 8):
        second[i] = changes.sales[chr(65+i)+"7"]
    again = plan_cost(DEAL, HEAD, [(8, updated)], KEYS, [(7, second)])
    assert not again.management and not again.sales


def test_cannot_apply_to_a_different_lot_supplier_or_quantity() -> None:
    for i, val in [(0,"A0"),(1,"Y0"),(2,"JPY"),(3,""),(4,1499),(5,"=formula"),(6,8.0)]:
        row = LOT.copy()
        row[i] = val
        with pytest.raises(ValueError):
            plan_cost(DEAL, HEAD, [(5,row)], KEYS, [(8, SALE)])
    for i, val in [(0,"A0"),(1,"https://example.org/"),(4,""),(5,"JPY"),(8,"=tax")]:
        sale = SALE.copy()
        sale[i] = val
        with pytest.raises(ValueError):
            plan_cost(DEAL, HEAD, [(5,LOT)], KEYS, [(8,sale)])


def test_duplicate_and_older_orders_are_not_silently_applied() -> None:
    for lots in ([(5, LOT), (6, LOT)], [(5, LOT), (7, ["A1", "Y2", *LOT[2:]])]):
        with pytest.raises(ValueError):
            plan_cost(DEAL, HEAD, lots, KEYS, [(7,SALE)])
    with pytest.raises(ValueError):
        plan_cost(DEAL, HEAD, [(8,LOT)], KEYS, [(7,SALE), (9,SALE)])


def test_preview_does_not_write_and_apply_verifies() -> None:
    repo = Mock()
    plan = plan_cost(DEAL, HEAD, [(5,LOT)], KEYS, [(8,SALE)])
    repo.plan.return_value = plan
    assert sync_cost(DEAL, repo, apply=False) == plan
    repo.write.assert_not_called()
    with pytest.raises(RuntimeError):
        sync_cost(DEAL, repo, apply=True)
    repo.write.assert_called_once_with(plan)


def test_first_record_applies_discount_before_append(monkeypatch: pytest.MonkeyPatch) -> None:
    from domain.entities.order import Order
    from domain.entities.order_group import OrderGroup
    import infrastructure.purchase_management_recorder as recorder

    repo = Mock()
    monkeypatch.setattr(recorder, "BaseSheetsRepository", Mock())
    monkeypatch.setattr(recorder, "SheetsPurchaseManagementRepository", Mock(return_value=repo))
    monkeypatch.setattr(recorder, "_load_purchase_history", Mock(return_value=None))
    monkeypatch.setattr(recorder, "convert_cny_to_jpy", lambda unit: unit * 24.08)
    order = Order("A1", "A4", LINK, 1500, unit_price=9.5)
    groups = [OrderGroup([order, replace(order, asin="A2")], "Y1")]
    recorder.record_purchase_management("file", "book", groups, discount=DEAL)
    priced, regular = [c.args[0] for c in repo.append.call_args_list]
    assert (priced.unit_price, priced.unit_price_jpy, regular.unit_price) == (9.2, 221.536, 9.5)
    assert order.unit_price == 9.5
    with pytest.raises(ValueError):
        recorder.record_purchase_management("file", "book", groups, discount=replace(DEAL, order_number="Y2"))
    assert repo.append.call_count == 2


def test_recover_after_only_management_was_updated() -> None:
    from infrastructure.repositories.negotiated_cost import SheetsCostRepository
    sheet = Mock()
    sales = Mock()
    for ws, headers, row, n in [(sheet, HEAD, [*LOT[:5], 221.536, 9.2, LOT[-1]], 8),
                                (sales, KEYS, SALE, 7)]:
        ws.row_values.return_value = headers
        ws.col_values.return_value = [""] * (n - 1) + [DEAL.asin]
        ws.batch_get.return_value = [[row]]
    repo = SheetsCostRepository(sheet, sales)
    plan = repo.plan(DEAL)
    repo.write(plan)
    sheet.batch_update.assert_not_called()
    sales.batch_update.assert_called_once()
    assert {c["range"] for c in sales.batch_update.call_args.args[0]} == {"C7", "G7", "H7", "I7"}


def test_record_uses_same_deal_for_both_sheets(monkeypatch: pytest.MonkeyPatch) -> None:
    import manual_order
    from domain.entities.order import Order

    cfg = Mock()
    order = Order("A1", "A4", LINK, 1500, unit_price=9.5)
    monkeypatch.setattr(manual_order, "_load_groups", lambda config: [[order]])
    for key in ("record_purchase_management", "sync_discount", "BaseSheetsRepository",
                "SheetsSalesSheetRepository", "ChatworkClient"):
        monkeypatch.setattr(manual_order, key, Mock())
    manual_order.record(cfg, {"A1"}, "Y1", discount=DEAL)
    assert manual_order.record_purchase_management.call_args.kwargs["discount"] == DEAL
    manual_order.sync_discount.assert_called_once_with(cfg, DEAL, apply=True)


def test_partial_sync_tells_operator_not_to_repeat_order(monkeypatch: pytest.MonkeyPatch) -> None:
    import manual_order
    from domain.entities.order import Order

    order = Order("A1", "A4", LINK, 1500, unit_price=9.5)
    monkeypatch.setattr(manual_order, "_load_groups", lambda config: [[order]])
    for key in ("record_purchase_management", "BaseSheetsRepository",
                "SheetsSalesSheetRepository", "ChatworkClient"):
        monkeypatch.setattr(manual_order, key, Mock())
    monkeypatch.setattr(manual_order, "sync_discount", Mock(side_effect=ValueError("最安先が異なる")))
    with pytest.raises(RuntimeError, match="記録済み.*sync-discount"):
        manual_order.record(Mock(), {"A1"}, "Y1", discount=DEAL)
    manual_order.record_purchase_management.assert_called_once()


def test_repeated_discount_options_never_discard_first_line(monkeypatch: pytest.MonkeyPatch) -> None:
    import manual_order

    monkeypatch.setattr(manual_order, "AppConfig", Mock())
    monkeypatch.setattr(manual_order, "record", Mock())
    monkeypatch.setattr(manual_order.sys, "argv", [
        "manual_order.py", "record", "Y1", "A1", "A2",
        "--discount", "A1", "1500", "9.2", "13800", "--discount", "A2", "100", "3", "300",
    ])
    with pytest.raises(SystemExit) as error:
        manual_order.main()
    assert error.value.code == 2
    manual_order.record.assert_not_called()
