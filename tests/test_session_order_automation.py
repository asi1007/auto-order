from unittest.mock import Mock

import pytest

from infrastructure.session_order_automation import SessionOrderAutomation, portable_storage_state


def test_extension_cookie_metadata_is_removed_without_changing_session() -> None:
    state = {"cookies": [{"name": "sid", "value": "private", "domain": "example.com", "path": "/", "partitionKey": "unsupported"}], "origins": []}
    result = portable_storage_state(state)
    assert result["cookies"][0] == {"name": "sid", "value": "private", "domain": "example.com", "path": "/"}
    assert "partitionKey" in state["cookies"][0]


@pytest.mark.parametrize("labels,target", [(["wrong"], "desired"), (["desired", "desired"], "desired"), (["prefix-desired"], "desired")])
def test_spec_requires_one_exact_match(labels: list[str], target: str) -> None:
    assert SessionOrderAutomation._choose_spec_index(labels, target) is None


def test_spec_selects_exact_match() -> None:
    assert SessionOrderAutomation._choose_spec_index(["wrong", "desired"], "desired") == 1


def test_missing_match_stops_before_order_submission() -> None:
    automation = SessionOrderAutomation(headless=True, email="unused", password="unused")
    page = Mock()
    page.locator.return_value.nth.return_value.wait_for.side_effect = TimeoutError()
    with pytest.raises(RuntimeError, match="マッチ"):
        automation.click_match(page, "店舗名マッチ", 0)


def test_matched_price_is_never_overwritten() -> None:
    automation = SessionOrderAutomation(headless=True, email="unused", password="unused")
    page = Mock()
    automation._restore_unit_price(page, 0, Mock())
    page.locator.assert_not_called()


def test_order_snapshot_selects_all_instead_of_empty_default_status() -> None:
    automation = SessionOrderAutomation(headless=True, email="unused", password="unused")
    page = Mock()
    page.locator.return_value.inner_text.return_value = "Y0806-261104010 Y0806-261104009"
    assert automation._snapshot_latest_order_number(page) == "Y0806-261104010"
    page.get_by_text.return_value.dispatch_event.assert_called_once_with("click")
    page.wait_for_function.assert_called_once()
