import pytest

from domain.entities.order import Order
from usecases.manual_order_plan import find_group_by_asins, form_lines


def _order(asin: str, url: str = "https://detail.1688.com/offer/1.html", **kwargs) -> Order:
    return Order(asin=asin, product_name=f"商品{asin}", purchase_url=url, order_quantity=100, **kwargs)


class TestFindGroupByAsins:
    def test_returns_group_with_exactly_matching_asins(self):
        pump = [_order("B001")]
        insoles = [_order("B002", url="u2"), _order("B003", url="u2")]

        assert find_group_by_asins([pump, insoles], {"B003", "B002"}) is insoles

    def test_rejects_subset_of_group(self):
        insoles = [_order("B002"), _order("B003")]

        with pytest.raises(LookupError):
            find_group_by_asins([insoles], {"B002"})

    def test_rejects_unknown_asins(self):
        with pytest.raises(LookupError):
            find_group_by_asins([[_order("B001")]], {"B999"})


class TestFormLines:
    def test_uses_spec_and_sheet_unit_price(self):
        order = _order("B001", color_size_spec="全蓝 YSB 斜口打气筒28*5", unit_price=1.44)

        line = form_lines([order])[0]

        assert line.spec_name == "全蓝 YSB 斜口打气筒28*5"
        assert line.quantity == 100
        assert line.unit_price == "1.44"

    def test_joins_two_axis_spec_with_space(self):
        order = _order("B001", color_size_spec="全垫\n2CM")

        assert form_lines([order])[0].spec_name == "全垫 2CM"

    def test_falls_back_to_product_name_when_spec_is_empty(self):
        order = _order("B001")

        assert form_lines([order])[0].spec_name == "商品B001"

    def test_quantity_is_in_lots_for_lot_priced_1688_items(self):
        order = _order("B001", lot_size=100, unit_price=0.05)

        line = form_lines([order])[0]

        assert line.quantity == 1
        assert line.unit_price == "5"
