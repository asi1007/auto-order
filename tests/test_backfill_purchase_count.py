from domain.services.purchase_count import PurchaseRecord
from usecases.backfill_purchase_count import ManagementRow, build_purchase_count_updates


def test_assigns_counts_to_management_rows_only():
    archived = [PurchaseRecord(asin="A1", purchase_date="45000")]
    rows = [
        ManagementRow(row_number=5, asin="A1", purchase_date="45100"),
        ManagementRow(row_number=6, asin="A2", purchase_date="45100"),
    ]

    assert build_purchase_count_updates(archived, rows) == [(5, 2), (6, 1)]


def test_rows_sharing_purchase_date_get_the_same_count():
    rows = [
        ManagementRow(row_number=5, asin="A1", purchase_date="45100"),
        ManagementRow(row_number=6, asin="A1", purchase_date="45100"),
        ManagementRow(row_number=7, asin="A1", purchase_date="45200"),
    ]

    assert build_purchase_count_updates([], rows) == [(5, 1), (6, 1), (7, 2)]


def test_archived_purchases_push_current_rows_later():
    archived = [
        PurchaseRecord(asin="A1", purchase_date="45000"),
        PurchaseRecord(asin="A1", purchase_date="45010"),
    ]
    rows = [ManagementRow(row_number=5, asin="A1", purchase_date="45100")]

    assert build_purchase_count_updates(archived, rows) == [(5, 3)]


def test_rows_without_asin_are_skipped():
    rows = [
        ManagementRow(row_number=5, asin="", purchase_date="45100"),
        ManagementRow(row_number=6, asin="A1", purchase_date="45100"),
    ]

    assert build_purchase_count_updates([], rows) == [(6, 1)]
