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
