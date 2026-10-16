from __future__ import annotations

from dataclasses import dataclass
from urllib.parse import urlparse

# 確認ダイアログの「提出」で YP が叩く注文作成 API。
# 在庫不足などで断られても画面は注文確認のまま変わらず、理由はこの応答の message にしか出ない。
ORDER_SUBMIT_PATH = "/purchases/orders/cart"


def is_order_submit_request(method: str, url: str) -> bool:
    return method == "POST" and urlparse(url).path.endswith(ORDER_SUBMIT_PATH)


@dataclass(frozen=True)
class OrderSubmission:
    accepted: bool
    message: str

    @classmethod
    def from_response(cls, body: dict) -> "OrderSubmission":
        return cls(accepted=body.get("status") is True, message=str(body.get("message") or ""))
