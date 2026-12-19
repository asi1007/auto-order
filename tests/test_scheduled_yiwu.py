from pathlib import Path
from unittest.mock import MagicMock, Mock

import pytest

import infrastructure.session_order_automation as sessions
import infrastructure.yp_weekly_export as weekly
from domain.value_objects.balance import Balance
from reorder_candidates import read_yiwu_balance_with_fallback


@pytest.fixture
def scheduled(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> MagicMock:
    monkeypatch.setenv("HOME", str(tmp_path))
    monkeypatch.setenv("YIWU_HEADLESS_ONLY", "1")
    monkeypatch.setenv("HEADLESS", "false")
    forbidden = Mock(side_effect=AssertionError("対話用の認証を使用"))
    monkeypatch.setattr(weekly, "SessionOrderAutomation", forbidden)
    monkeypatch.setattr(weekly, "export_yiwu_chrome_session", forbidden)
    manager = MagicMock()
    monkeypatch.setattr(sessions, "sync_playwright", lambda: manager)
    return manager.__enter__.return_value.chromium.launch


def balance() -> Balance:
    forbidden = Mock(side_effect=AssertionError("直接ログインまたはChrome拡張を使用"))
    return read_yiwu_balance_with_fallback(None, read=forbidden, export=forbidden)


def saved_state() -> Path:
    from yiwu_arrivals.session import session_path

    path = session_path()
    path.parent.mkdir(parents=True)
    path.write_text('{"cookies":[],"origins":[]}')
    path.chmod(0o600)
    return path


@pytest.mark.parametrize("operation", ["balance", "weekly"])
def test_missing_session_stops_before_browser(scheduled: MagicMock, tmp_path: Path, operation: str) -> None:
    with pytest.raises(RuntimeError, match="認証"):
        if operation == "balance":
            balance()
        else:
            weekly.download_orders(tmp_path / "report.xlsx")
    scheduled.assert_not_called()


@pytest.mark.parametrize("unsafe", ["permissions", "symlink", "invalid"])
def test_unsafe_state_never_reaches_browser(scheduled: MagicMock, unsafe: str) -> None:
    path = saved_state()
    if unsafe == "permissions":
        path.chmod(0o644)
    elif unsafe == "symlink":
        path.symlink_to(path.rename(path.with_suffix(".other")))
    else:
        path.write_text("{")
    with pytest.raises((RuntimeError, PermissionError), match="認証"):
        balance()
    scheduled.assert_not_called()


def test_balance_uses_only_saved_headless_session(scheduled: MagicMock) -> None:
    saved_state()
    browser = scheduled.return_value
    page = browser.new_page.return_value
    response = page.expect_response.return_value.__enter__.return_value.value
    response.ok = True
    response.json.return_value = {"status": True, "data": [
        {"currency": "JPY", "available_balance": "2"}, {"currency": "CNY", "available_balance": "1"},
    ]}
    assert balance() == Balance(1, 2)
    scheduled.assert_called_once_with(headless=True)
    assert browser.new_page.call_args.kwargs["storage_state"] == {"cookies": [], "origins": []}
    browser.close.assert_called_once()


def test_weekly_exports_only_from_headless_order_list(
    scheduled: MagicMock, tmp_path: Path, monkeypatch: pytest.MonkeyPatch,
) -> None:
    saved_state()
    browser = scheduled.return_value
    page = browser.new_page.return_value
    page.locator.return_value.inner_text.return_value = "Y0806-261104010"
    export = Mock()
    monkeypatch.setattr(weekly, "_export_order_file", export)
    destination = tmp_path / "orders.xlsx"
    weekly.download_orders(destination)
    scheduled.assert_called_once_with(headless=True)
    assert browser.new_page.call_args.kwargs["storage_state"] == {"cookies": [], "origins": []}
    page.get_by_text.return_value.dispatch_event.assert_called_once_with("click")
    export.assert_called_once_with(page, destination)
    browser.close.assert_called_once()


def test_expired_session_stops_before_export(
    scheduled: MagicMock, tmp_path: Path, monkeypatch: pytest.MonkeyPatch,
) -> None:
    saved_state()
    browser = scheduled.return_value
    page = browser.new_page.return_value
    page.url = "https://yp.buyer-central.com/login"
    page.get_by_text.return_value.dispatch_event.side_effect = TimeoutError()
    export = Mock()
    monkeypatch.setattr(weekly, "_export_order_file", export)
    with pytest.raises(RuntimeError, match="認証"):
        weekly.download_orders(tmp_path / "orders.xlsx")
    export.assert_not_called()
    browser.close.assert_called_once()
