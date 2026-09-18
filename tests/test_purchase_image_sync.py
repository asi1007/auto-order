from datetime import date

from domain.services.purchase_image_sync import PurchaseImageRow, build_image_updates


def _row(row_number: int, asin: str, image_formula: str, purchase_date: date | None = date(2026, 9, 10)):
    return PurchaseImageRow(
        row_number=row_number, asin=asin, image_formula=image_formula, purchase_date=purchase_date
    )


IMAGE_A = '=HYPERLINK("https://www.amazon.co.jp/dp/B0AAAAAAAA", IMAGE("https://example.com/a.jpg"))'
IMAGE_B = '=HYPERLINK("https://www.amazon.co.jp/dp/B0BBBBBBBB", IMAGE("https://example.com/b.jpg"))'


def test_別商品の画像が入っている行は正しい画像に差し替える():
    updates = build_image_updates([_row(10, "B0AAAAAAAA", IMAGE_B)], {"B0AAAAAAAA": IMAGE_A})

    assert [(u.row_number, u.image_formula) for u in updates] == [(10, IMAGE_A)]


def test_一致している行は対象外():
    updates = build_image_updates([_row(10, "B0AAAAAAAA", IMAGE_A)], {"B0AAAAAAAA": IMAGE_A})

    assert updates == []


def test_売上日に行が無いASINは触らない():
    updates = build_image_updates([_row(10, "B0ZZZZZZZZ", IMAGE_B)], {"B0AAAAAAAA": IMAGE_A})

    assert updates == []


def test_売上日の画像が未登録なら誤った画像を消す():
    updates = build_image_updates([_row(10, "B0AAAAAAAA", IMAGE_B)], {"B0AAAAAAAA": ""})

    assert [(u.row_number, u.image_formula) for u in updates] == [(10, "")]


def test_売上日も現在も空なら対象外():
    updates = build_image_updates([_row(10, "B0AAAAAAAA", "")], {"B0AAAAAAAA": ""})

    assert updates == []


def test_since_より前の購入日は対象外():
    rows = [
        _row(10, "B0AAAAAAAA", IMAGE_B, date(2026, 8, 1)),
        _row(11, "B0AAAAAAAA", IMAGE_B, date(2026, 9, 1)),
    ]

    updates = build_image_updates(rows, {"B0AAAAAAAA": IMAGE_A}, since=date(2026, 8, 18))

    assert [u.row_number for u in updates] == [11]


def test_購入日が読めない行はsince指定時の対象外():
    updates = build_image_updates(
        [_row(10, "B0AAAAAAAA", IMAGE_B, None)], {"B0AAAAAAAA": IMAGE_A}, since=date(2026, 8, 18)
    )

    assert updates == []


from domain.services.purchase_image_sync import find_header_row, parse_image_map, parse_purchase_rows


SALES_VALUES = [
    ["ASIN_SELL", "QTY", "IMAGE"],
    ["", "", ""],
    ["ASIN", "", "=F5"],
    ["利益率", "", ""],
    ["ASIN", "発注数", "画像"],
    ["B0AAAAAAAA", 10, IMAGE_A],
    ["", "", ""],
    ["B0BBBBBBBB", 5, ""],
]


def test_ヘッダー行はASINと画像の両方がある行():
    assert find_header_row(SALES_VALUES) == 4


def test_ヘッダー行が無ければ例外():
    try:
        find_header_row([["ASIN", "発注数"]])
    except ValueError:
        return
    raise AssertionError("ValueError が送出されるべき")


def test_売上日から画像を引く():
    assert parse_image_map(SALES_VALUES, 4) == {"B0AAAAAAAA": IMAGE_A, "B0BBBBBBBB": ""}


def test_同じASINが複数行あれば画像のある行を採る():
    values = [
        ["ASIN", "画像"],
        ["B0AAAAAAAA", ""],
        ["B0AAAAAAAA", IMAGE_A],
    ]

    assert parse_image_map(values, 0) == {"B0AAAAAAAA": IMAGE_A}


def test_仕入管理の行を購入日つきで読む():
    values = [
        ["画像", "ASIN", "購入日"],
        [IMAGE_B, "B0AAAAAAAA", 46283],
        ["", "", ""],
        [IMAGE_A, "B0BBBBBBBB", ""],
    ]

    rows = parse_purchase_rows(values, 0)

    assert [(r.row_number, r.asin, r.purchase_date) for r in rows] == [
        (2, "B0AAAAAAAA", date(2026, 9, 18)),
        (4, "B0BBBBBBBB", None),
    ]
