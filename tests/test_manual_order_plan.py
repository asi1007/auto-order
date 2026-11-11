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


class TestFindCompletedGroups:
    def test_collects_shared_asin_orders_without_losing_components(self) -> None:
        from usecases.manual_order_plan import completed_order_groups

        main = [_order('A'), _order('B')]
        wire = [_order('A', url='wire')]
        result = completed_order_groups([main, wire], [('Y1', {'A', 'B'}), ('Y2', {'A'})])
        assert [(g.order_number, g.order_group) for g in result] == [('Y1', main), ('Y2', wire)]

    def test_rejects_missing_shared_component_before_clearing_quantity(self) -> None:
        from usecases.manual_order_plan import completed_order_groups

        with pytest.raises(ValueError):
            completed_order_groups([[_order('A'), _order('B')], [_order('A', url='wire')]], [('Y1', {'A', 'B'})])

    def test_rejects_duplicate_order_number(self) -> None:
        from usecases.manual_order_plan import completed_order_groups

        with pytest.raises(ValueError):
            completed_order_groups([[_order('A')], [_order('B')]], [('Y1', {'A'}), ('Y1', {'B'})])

class TestConfirmedPurchaseUrls:
    def test_distinguishes_same_asin_components_by_confirmed_purchase_url(self) -> None:
        from usecases.manual_order_plan import completed_order_groups

        main = [_order('A', url='main')]
        wire = [_order('A', url='wire')]
        result = completed_order_groups(
            [main, wire], [('Y2', {'A'}), ('Y1', {'A'})],
            purchase_urls_by_number={'Y1': 'main', 'Y2': 'wire'},
        )
        assert [(g.order_number, g.order_group) for g in result] == [('Y2', wire), ('Y1', main)]

    def test_does_not_clear_quantity_when_only_one_component_is_confirmed(self) -> None:
        from usecases.manual_order_plan import completed_order_groups

        with pytest.raises(ValueError):
            completed_order_groups(
                [[_order('A', url='main')], [_order('A', url='wire')]], [('Y1', {'A'})],
                purchase_urls_by_number={'Y1': 'main'},
            )
