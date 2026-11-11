from __future__ import annotations

from dataclasses import dataclass

from domain.entities.order import Order
from domain.entities.order_group import OrderGroup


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


def completed_order_groups(
    groups: list[list[Order]], confirmations: list[tuple[str, set[str]]],
    purchase_urls_by_number: dict[str, str] | None = None,
) -> list[OrderGroup]:
    numbers = [number for number, _ in confirmations]
    if not numbers or any(not number for number in numbers) or len(set(numbers)) != len(numbers):
        raise ValueError("成立した注文番号を重複なく指定してください")
    selected: list[list[Order]] = []
    for number, asins in confirmations:
        purchase_url = (purchase_urls_by_number or {}).get(number)
        candidates = groups if purchase_url is None else [
            group for group in groups
            if all(order.purchase_url == purchase_url for order in group)
        ]
        selected.append(find_group_by_asins(candidates, asins))
    if len({id(group) for group in selected}) != len(selected):
        raise ValueError("同じ発注グループが複数回指定されています")
    selected_asins = {order.asin for group in selected for order in group}
    missing = [
        group for group in groups
        if any(order.asin in selected_asins for order in group)
        and not any(group is chosen for chosen in selected)
    ]
    if missing:
        raise ValueError("同一ASINの全部材が成立するまで発注数をクリアできません")
    return [
        OrderGroup(order_group=group, order_number=number)
        for (number, _), group in zip(confirmations, selected)
    ]
