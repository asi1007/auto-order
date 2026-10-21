from __future__ import annotations

from dataclasses import dataclass

from domain.entities.order import Order


@dataclass(frozen=True)
class FormLine:
    asin: str
    sales_product_name: str
    product_name: str
    purchase_url: str
    spec_name: str
    quantity: int
    unit_price: str


def form_lines(group: list[Order]) -> list[FormLine]:
    return [
        FormLine(
            asin=order.asin,
            sales_product_name=order.sales_product_name,
            product_name=order.product_name,
            purchase_url=order.purchase_url,
            spec_name=order.form_spec_name,
            quantity=order.form_quantity,
            unit_price=order.unit_price_for_form,
        )
        for order in group
    ]


def find_group_by_asins(groups: list[list[Order]], asins: set[str]) -> list[Order]:
    # 一部の ASIN だけで記録すると、同じ注文に入った残りの商品の発注数が消えずに残り、二重発注になる
    matches = [group for group in groups if {order.asin for order in group} == asins]
    if len(matches) != 1:
        candidates = [sorted(order.asin for order in group) for group in groups]
        raise LookupError(f"ASIN {sorted(asins)} と一致するグループがありません。候補: {candidates}")
    return matches[0]
