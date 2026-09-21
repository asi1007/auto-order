from __future__ import annotations

from dataclasses import dataclass

import pytest

from domain.entities.order import Order
from domain.entities.order_group import OrderGroup
from infrastructure.order_automation import OrderAutomation as OrderAutomationPlaceholders
from order_packing_materials import build_material_order_report, convert_packing_materials_to_order_format


@dataclass(frozen=True)
class FakePackingMaterialsItem:
    material_name: str
    product_name: str
    url: str
    detail: str
    order_quantity: int
    lot_size: int
    price: float


def _item(*, lot_size: int, price: float, order_quantity: int) -> FakePackingMaterialsItem:
    return FakePackingMaterialsItem(
        material_name="OPP袋3",
        product_name="现货opp袋",
        url="https://detail.1688.com/offer/589263041549.html",
        detail="12*20(100个)*普通5丝",
        order_quantity=order_quantity,
        lot_size=lot_size,
        price=price,
    )


def _order(*, order_quantity: int, lot_size: int, unit_price: float | None) -> Order:
    return Order(
        asin="OPP袋3",
        material_name="OPP袋3",
        product_name="现货opp袋",
        purchase_url="https://detail.1688.com/offer/589263041549.html",
        color_size_spec="12*20(100个)*普通5丝",
        order_quantity=order_quantity,
        lot_size=lot_size,
        unit_price=unit_price,
    )


class Test発注フォームの単位:
    """1688 の規格「12*20(100个)」は 1個＝100枚入りの袋で、単価もその袋1つ分。

    フォームへ枚数（50,000）と枚単価（0.022）を入れると合計金額だけは合うが、
    倉庫は数量欄を袋数として読むため 50,000袋＝500万枚 の発注に見える。
    2026-09-21 の Y0806-260921001 で倉庫から指摘され、先方が 500個/2.2元 へ直した。
    """

    def test_ロット資材は数量をロット数で入れる(self) -> None:
        order = _order(order_quantity=50000, lot_size=100, unit_price=0.022)

        assert order.form_quantity == 500

    def test_ロット資材は単価をロット単価で入れる(self) -> None:
        order = _order(order_quantity=50000, lot_size=100, unit_price=0.022)

        assert order.unit_price_for_form == "2.2"

    def test_ロットサイズ1の資材はこれまでどおり(self) -> None:
        order = _order(order_quantity=4000, lot_size=1, unit_price=0.9)

        assert (order.form_quantity, order.unit_price_for_form) == (4000, "0.9")

    def test_1万枚ロットの説明書(self) -> None:
        order = _order(order_quantity=30000, lot_size=10000, unit_price=0.03)

        assert (order.form_quantity, order.unit_price_for_form) == (3, "300")

    def test_合計金額は枚数かける枚単価と変わらない(self) -> None:
        order = _order(order_quantity=50000, lot_size=100, unit_price=0.022)

        assert order.form_quantity * float(order.unit_price_for_form) == pytest.approx(
            order.order_quantity * order.unit_price
        )

    def test_単価が無ければ空のまま(self) -> None:
        order = _order(order_quantity=50000, lot_size=100, unit_price=None)

        assert (order.form_quantity, order.unit_price_for_form) == (500, "")


class Test発注数はロットの倍数:
    """半端なロットは仕入先から買えない。フォームの数量が小数になる前に止める。"""

    def test_割り切れない発注数は受け付けない(self) -> None:
        with pytest.raises(ValueError, match="ロットサイズ"):
            convert_packing_materials_to_order_format(_item(lot_size=100, price=2.2, order_quantity=50050))

    def test_倍数なら通す(self) -> None:
        order = convert_packing_materials_to_order_format(_item(lot_size=100, price=2.2, order_quantity=50000))

        assert (order.order_quantity, order.form_quantity) == (50000, 500)


