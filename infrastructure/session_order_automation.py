from __future__ import annotations

import json
import re
from collections.abc import Iterator
from contextlib import contextmanager
from pathlib import Path
from typing import Any

from playwright.sync_api import Page
from yiwu_arrivals.session import AUTH_REQUIRED, load_session

from domain.entities.order import Order
from infrastructure.order_automation import BASE_URL, OrderAutomation, sync_playwright


COOKIE_FIELDS = frozenset({"name", "value", "domain", "path", "expires", "httpOnly", "secure", "sameSite"})


def portable_storage_state(state: dict[str, Any]) -> dict[str, Any]:
    return {
        "cookies": [{key: value for key, value in cookie.items() if key in COOKIE_FIELDS} for cookie in state.get("cookies", [])],
        "origins": state.get("origins", []),
    }


@contextmanager
def scheduled_page() -> Iterator[Page]:
    state = portable_storage_state(load_session())
    with sync_playwright() as playwright:
        browser = playwright.chromium.launch(headless=True)
        try:
            page = browser.new_page(storage_state=state, viewport={"width": 1920, "height": 1080})
            page.set_default_timeout(12000)
            try:
                yield page
            except Exception:
                if "/login" in page.url:
                    raise RuntimeError(AUTH_REQUIRED) from None
                raise
        finally:
            browser.close()


def open_all_orders(page: Page) -> None:
    page.goto(f"{BASE_URL}/order/list", wait_until="domcontentloaded")
    page.get_by_text(re.compile(r"^すべて\(\d+\)$")).dispatch_event("click")
    page.wait_for_function("pattern => new RegExp(pattern).test(document.body.innerText)", arg=OrderAutomation.ORDER_NUMBER_PATTERN)


class SessionOrderAutomation(OrderAutomation):
    def start_session_browser(self, session_path: Path) -> None:
        if session_path.stat().st_mode & 0o077:
            raise PermissionError("セッションファイルの権限を600にしてください")
        state = portable_storage_state(json.loads(session_path.read_text()))
        self.playwright = sync_playwright().start()
        self.browser = self.playwright.chromium.launch(headless=True)
        self.context = self.browser.new_context(storage_state=state, viewport={"width": 1920, "height": 1080})
        self.page = self.context.new_page()

    @staticmethod
    def _choose_spec_index(labels: list[str], desired: str) -> int | None:
        matches = [index for index, label in enumerate(labels) if label.strip() == desired.strip()]
        return matches[0] if len(matches) == 1 else None

    def click_match(self, page: Any, label: str, idx: int) -> bool:
        if not super().click_match(page, label, idx):
            raise RuntimeError(f"{label}を実行できないため発注を停止しました")
        return True

    def match_spec(self, page: Any, idx: int, desired_spec: str, asin: str = "") -> bool:
        if not super().match_spec(page, idx, desired_spec, asin):
            raise RuntimeError(f"規格を照合できないため発注を停止しました: {asin}")
        return True

    def _restore_unit_price(self, page: Any, idx: int, order_info: Order) -> None:
        pass

    def _snapshot_latest_order_number(self, page: Any) -> str | None:
        open_all_orders(page)
        numbers = re.findall(self.ORDER_NUMBER_PATTERN, page.locator("body").inner_text())
        return numbers[0] if numbers else None
