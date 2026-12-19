import argparse
from collections.abc import Callable
from datetime import datetime, timezone
import json
from pathlib import Path
from tempfile import TemporaryDirectory
import tomllib
from zoneinfo import ZoneInfo

from dotenv import dotenv_values
import gspread
from gspread.utils import ValueRenderOption, rowcol_to_a1

from domain.value_objects.balance import Balance
from infrastructure.order_automation import fetch_available_balance
from infrastructure.session_order_automation import SessionOrderAutomation, scheduled_page
from yiwu_arrivals.session import headless_only
from infrastructure.yiwu_chrome_session import export_yiwu_chrome_session
from infrastructure.app_config import AppConfig
from infrastructure.repositories.base_sheets_repository import BaseSheetsRepository
from todoist_api import TodoistLinkTask, load_todoist_token
from sales_data.infrastructure.sheets.layout import HEADER_ROW, SALES_SHEET_NAME, find_column
from sales_data.infrastructure.sheets.spreadsheet_client import GOOGLE_SHEETS_TIMEOUT_SECONDS
from usecases.reorder_candidates import (
    BALANCE_UNAVAILABLE,
    ORDER_QUANTITY_HEADER,
    REORDER_DAYS,
    REQUIRED_HEADERS,
    TARGET_INVENTORY_HEADER,
    build_candidate_description,
    format_balance_summary,
    place_order_estimate_after_balance,
    plan_order_quantities,
)

PROJECT_DIR = Path(__file__).resolve().parent
TITLE = "発注候補の確認"
HOLDS_PATH = PROJECT_DIR / "data" / "reorder-holds.json"


def read_yiwu_balance(storage_state: Path | None = None) -> Balance:
    credentials = dotenv_values(PROJECT_DIR.parent / "automate-yiwu" / ".env")
    browser = SessionOrderAutomation(
        headless=True,
        email=credentials.get("BUYER_CENTRAL_EMAIL"),
        password=credentials.get("BUYER_CENTRAL_PASSWORD"),
    )
    try:
        if storage_state is not None:
            browser.start_session_browser(storage_state)
        else:
            browser.start_browser()
            if not browser.login():
                raise RuntimeError("イーウーにログインできません")
        return browser.fetch_available_balance()
    finally:
        browser.close_browser()


def read_yiwu_balance_with_fallback(
    storage_state: Path | None,
    *,
    read: Callable[[Path | None], Balance] = read_yiwu_balance,
    export: Callable[[Path], None] = export_yiwu_chrome_session,
) -> Balance:
    if headless_only():
        with scheduled_page() as page:
            return fetch_available_balance(page)
    if storage_state is not None:
        return read(storage_state)
    try:
        return read(None)
    except Exception:
        with TemporaryDirectory(prefix="yiwu-balance-") as directory:
            state = Path(directory) / "state.json"
            state.touch(mode=0o600)
            export(state)
            return read(state)


def write_order_quantities(
    sheet: gspread.Worksheet, rows: list[list[object]], held_products: dict[str, str]
) -> int:
    column = find_column(rows[0], ORDER_QUANTITY_HEADER)
    first = rowcol_to_a1(HEADER_ROW, column)
    last = rowcol_to_a1(HEADER_ROW + len(rows) - 1, column)
    order_cells = sheet.get(f"{first}:{last}", value_render_option=ValueRenderOption.formula)
    updates = plan_order_quantities(rows, order_cells, header_row=HEADER_ROW, held_products=held_products)
    if not updates:
        return 0
    ranges = list(updates)
    sheet.batch_update([{"range": cell, "values": [[quantity]]} for cell, quantity in updates.items()], raw=True)
    actual = sheet.batch_get(ranges, value_render_option=ValueRenderOption.unformatted)
    if list(actual) != [[[quantity]] for quantity in updates.values()]:
        raise RuntimeError("売上/日の発注数を反映後に確認できませんでした")
    return len(updates)


def main() -> int:
    parser = argparse.ArgumentParser(description=f"{TARGET_INVENTORY_HEADER}から発注候補を抽出してTodoistへ登録")
    parser.add_argument("--publish", action="store_true", help="売上/日の発注数へ入力してTodoistへ登録する")
    parser.add_argument("--balance-state", type=Path, help="一時的な Playwright セッションを使う")
    args = parser.parse_args()

    config = AppConfig.from_dotenv(dotenv_path=str(PROJECT_DIR / ".env"))
    credentials_file = str(PROJECT_DIR / config.credentials_file)
    scopes = gspread.auth.DEFAULT_SCOPES if args.publish else gspread.auth.READONLY_SCOPES
    client = gspread.service_account(filename=credentials_file, scopes=scopes)
    client.set_timeout(GOOGLE_SHEETS_TIMEOUT_SECONDS)
    repository = BaseSheetsRepository(credentials_file, client=client)
    sheet = repository.open_worksheet(config.sales_url, SALES_SHEET_NAME)
    headers = sheet.row_values(HEADER_ROW)
    required_headers = (*REQUIRED_HEADERS, ORDER_QUANTITY_HEADER) if args.publish else REQUIRED_HEADERS
    end = rowcol_to_a1(sheet.row_count, max(find_column(headers, name) for name in required_headers))
    rows = sheet.get(f"A{HEADER_ROW}:{end}", value_render_option=ValueRenderOption.unformatted)
    held_products = json.loads(HOLDS_PATH.read_text()) if HOLDS_PATH.exists() else {}
    count, candidates = build_candidate_description(rows, held_products=held_products)
    written_count = write_order_quantities(sheet, rows, held_products) if args.publish else 0
    day = datetime.now(ZoneInfo("Asia/Tokyo")).date()
    title = f"{TITLE} {day.isoformat()}（{count}商品）"
    balance_summary = format_balance_summary(lambda: read_yiwu_balance_with_fallback(args.balance_state))
    balance_available = balance_summary != BALANCE_UNAVAILABLE
    if not balance_available and headless_only():
        balance_summary += "（定期確認の認証状態・接続を確認してください）"
    balance_summary, candidates = place_order_estimate_after_balance(balance_summary, candidates)
    description = f"{balance_summary}\n\n" + f"{TARGET_INVENTORY_HEADER}が{REORDER_DAYS}日以下。数量は発注量目安、日販は直近7日平均、発注日数は発注量目安÷日販、金額は発注量目安×原価。\n\n{candidates}"
    if not args.publish:
        print(title)
        print(description)
        return 0

    token = load_todoist_token()
    if not token:
        raise RuntimeError("Todoist APIトークンが設定されていません")
    url = f"https://docs.google.com/spreadsheets/d/{sheet.spreadsheet.id}/edit?gid={sheet.id}"
    created = TodoistLinkTask(token).create(title, url, day, description, dedup_title=TITLE, daily=True)
    print(json.dumps({
        "timestamp": datetime.now(timezone.utc).isoformat(),
        "level": "INFO",
        "version": tomllib.loads((PROJECT_DIR / "pyproject.toml").read_text())["project"]["version"],
        "logger": "reorder_candidates",
        "message": "発注候補をTodoistへ登録" if created else "当日の発注候補は登録済み",
        "context": {"product_count": count, "order_quantities_written": written_count, "balance_available": balance_available},
    }, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
