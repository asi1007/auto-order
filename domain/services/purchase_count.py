from __future__ import annotations

from dataclasses import dataclass
from typing import Sequence


# シート上の購入日はシリアル値で入る。購入数やエラー値と区別するため実在しうる範囲に絞る
# （44000 = 2020-06-16、48000 = 2031-05-25）。
DATE_SERIAL_MIN = 44000
DATE_SERIAL_MAX = 48000


@dataclass(frozen=True)
class PurchaseRecord:
    asin: str
    purchase_date: str


def _date_sort_key(purchase_date: str) -> tuple[int, float, str]:
    # シートの購入日はシリアル値（数値）で入るため、文字列比較ではなく数値として並べる。
    # 数値化できない表記（"2026-09-14" 等）はその後ろ、空欄は最後に置く。
    date = str(purchase_date or "").strip()
    if not date:
        return (2, 0.0, "")
    try:
        return (0, float(date), "")
    except ValueError:
        return (1, 0.0, date)


def _blank_date_marker(index: int) -> str:
    return f"\x00blank-{index}"


def assign_purchase_counts(records: Sequence[PurchaseRecord]) -> list[int]:
    counts = [0] * len(records)
    seen_dates_by_asin: dict[str, list[str]] = {}

    for index, record in sorted(
        enumerate(records), key=lambda pair: (_date_sort_key(pair[1].purchase_date), pair[0])
    ):
        asin = str(record.asin or "").strip()
        if not asin:
            continue

        purchase_date = str(record.purchase_date or "").strip()
        seen_dates = seen_dates_by_asin.setdefault(asin, [])

        # 同一ASIN・同一購入日の行は「1回の発注が複数行に分かれたもの」として同じ回数を付ける。
        if purchase_date and purchase_date in seen_dates:
            counts[index] = seen_dates.index(purchase_date) + 1
            continue

        seen_dates.append(purchase_date or _blank_date_marker(index))
        counts[index] = len(seen_dates)

    return counts


def next_purchase_count(asin: str, purchase_date: str, past_records: Sequence[PurchaseRecord]) -> int:
    records = list(past_records) + [PurchaseRecord(asin=asin, purchase_date=purchase_date)]
    return assign_purchase_counts(records)[-1]


def _is_date_serial(value: str) -> bool:
    try:
        serial = float(str(value).strip())
    except ValueError:
        return False
    return DATE_SERIAL_MIN <= serial <= DATE_SERIAL_MAX


def resolve_purchase_date(candidates: Sequence[str]) -> str:
    for candidate in candidates:
        value = str(candidate or "").strip()
        if _is_date_serial(value):
            return value
    return ""
