from __future__ import annotations

from domain.entities.order import Order
from domain.entities.order_group import OrderGroup
from order_packing_materials import build_material_order_report


def _order(material_name: str, quantity: int) -> Order:
    return Order(
        asin=material_name,
        material_name=material_name,
        product_name=material_name,
        purchase_url="https://detail.1688.com/offer/1.html",
        order_quantity=quantity,
        unit_price=0.05,
    )


class TestBuildMaterialOrderReport:
    def test_発注が成立したグループを宛先付きで報告する(self) -> None:
        groups = [
            OrderGroup(order_group=[_order("サンクスカード", 50000)], order_number="Y0806-260828001"),
        ]

        report = build_material_order_report(groups)

        assert report is not None
        assert report.startswith("[To:986396]徐雪蘭さん")
        assert "・サンクスカード（50,000個）Y0806-260828001" in report
        assert "ご確認のほどよろしくお願いいたします。" in report

    def test_複数グループを1通にまとめる(self) -> None:
        groups = [
            OrderGroup(order_group=[_order("ダンボール小型22cm", 4000)], order_number="Y0806-260827002"),
            OrderGroup(order_group=[_order("A4特注ダンボール", 3000)], order_number="Y0806-260827003"),
        ]

        report = build_material_order_report(groups)

        assert "・ダンボール小型22cm（4,000個）Y0806-260827002" in report
        assert "・A4特注ダンボール（3,000個）Y0806-260827003" in report

    def test_注文番号が無いグループは報告に含めない(self) -> None:
        groups = [
            OrderGroup(order_group=[_order("サンクスカード", 50000)], order_number=None),
            OrderGroup(order_group=[_order("A4特注ダンボール", 3000)], order_number="Y0806-260827003"),
        ]

        report = build_material_order_report(groups)

        assert "サンクスカード" not in report
        assert "A4特注ダンボール" in report

    def test_成立した発注がなければ報告しない(self) -> None:
        groups = [OrderGroup(order_group=[_order("サンクスカード", 50000)], order_number=None)]

        assert build_material_order_report(groups) is None
