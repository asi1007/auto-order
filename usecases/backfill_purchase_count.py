from __future__ import annotations

from dataclasses import dataclass
from typing import Sequence

from domain.services.purchase_count import PurchaseRecord, assign_purchase_counts


@dataclass(frozen=True)
class ManagementRow:
    row_number: int
    asin: str
    purchase_date: str


def build_purchase_count_updates(
    archived: Sequence[PurchaseRecord], management_rows: Sequence[ManagementRow]
) -> list[tuple[int, int]]:
    records = list(archived) + [
        PurchaseRecord(asin=row.asin, purchase_date=row.purchase_date) for row in management_rows
    ]
    counts = assign_purchase_counts(records)
    counts_of_management = counts[len(archived):]

    return [
        (row.row_number, count)
        for row, count in zip(management_rows, counts_of_management)
        if count > 0
    ]
