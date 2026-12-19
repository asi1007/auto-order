from __future__ import annotations

from dataclasses import dataclass, replace
from decimal import Decimal

from domain.value_objects.purchase_management import PurchaseManagementItem


@dataclass(frozen=True)
class NegotiatedCost:
    order_number: str
    asin: str
    quantity: int
    unit: Decimal
    goods: Decimal

    def __post_init__(self) -> None:
        if not self.order_number.strip() or not self.asin.strip() or self.quantity <= 0:
            raise ValueError("注文番号、ASIN、販売単位の購入数が必要です")
        if not all(v.is_finite() and v > 0 for v in (self.unit, self.goods)):
            raise ValueError("交渉単価と送料を除く商品総額は正の金額を指定してください")
        if self.unit * self.quantity != self.goods:
            raise ValueError("販売単位の交渉単価×購入数と商品総額が一致しません")

    def yen(self, local: Decimal, purchase: Decimal) -> Decimal:
        if not local.is_finite() or not purchase.is_finite() or purchase <= 0 or local < self.unit:
            raise ValueError("従来の仕入単価・円換算額を確認してください。値上げは対象外です")
        return (purchase * self.unit / local).quantize(Decimal("0.000001"))

    def price_item(self, item: PurchaseManagementItem) -> PurchaseManagementItem:
        if (item.order_number, item.asin, item.quantity) != (self.order_number, self.asin, self.quantity):
            raise ValueError("注文番号・ASIN・購入数の不一致")
        jpy = self.yen(Decimal(str(item.unit_price or 0)), Decimal(str(item.unit_price_jpy or 0)))
        return replace(item, unit_price=float(self.unit), unit_price_jpy=float(jpy))