class Test倉庫への報告:
    """報告文の「個」も倉庫は袋数として読む。枚数とロット数の両方を書く。"""

    def test_ロット資材は枚数とロット数を併記する(self) -> None:
        groups = [
            OrderGroup(
                order_group=[_order(order_quantity=50000, lot_size=100, unit_price=0.022)],
                order_number="Y0806-260921001",
            )
        ]

        assert "・OPP袋3（50,000枚 = 500個）Y0806-260921001" in build_material_order_report(groups)

    def test_ロットサイズ1の資材は個数だけ書く(self) -> None:
        groups = [
            OrderGroup(
                order_group=[
                    Order(
                        asin="ダンボール小型22cm",
                        material_name="ダンボール小型22cm",
                        product_name="飞机盒",
                        purchase_url="https://detail.1688.com/offer/1.html",
                        order_quantity=4000,
                        lot_size=1,
                        unit_price=0.9,
                    )
                ],
                order_number="Y0806-260827002",
            )
        ]

        assert "・ダンボール小型22cm（4,000個）Y0806-260827002" in build_material_order_report(groups)


class Test数量欄へ入る値:
    """_fill_order_items が数量欄へ何を書くか。ここが枚数のままだと倉庫の発注が桁違いになる。"""

    def _filled(self, order: Order) -> dict[str, str]:
        from unittest.mock import patch

        from infrastructure.order_automation import OrderAutomation

        automation = OrderAutomation(headless=True, email="t@example.com", password="p")
        filled: dict[str, str] = {}

        def record(_self, _page, placeholder, _idx, value, **_kwargs) -> None:
            filled[placeholder] = value

        with patch.object(OrderAutomation, "_fill_placeholder_nth", record), patch.object(
            OrderAutomation, "_match_order_item", lambda *_a, **_k: None
        ), patch.object(OrderAutomation, "_extract_store_name", lambda *_a, **_k: "店舗"):
            automation._fill_order_items(object(), [order])
        return filled

    def test_ロット資材はロット数と規格単価を書く(self) -> None:
        filled = self._filled(_order(order_quantity=50000, lot_size=100, unit_price=0.022))

        assert filled[OrderAutomationPlaceholders.PLACEHOLDER_QUANTITY] == "500"
        assert filled[OrderAutomationPlaceholders.PLACEHOLDER_UNIT_PRICE] == "2.2"

    def test_ロットサイズ1の資材は発注数をそのまま書く(self) -> None:
        filled = self._filled(_order(order_quantity=4000, lot_size=1, unit_price=0.9))

        assert filled[OrderAutomationPlaceholders.PLACEHOLDER_QUANTITY] == "4000"
        assert filled[OrderAutomationPlaceholders.PLACEHOLDER_UNIT_PRICE] == "0.9"


class Test1688以外はロット換算しない:
    """ロット換算が要るのは 1688 の規格（12*20(100个) のような袋単位）で売られているものだけ。

    星球彩印のような印刷依頼は URL 欄に店名を書く手動注文で、規格マッチも効かない。
    数量欄を「3」にすると印刷屋には通じないので、枚数のまま送る。
    """

    def _printing_order(self) -> Order:
        return Order(
            asin="アクリル説明書",
            material_name="アクリル説明書",
            product_name="アクリル説明書",
            purchase_url="星球彩印",
            order_quantity=30000,
            lot_size=10000,
            unit_price=0.03,
        )

    def test_印刷依頼は枚数のまま送る(self) -> None:
        order = self._printing_order()

        assert order.form_quantity == 30000

    def test_印刷依頼の単価は枚単価のまま(self) -> None:
        order = self._printing_order()

        assert order.unit_price_for_form == "0.03"

    def test_1688の商品はロット数へ換算する(self) -> None:
        order = _order(order_quantity=50000, lot_size=100, unit_price=0.022)

        assert (order.form_quantity, order.unit_price_for_form) == (500, "2.2")


class Test印刷依頼の報告:
    def test_印刷依頼は枚数だけ書く(self) -> None:
        groups = [
            OrderGroup(
                order_group=[
                    Order(
                        asin="アクリル説明書",
                        material_name="アクリル説明書",
                        product_name="アクリル説明書",
                        purchase_url="星球彩印",
                        order_quantity=30000,
                        lot_size=10000,
                        unit_price=0.03,
                    )
                ],
                order_number="Y0806-260917001",
            )
        ]

        assert "・アクリル説明書（30,000個）Y0806-260917001" in build_material_order_report(groups)

    def test_1688以外はロットの倍数でなくても通す(self) -> None:
        order = convert_packing_materials_to_order_format(
            FakePackingMaterialsItem(
                material_name="アクリル説明書",
                product_name="アクリル説明書",
                url="星球彩印",
                detail="91mm*55mm",
                order_quantity=25000,
                lot_size=10000,
                price=300.0,
            )
        )

        assert order.form_quantity == 25000
