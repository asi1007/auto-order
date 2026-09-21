from __future__ import annotations

import pytest

from usecases.last_orders import LastOrder, _display_width, build_last_orders, format_last_orders


HISTORY = [
    ("OPP袋3", "2026-04-25", "P260425006YP806", "50000"),
    ("OPP袋3", "2026-06-10", "Y0806-260610001", "30000"),
    ("OPP袋8", "2026-06-10", "Y0806-260610002", "20000"),
    ("サンクスカード", "8/28", "Y0806-260828001", "50000"),
    ("アクリル説明書", "2026-09-17", "", "30000"),
]


class Test前回発注の抽出:
    """発注量を決めるには前回いくつ・いつ買ったかが要る。

    注文日は「9/17」「2026-07-29」が混在していて日付順に並べられないため、
    ログの並び順（追記順）を新しさとして扱う。
    """

    def test_同じ資材は最後の行を採る(self) -> None:
        orders = build_last_orders(HISTORY)

        assert orders["OPP袋3"] == LastOrder(
            material_name="OPP袋3", order_date="2026-06-10", quantity=30000, order_number="Y0806-260610001"
        )

    def test_注文番号が無い行は発注が成立していないので採らない(self) -> None:
        assert "アクリル説明書" not in build_last_orders(HISTORY)

    def test_日付が月日だけでもそのまま返す(self) -> None:
        assert build_last_orders(HISTORY)["サンクスカード"].order_date == "8/28"

    def test_個数が空の行は採らない(self) -> None:
        orders = build_last_orders([("OPP袋3", "2026-09-21", "Y0806-260921001", "")])

        assert orders == {}


class Test表示:
    def test_全角が混ざっても桁を揃える(self) -> None:
        text = format_last_orders(build_last_orders(HISTORY), ["OPP袋3", "サンクスカード"])

        starts = {_display_width(line[: line.index("前回")]) for line in text.splitlines()}
        assert len(starts) == 1

    def test_資材ごとに前回発注日と数量を並べる(self) -> None:
        text = format_last_orders(build_last_orders(HISTORY), ["OPP袋3", "OPP袋8"])

        assert text.splitlines() == [
            "OPP袋3               前回 2026-06-10  30,000（Y0806-260610001）",
            "OPP袋8               前回 2026-06-10  20,000（Y0806-260610002）",
        ]

    def test_履歴が無い資材は無しと出す(self) -> None:
        text = format_last_orders(build_last_orders(HISTORY), ["OPP袋14"])

        assert text == "OPP袋14              前回 なし"

    def test_資材を指定しなければ履歴のある全件を出す(self) -> None:
        text = format_last_orders(build_last_orders(HISTORY), [])

        assert len(text.splitlines()) == 3

    def test_該当が無ければ空文字(self) -> None:
        assert format_last_orders({}, []) == ""


@pytest.mark.parametrize("quantity", ["30,000", " 30000 ", "30000.0"])
def test_個数の表記ゆれを数値として読む(quantity: str) -> None:
    orders = build_last_orders([("OPP袋3", "2026-06-10", "Y0806-1", quantity)])

    assert orders["OPP袋3"].quantity == 30000
