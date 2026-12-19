from usecases.reorder_candidates import build_candidate_description


def test_uses_only_target_sales_inventory_days_at_or_below_threshold() -> None:
    headers = ["商品名", "在庫日数", "発注量目安", "ASIN", "目標売上\n在庫日数", "FBA\n在庫日数", "週平均2周分", "原価"]
    rows = [
        headers,
        ["候補1", 100, 24.5, "B000000001", 72, 90, 3.125, 100],
        ["対象外2", 65, 0, "B000000002", "エラー", 1],
        ["候補3", 100, "", "B000000003", 71],
        ["候補4", 100, 2, "B000000006", 60, 80, 0, 50],
        ["通常在庫のみ", 60, 2, "B000000007", 72.001, 80, 0, 50],
        ["対象外", 80, 50, "B000000004", 73, 72.001],
        ["広告経由", 3, 50, "", 3, 3],
        ["数値なし", "", 50, "B000000005", "#DIV/0!", False],
    ]

    count, description = build_candidate_description(rows)

    assert count == 3
    assert [line.split("]")[0] for line in description.splitlines() if line.startswith("- [")] == [
        "- [候補4",
        "- [候補3",
        "- [候補1",
    ]
    assert "合計発注目安額 ¥2,550（算出できた2商品の小計、1商品は金額未算出）" in description
    assert "3.13個/日" in description
    assert "発注7.8日分" in description
    assert "発注額 ¥2,450" in description
    assert "発注額 ¥100" in description
    assert "発注額未算出" in description
    assert "発注日数算出不可" in description
    assert "0個/日" in description
    assert "販売数未取得" in description
    assert "[候補1](https://www.amazon.co.jp/dp/B000000001)｜24.5個" in description
    assert "対象外2" not in description
    assert "通常在庫のみ" not in description
    assert "FBA在庫" not in description
    assert "候補3](https://www.amazon.co.jp/dp/B000000003)｜数量未設定" in description
    assert "目標売上在庫 72日" in description
    assert "対象外" not in description
    assert "広告経由" not in description


def test_empty_candidate_list_is_reported() -> None:
    headers = ["ASIN", "商品名", "発注量目安", "目標売上在庫日数", "週平均2周分", "原価"]
    assert build_candidate_description([headers]) == (0, "該当商品なし")


def test_retains_held_products_without_counting_them_in_the_order() -> None:
    headers = ["ASIN", "商品名", "発注量目安", "目標売上在庫日数", "週平均2周分", "原価"]
    rows = [
        headers,
        ["B000000001", "候補", 10, 72, 2, 100],
        ["B000000002", "保留商品", 20, 69, 3, 100],
        ["B000000003", "在庫回復", 20, 85, 3, 100],
    ]
    count, description = build_candidate_description(
        rows, held_products={
            "B000000002": "旧商品名",
            "B000000003": "在庫回復",
            "B000000004": "未掲載商品",
        },
    )

    assert count == 1
    active, held = description.split("\n\n保留中\n")
    assert "¥1,000" in active
    assert "B000000002" not in active
    assert held.splitlines() == [
        "- [保留商品](https://www.amazon.co.jp/dp/B000000002)"
        "｜20個｜3個/日｜発注6.7日分｜発注額 ¥2,000｜目標売上在庫 69日",
        "- [在庫回復](https://www.amazon.co.jp/dp/B000000003)"
        "｜20個｜3個/日｜発注6.7日分｜発注額 ¥2,000｜目標売上在庫 85日",
        "- [未掲載商品](https://www.amazon.co.jp/dp/B000000004)"
        "｜数量未設定｜販売数未取得｜発注日数算出不可｜発注額未算出｜目標売上在庫日数未取得",
    ]


def test_plans_only_blank_order_cells_with_positive_integer_candidate_quantities() -> None:
    from usecases.reorder_candidates import plan_order_quantities

    rows = [
        ["発注数", "目標売上\n在庫日数", "ASIN", "発注量目安"],
        ["", 72, "B000000001", 300.0],
        ["", 69, "B000000002", 200],
        [200, 68, "B000000003", 100],
        ["", 60, "B000000004", 100],
        ["", 73, "B000000005", 100],
        ["", 60, "B000000006", 0],
        ["", 60, "B000000007", 1.5],
        ["", 60, "B000000008", ""],
        ["", 60, "", 100],
        ["", 60, "B000000009", 100],
        ["", 80, "B000000009", 100],
    ]
    order_cells = [["発注数"], [], [], [200], ['=""']]
    assert plan_order_quantities(
        rows, order_cells, header_row=5, held_products={"B000000002": "保留"}
    ) == {"A6": 300}


def test_writes_and_verifies_order_quantities_in_one_batch() -> None:
    from unittest.mock import Mock

    from gspread import Worksheet
    from reorder_candidates import write_order_quantities

    sheet = Mock(spec=Worksheet)
    sheet.get.return_value = [["発注数"]]
    sheet.batch_get.return_value = [[[300]], [[400]]]
    rows = [
        ["ASIN", "発注数", "発注量目安", "目標売上在庫日数"],
        ["B000000001", "", 300, 60],
        ["B000000002", "", 400, 70],
    ]

    assert write_order_quantities(sheet, rows, {}) == 2
    sheet.batch_update.assert_called_once_with(
        [{"range": "B6", "values": [[300]]}, {"range": "B7", "values": [[400]]}],
        raw=True,
    )
