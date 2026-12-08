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
from infrastructure.session_order_automation import SessionOrderAutomation
from infrastructure.yiwu_chrome_session import export_yiwu_chrome_session
from infrastructure.app_config import AppConfig
from infrastructure.repositories.base_sheets_repository import BaseSheetsRepository
from todoist_api import TodoistLinkTask, load_todoist_token
from sales_data.infrastructure.sheets.layout import HEADER_ROW, SALES_SHEET_NAME, find_column
from sales_data.infrastructure.sheets.spreadsheet_client import GOOGLE_SHEETS_TIMEOUT_SECONDS
from usecases.reorder_candidates import (
    BALANCE_UNAVAILABLE,
    REORDER_DAYS,
    REQUIRED_HEADERS,
    TARGET_INVENTORY_HEADER,
    build_candidate_description,
    format_balance_summary,
    place_order_estimate_after_balance,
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


def main() -> int:
    parser = argparse.ArgumentParser(description=f"{TARGET_INVENTORY_HEADER}から発注候補を抽出してTodoistへ登録")
    parser.add_argument("--publish", action="store_true", help="Todoistへ登録する")
    parser.add_argument("--balance-state", type=Path, help="一時的な Playwright セッションを使う")
    args = parser.parse_args()

    config = AppConfig.from_dotenv(dotenv_path=str(PROJECT_DIR / ".env"))
    credentials_file = str(PROJECT_DIR / config.credentials_file)
    client = gspread.service_account(filename=credentials_file, scopes=gspread.auth.READONLY_SCOPES)
    client.set_timeout(GOOGLE_SHEETS_TIMEOUT_SECONDS)
    repository = BaseSheetsRepository(credentials_file, client=client)
    sheet = repository.open_worksheet(config.sales_url, SALES_SHEET_NAME)
    headers = sheet.row_values(HEADER_ROW)
    end = rowcol_to_a1(sheet.row_count, max(find_column(headers, name) for name in REQUIRED_HEADERS))
    rows = sheet.get(f"A{HEADER_ROW}:{end}", value_render_option=ValueRenderOption.unformatted)
    held_products = json.loads(HOLDS_PATH.read_text()) if HOLDS_PATH.exists() else {}
    count, candidates = build_candidate_description(rows, held_products=held_products)
    day = datetime.now(ZoneInfo("Asia/Tokyo")).date()
    title = f"{TITLE} {day.isoformat()}（{count}商品）"
    balance_summary = format_balance_summary(lambda: read_yiwu_balance_with_fallback(args.balance_state))
    balance_available = balance_summary != BALANCE_UNAVAILABLE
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
    created = TodoistLinkTask(token).create(title, url, day, description, dedup_title=TITLE)
    print(json.dumps({
        "timestamp": datetime.now(timezone.utc).isoformat(),
        "level": "INFO",
        "version": tomllib.loads((PROJECT_DIR / "pyproject.toml").read_text())["project"]["version"],
        "logger": "reorder_candidates",
        "message": "発注候補をTodoistへ登録" if created else "当日の発注候補は登録済み",
        "context": {"product_count": count, "balance_available": balance_available},
    }, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
