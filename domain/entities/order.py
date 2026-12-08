from __future__ import annotations

from dataclasses import dataclass


UNIT_PRICE_DECIMALS = 4


@dataclass(frozen=True)
class Order:
    asin: str
    product_name: str
    purchase_url: str
    order_quantity: int
    # 売上/日（Sales）シートに記録されている発注量（仕入管理への記録に使用）
    sales_order_quantity: int = 0
    sales_product_name: str = ""
    color_size_spec: str = ""
    unit_price: float | None = None
    chatwork_message: str = ""
    chatwork_attachment: str = ""
    image_text: str = ""
    remark_text: str = ""
    delivery_category: str = ""
    material_name: str = ""
    sales_units_per_purchase_unit: int = 1
    lot_size: int = 1
    quantity_per_item: int = 1
    selling_price: float | None = None
    weight: str = ""
    height: str = ""
    length: str = ""
    width: str = ""

    @property
    def normalized_purchase_url(self) -> str:
        return str(self.purchase_url).strip().rstrip("/")

    @property
    def effective_lot_size(self) -> int:
        return max(int(self.lot_size or 1), 1)

    @property
    def is_lot_priced(self) -> bool:
        # 1688 の規格は「12*20(100个)」のようにロット（袋）単位で売られ、単価もその1袋分。
        # 星球彩印のような印刷依頼は 1688 ではなく規格マッチも効かないので、枚数で伝える。
        return self.effective_lot_size > 1 and "1688.com" in self.normalized_purchase_url

    @property
    def form_spec_name(self) -> str:
        # 新UI（2026-06〜）では「商品仕様」が必須項目。空なら商品名を流用してフォーム送信を通す。
        # 仕入情報シートは選択軸（款式 × サイズ）ごとに改行して持つので、1行に並べ直す
        axes = [line.strip() for line in str(self.color_size_spec or "").splitlines() if line.strip()]
        return " ".join(axes) or self.product_name

    @property
    def form_quantity(self) -> int:
        # フォームの数量欄は 1688 の販売単位で読まれる。枚数を入れると桁が違う発注に見える。
        if not self.is_lot_priced:
            return self.order_quantity
        return self.order_quantity // self.effective_lot_size

    @property
    def unit_price_for_form(self) -> str:
        if self.unit_price is None:
            return ""
        if self.unit_price <= 0:
            return ""
        # 数量をロット数で入れるので、単価もロット単価（＝1688の規格単価）に戻す
        multiplier = self.effective_lot_size if self.is_lot_priced else 1
        lot_unit_price = round(float(self.unit_price) * multiplier, UNIT_PRICE_DECIMALS)
        # フォーム入力は文字列でOK
        if lot_unit_price.is_integer():
            return str(int(lot_unit_price))
        return str(lot_unit_price)


