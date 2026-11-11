from __future__ import annotations

from dataclasses import dataclass

from order_packing_materials import convert_packing_materials_to_order_format


@dataclass(frozen=True)
class FakePackingMaterialsItem:
    material_name: str
    product_name: str
    url: str
    detail: str
    order_quantity: int
    lot_size: int
    price: float


class TestConvertPackingMaterialsToOrderFormat:
    def _item(self, *, lot_size: int, price: float, order_quantity: int = 1000) -> FakePackingMaterialsItem:
        return FakePackingMaterialsItem(
            material_name="テスト資材",
            product_name="テスト商品",
            url="https://detail.1688.com/offer/1.html",
            detail="10*15cm",
            order_quantity=order_quantity,
            lot_size=lot_size,
            price=price,
        )

    def test_ロットサイズが1なら価格をそのまま単価にする(self) -> None:
        order = convert_packing_materials_to_order_format(self._item(lot_size=1, price=0.9))

        assert order.unit_price == 0.9

    def test_ロット単位の価格を1個あたりの単価に換算する(self) -> None:
        order = convert_packing_materials_to_order_format(
            self._item(lot_size=10000, price=500.0, order_quantity=50000)
        )

        assert order.unit_price == 0.05

    def test_100個入りロットの価格を1個あたりの単価に換算する(self) -> None:
        order = convert_packing_materials_to_order_format(self._item(lot_size=100, price=15.84))

        assert order.unit_price == 0.1584

    def test_価格が未設定なら単価はNoneのままにする(self) -> None:
        order = convert_packing_materials_to_order_format(self._item(lot_size=100, price=0))

        assert order.unit_price is None

    def test_ロットサイズが未設定でも価格をそのまま単価にする(self) -> None:
        order = convert_packing_materials_to_order_format(self._item(lot_size=0, price=1.55))

        assert order.unit_price == 1.55
