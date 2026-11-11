from __future__ import annotations

import re
from typing import Callable

# ここの語彙は運用しながら育てる。判定を変えたいときはこのファイルだけ触る。

SHORTAGE_KEYWORDS: tuple[str, ...] = (
    "在庫不足",
    "在庫なく",
    "在庫がなく",
    "足りな",
    "足らな",
    "不足",
    # 倉庫からは「無い」を「いない」と書いてくることがある（例: 商品梱包がいなくて）
    "がいなくて",
    "がいない",
    "がいません",
    "在庫0",
    "在庫ゼロ",
    "全部使い",
    "使い切",
)

REQUEST_KEYWORDS: tuple[str, ...] = (
    "再注文",
    "再発注",
    "注文して",
    "発注して",
    "購入して",
)

CATEGORY_MESSAGE_KEYWORDS: dict[str, tuple[str, ...]] = {
    "OPP": ("opp",),
    "プチプチ": ("プチプチ", "ぷちぷち", "気泡", "エアキャップ"),
    "ダンボール": ("ケース", "ダンボール", "段ボール", "箱", "ボックス"),
    "袋": ("袋", "ぶくろ"),
}

CATEGORY_MATERIAL_PREDICATES: dict[str, Callable[[str], bool]] = {
    "OPP": lambda name: "OPP" in name,
    "プチプチ": lambda name: "プチプチ" in name,
    "ダンボール": lambda name: "ダンボール" in name or "段ボール" in name,
    "袋": lambda name: "袋" in name or "OPP" in name or "プチプチ" in name,
}


PAPER_SIZE_PATTERN = re.compile(r"(?<![A-Za-z0-9])(?:[AB][0-9]|[2-4]?L)(?![A-Za-z0-9])", re.IGNORECASE)

SHORTAGE_REPORT_PATTERN = re.compile(r"足りな|足らな|在庫.{0,8}(?:不足|なく|0|ゼロ)|(?:が|は|も)不足(?:です|して|の)")
