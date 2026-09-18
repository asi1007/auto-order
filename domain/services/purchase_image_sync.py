from __future__ import annotations

import re
from dataclasses import dataclass
from datetime import date, datetime, timedelta
from typing import Any


@dataclass(frozen=True)
class PurchaseImageRow:
    row_number: int
    asin: str
    image_formula: str
    purchase_date: date | None


@dataclass(frozen=True)
class ImageUpdate:
    row_number: int
    image_formula: str


def build_image_updates(
    rows: list[PurchaseImageRow],
    images_by_asin: dict[str, str],
    *,
    since: date | None = None,
) -> list[ImageUpdate]:
    updates: list[ImageUpdate] = []
    for row in rows:
        if since is not None and (row.purchase_date is None or row.purchase_date < since):
            continue
        if row.asin not in images_by_asin:
            continue
        expected = images_by_asin[row.asin].strip()
        if expected == row.image_formula.strip():
            continue
        updates.append(ImageUpdate(row_number=row.row_number, image_formula=expected))
    return updates


ASIN_PATTERN = re.compile(r"^B0[A-Z0-9]{8}$")
SHEET_EPOCH = date(1899, 12, 30)


def find_header_row(values: list[list[Any]]) -> int:
    for index, row in enumerate(values):
        names = [str(cell).strip() for cell in row]
        if any("ASIN" == n for n in names) and any("画像" in n for n in names):
            return index
    raise ValueError("ASIN列と画像列を持つヘッダー行が見つかりません")


def _column_index(header: list[Any], predicate) -> int | None:
    for index, cell in enumerate(header):
        if predicate(str(cell).strip()):
            return index
    return None


def _cell(row: list[Any], index: int | None) -> str:
    if index is None or index >= len(row):
        return ""
    return str(row[index]).strip()


def parse_image_map(values: list[list[Any]], header_row_index: int) -> dict[str, str]:
    header = values[header_row_index]
    asin_index = _column_index(header, lambda n: n == "ASIN")
    image_index = _column_index(header, lambda n: "画像" in n)

    images: dict[str, str] = {}
    for row in values[header_row_index + 1 :]:
        asin = _cell(row, asin_index)
        if not ASIN_PATTERN.match(asin):
            continue
        image = _cell(row, image_index)
        if asin not in images or (not images[asin] and image):
            images[asin] = image
    return images


def parse_purchase_date(value: Any) -> date | None:
    text = str(value).strip()
    if not text:
        return None
    try:
        return SHEET_EPOCH + timedelta(days=int(float(text)))
    except ValueError:
        pass
    for fmt in ("%Y-%m-%d", "%Y/%m/%d"):
        try:
            return datetime.strptime(text, fmt).date()
        except ValueError:
            continue
    return None


def parse_purchase_rows(values: list[list[Any]], header_row_index: int) -> list[PurchaseImageRow]:
    header = values[header_row_index]
    asin_index = _column_index(header, lambda n: n == "ASIN")
    image_index = _column_index(header, lambda n: "画像" in n)
    date_index = _column_index(header, lambda n: n == "購入日")

    rows: list[PurchaseImageRow] = []
    for offset, row in enumerate(values[header_row_index + 1 :], start=header_row_index + 2):
        asin = _cell(row, asin_index)
        if not ASIN_PATTERN.match(asin):
            continue
        rows.append(
            PurchaseImageRow(
                row_number=offset,
                asin=asin,
                image_formula=_cell(row, image_index),
                purchase_date=parse_purchase_date(_cell(row, date_index)),
            )
        )
    return rows
