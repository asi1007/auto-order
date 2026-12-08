from collections.abc import Callable

from domain.value_objects.balance import Balance
from usecases.reorder_candidates import format_balance_summary


def test_reorder_balance_shows_signed_cny_and_jpy() -> None:
    assert format_balance_summary(lambda: Balance(-1234.5, 0)) == (
        "イーウー利用可能残高：-1,234.50元 ／ JPY口座 0円"
    )


def test_reorder_balance_does_not_treat_fetch_failure_as_zero() -> None:
    def unavailable() -> Balance:
        raise RuntimeError("login failed")

    fetch: Callable[[], Balance] = unavailable
    assert format_balance_summary(fetch) == "イーウー利用可能残高：取得できず"


def test_wallet_response_uses_available_amounts() -> None:
    from infrastructure.order_automation import parse_available_wallet_balance

    rows = [
        {"currency": "CNY", "balance": "30000", "available_balance": "22796.05"},
        {"currency": "JPY", "balance": "0", "available_balance": "0"},
    ]
    assert parse_available_wallet_balance(rows) == Balance(22796.05, 0)


def test_reorder_reuses_chrome_only_after_headless_fails() -> None:
    from pathlib import Path
    from unittest.mock import Mock

    from reorder_candidates import read_yiwu_balance_with_fallback

    events: list[Path | None] = []

    def read(state: Path | None) -> Balance:
        events.append(state)
        if state is None:
            raise RuntimeError("login failed")
        assert state.is_file()
        assert state.stat().st_mode & 0o777 == 0o600
        return Balance(10, 0)

    export = Mock()
    assert read_yiwu_balance_with_fallback(None, read=read, export=export) == Balance(10, 0)
    assert len(events) == 2
    temporary_state = events[1]
    assert temporary_state is not None
    export.assert_called_once_with(temporary_state)
    assert not temporary_state.exists()


def test_order_estimate_is_next_to_available_balance() -> None:
    from usecases.reorder_candidates import place_order_estimate_after_balance

    assert place_order_estimate_after_balance(
        "イーウー利用可能残高：10元", "合計発注目安額 ¥1,234\n\n- 商品"
    ) == ("イーウー利用可能残高：10元 → 合計発注目安額 ¥1,234", "- 商品")
    assert place_order_estimate_after_balance(
        "イーウー利用可能残高：10元", "該当商品なし"
    ) == ("イーウー利用可能残高：10元", "該当商品なし")
