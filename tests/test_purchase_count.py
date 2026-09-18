from domain.services.purchase_count import (
    PurchaseRecord,
    assign_purchase_counts,
    next_purchase_count,
)


def test_first_purchase_of_asin_is_one():
    records = [PurchaseRecord(asin="A1", purchase_date="45000")]

    assert assign_purchase_counts(records) == [1]


def test_counts_increment_per_purchase_date():
    records = [
        PurchaseRecord(asin="A1", purchase_date="45000"),
        PurchaseRecord(asin="A1", purchase_date="45100"),
        PurchaseRecord(asin="A1", purchase_date="45200"),
    ]

    assert assign_purchase_counts(records) == [1, 2, 3]


def test_same_asin_and_same_date_is_one_purchase():
    """同一発注が複数行に分かれていても1回と数える（過去仕入れログに実在するパターン）"""
    records = [
        PurchaseRecord(asin="A1", purchase_date="45000"),
        PurchaseRecord(asin="A1", purchase_date="45000"),
        PurchaseRecord(asin="A1", purchase_date="45100"),
    ]

    assert assign_purchase_counts(records) == [1, 1, 2]


def test_counts_are_independent_per_asin():
    records = [
        PurchaseRecord(asin="A1", purchase_date="45000"),
        PurchaseRecord(asin="A2", purchase_date="45100"),
        PurchaseRecord(asin="A1", purchase_date="45200"),
    ]

    assert assign_purchase_counts(records) == [1, 1, 2]


def test_rows_are_ordered_by_purchase_date_not_by_row_position():
    records = [
        PurchaseRecord(asin="A1", purchase_date="45200"),
        PurchaseRecord(asin="A1", purchase_date="45000"),
    ]

    assert assign_purchase_counts(records) == [2, 1]


def test_numeric_serial_dates_are_compared_as_numbers():
    """文字列比較だと "45100" < "9000" になってしまうので数値として比較する"""
    records = [
        PurchaseRecord(asin="A1", purchase_date="45100"),
        PurchaseRecord(asin="A1", purchase_date="9000"),
    ]

    assert assign_purchase_counts(records) == [2, 1]


def test_blank_purchase_date_is_counted_as_its_own_latest_purchase():
    records = [
        PurchaseRecord(asin="A1", purchase_date=""),
        PurchaseRecord(asin="A1", purchase_date="45000"),
    ]

    assert assign_purchase_counts(records) == [2, 1]


def test_blank_asin_is_ignored():
    records = [
        PurchaseRecord(asin="", purchase_date="45000"),
        PurchaseRecord(asin="A1", purchase_date="45000"),
    ]

    assert assign_purchase_counts(records) == [0, 1]


def test_next_purchase_count_is_one_when_asin_has_no_history():
    past = [PurchaseRecord(asin="A2", purchase_date="45000")]

    assert next_purchase_count("A1", "2026-09-14", past) == 1


def test_next_purchase_count_follows_past_purchases():
    past = [
        PurchaseRecord(asin="A1", purchase_date="45000"),
        PurchaseRecord(asin="A1", purchase_date="45100"),
    ]

    assert next_purchase_count("A1", "2026-09-14", past) == 3


def test_next_purchase_count_reuses_count_when_same_asin_ordered_again_today():
    """同日に同一ASINを2度記録しても回数は増やさない（同じ発注の分割とみなす）"""
    past = [
        PurchaseRecord(asin="A1", purchase_date="45000"),
        PurchaseRecord(asin="A1", purchase_date="2026-09-14"),
    ]

    assert next_purchase_count("A1", "2026-09-14", past) == 2


def test_resolve_purchase_date_takes_the_first_date_serial():
    from domain.services.purchase_count import resolve_purchase_date

    # 「過去仕入れログ」は行により列が1つずれており、ステータス列に購入日が入る行がある
    assert resolve_purchase_date(["45853", "45741"]) == "45853"
    assert resolve_purchase_date(["在庫無し", "45741"]) == "45741"


def test_resolve_purchase_date_ignores_error_values_and_out_of_range_numbers():
    from domain.services.purchase_count import resolve_purchase_date

    assert resolve_purchase_date(["#REF! ()", "#N/A ()"]) == ""
    assert resolve_purchase_date(["", ""]) == ""
    # 購入数などが紛れ込んでも日付として採用しない
    assert resolve_purchase_date(["900", "500"]) == ""
