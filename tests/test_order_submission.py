from __future__ import annotations

from contextlib import contextmanager
from typing import Callable
from unittest.mock import Mock

import pytest

from domain.value_objects.order_submission import OrderSubmission, is_order_submit_request
from infrastructure.order_automation import OrderAutomation, OrderRejectedError

STOCK_SHORTAGE_MESSAGE = "商品 Ring Tool: 型号:韩度白色放大镜 の在庫は 999 です。商品数量を再選択してください"
SUBMIT_URL = "https://api.buyer-central.com/api/client/purchases/orders/cart"


class TestOrderSubmission:
    def test_在庫不足で拒否された応答は理由つきで不成立になる(self) -> None:
        submission = OrderSubmission.from_response(
            {"data": {}, "message": STOCK_SHORTAGE_MESSAGE, "code": 10400, "status": False}
        )

        assert submission.accepted is False
        assert submission.message == STOCK_SHORTAGE_MESSAGE

    def test_成功した応答は成立になる(self) -> None:
        submission = OrderSubmission.from_response({"data": {}, "message": "操作成功", "code": 10000, "status": True})

        assert submission.accepted is True

    def test_status_が無い応答は成立と断定しない(self) -> None:
        assert OrderSubmission.from_response({"message": "?"}).accepted is False


class TestIsOrderSubmitRequest:
    def test_カートからの注文提出だけを拾う(self) -> None:
        assert is_order_submit_request("POST", SUBMIT_URL) is True

    @pytest.mark.parametrize(
        ("method", "url"),
        [
            ("GET", SUBMIT_URL),
            ("POST", "https://api.buyer-central.com/api/client/purchases/orders/cart/check-price"),
            ("POST", "https://api.buyer-central.com/api/client/cart/select-preview"),
        ],
    )
    def test_提出以外の通信は拾わない(self, method: str, url: str) -> None:
        assert is_order_submit_request(method, url) is False


class _FakeResponse:
    def __init__(self, body: dict) -> None:
        self._body = body
        self.url = SUBMIT_URL
        self.request = Mock(method="POST")

    def json(self) -> dict:
        return self._body


class _FakeResponseInfo:
    def __init__(self, response: _FakeResponse) -> None:
        self.value = response


class _FakeButton:
    def __init__(self, exists: bool) -> None:
        self._exists = exists
        self.first = self

    def count(self) -> int:
        return 1 if self._exists else 0

    def click(self) -> None:
        pass


class _FakeDialog:
    def wait_for(self, state: str, timeout: int) -> None:
        pass

    def locator(self, selector: str) -> _FakeButton:
        return _FakeButton(exists="提出" in selector)


class _FakeSubmitPage:
    def __init__(self, body: dict) -> None:
        self._response = _FakeResponse(body)
        self.predicates: list[Callable] = []

    def locator(self, selector: str) -> _FakeDialog:
        return _FakeDialog()

    @contextmanager
    def expect_response(self, predicate: Callable, timeout: int):
        self.predicates.append(predicate)
        yield _FakeResponseInfo(self._response)

    def wait_for_load_state(self, state: str, timeout: int) -> None:
        pass


@pytest.fixture
def automation(monkeypatch: pytest.MonkeyPatch) -> OrderAutomation:
    monkeypatch.setattr("infrastructure.order_automation.time.sleep", lambda _: None)
    return OrderAutomation(headless=True, email="a@example.com", password="pw")


class TestClickDialogConfirm:
    def test_YP_が拒否したら理由つきで止める(self, automation: OrderAutomation) -> None:
        page = _FakeSubmitPage({"message": STOCK_SHORTAGE_MESSAGE, "code": 10400, "status": False})

        with pytest.raises(OrderRejectedError) as excinfo:
            automation._click_dialog_confirm(page)

        assert STOCK_SHORTAGE_MESSAGE in str(excinfo.value)
        assert page.predicates[0](page._response) is True

    def test_YP_が受け付けたら続行する(self, automation: OrderAutomation) -> None:
        page = _FakeSubmitPage({"message": "操作成功", "code": 10000, "status": True})

        automation._click_dialog_confirm(page)
