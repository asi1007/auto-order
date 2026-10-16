from __future__ import annotations

import logging

import pytest

from domain.entities.order import Order
from domain.entities.order_group import OrderGroup
from order_items import _report_failed_groups


def _order(asin: str) -> Order:
    return Order(
        asin=asin,
        product_name="",
        purchase_url="https://detail.1688.com/offer/1.html",
        order_quantity=1000,
        unit_price=0.5,
    )


def test_失敗したグループだけをASINと理由つきで出す(caplog: pytest.LogCaptureFixture) -> None:
    results = [
        OrderGroup(order_group=[_order("B0AAAAAAAA")], order_number="Y0806-261016001"),
        OrderGroup(
            order_group=[_order("B0F85B7Y6W")],
            order_number=None,
            error="YP が注文を拒否しました: 在庫は 999 です",
        ),
    ]

    with caplog.at_level(logging.ERROR):
        _report_failed_groups(results)

    assert "B0F85B7Y6W" in caplog.text
    assert "在庫は 999 です" in caplog.text
    assert "B0AAAAAAAA" not in caplog.text


def test_失敗が無ければ何も出さない(caplog: pytest.LogCaptureFixture) -> None:
    with caplog.at_level(logging.ERROR):
        _report_failed_groups([OrderGroup(order_group=[_order("B0AAAAAAAA")], order_number="Y0806-1")])

    assert caplog.text == ""
