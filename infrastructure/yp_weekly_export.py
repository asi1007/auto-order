from datetime import date, datetime
from decimal import Decimal, InvalidOperation
from pathlib import Path
import re
from tempfile import TemporaryDirectory
from time import monotonic

from gspread import Worksheet
from gspread.utils import ValueRenderOption, rowcol_to_a1
from openpyxl import load_workbook
from playwright.sync_api import Page, Response

from infrastructure.session_order_automation import SessionOrderAutomation, open_all_orders, scheduled_page
from yiwu_arrivals.session import headless_only
from reorder_candidates import PROJECT_DIR, dotenv_values, export_yiwu_chrome_session
from sales_data.infrastructure.sheets.layout import HEADER_ROW, find_column
from usecases.yp_weekly_audit import ExportLine, SalesCost

EXPORT_ENDPOINT = "/purchases/orders/exports"
EXPORT_FIELDS = (
    "ステータス", "作成日時", "支払日時", "代行注文番号", "商品リンク", "ASIN",
    "規格", "数量(pcs)", "単価(元)", "提出運賃(元)", "決済商品代金(元)", "決済運賃(元)",
)


def _export_response(response: Response, method: str) -> bool:
    return response.request.method == method and response.url.split("?")[0].endswith(EXPORT_ENDPOINT)


def _export_order_file(page: Page, destination: Path) -> None:
    page.get_by_role("button", name="注文エクスポート", exact=True).click()
    selection = page.get_by_text(re.compile(r"^選択済み\s+\d+\s*/\s*[1-9]\d*$")).first
    selection.wait_for()
    selected, available = map(int, re.findall(r"\d+", selection.inner_text()))
    if selected != available:
        page.get_by_text("すべて選択", exact=True).last.click()
        page.get_by_text(re.compile(rf"^選択済み\s+{available}\s*/\s*{available}$")).first.wait_for()
    with page.expect_response(lambda response: _export_response(response, "POST"), timeout=15000) as pending:
        page.get_by_role("button", name="エクスポート", exact=True).click()
    registration = pending.value.json()
    if not pending.value.ok or registration.get("status") is not True:
        raise RuntimeError("イーウーの注文エクスポートを受理できませんでした")
    record_id = registration["data"]["record_id"]
    page.get_by_text(re.compile("エクスポートを受け付けました")).first.wait_for(timeout=15000)
    action = page.get_by_role("button", name="エクスポート履歴", exact=True).first
    deadline = monotonic() + 100
    while monotonic() < deadline:
        with page.expect_response(lambda response: _export_response(response, "GET"), timeout=12000) as pending:
            action.click()
        entries = pending.value.json().get("data", [])
        matches = [entry for entry in entries if entry.get("id") == record_id]
        if len(matches) == 1 and matches[0].get("download_url"):
            title = page.get_by_text(matches[0]["file_name"], exact=True)
            row = title.locator("xpath=ancestor::tr[1]")
            button = row.get_by_role("button", name="ダウンロード", exact=True)
            with page.expect_download(timeout=30000) as download:
                button.click()
            download.value.save_as(destination)
            destination.chmod(0o600)
            return
        if len(matches) == 1 and matches[0].get("error_message"):
            raise RuntimeError("イーウーで注文エクスポートに失敗しました")
        action = page.get_by_role("button", name="更新", exact=True)
        page.wait_for_timeout(2300)
    raise RuntimeError("今回の注文エクスポートがダウンロード可能になりませんでした")


def download_orders(destination: Path) -> None:
    if headless_only():
        with scheduled_page() as page:
            open_all_orders(page)
            _export_order_file(page, destination)
        return
    credentials = dotenv_values(PROJECT_DIR.parent / "automate-yiwu" / ".env")
    browser = SessionOrderAutomation(headless=True, email=credentials.get("BUYER_CENTRAL_EMAIL"),
                                     password=credentials.get("BUYER_CENTRAL_PASSWORD"))
    try:
        browser.start_browser()
        logged_in = browser.login()
    except Exception:
        logged_in = False
    if not logged_in:
        browser.close_browser()
    try:
        if not logged_in:
            with TemporaryDirectory(prefix="yp-audit-session-") as directory:
                state = Path(directory) / "state.json"
                state.touch(mode=0o600)
                export_yiwu_chrome_session(state)
                browser.start_session_browser(state)
        browser.page.set_default_timeout(12000)
        browser._snapshot_latest_order_number(browser.page)
        _export_order_file(browser.page, destination)
    finally:
        browser.close_browser()


def as_money(value: object) -> Decimal | None:
    try:
        result = Decimal(str(value).replace(",", "").strip())
    except InvalidOperation:
        return None
    return result if result.is_finite() else None


def _date(value: object) -> date | None:
    if isinstance(value, datetime):
        return value.date()
    if isinstance(value, date):
        return value
    return date.fromisoformat(str(value)[:10]) if value else None


def _spec(value: object) -> str:
    return re.sub(r"(^|;\s*)(?:内框尺寸|外框尺寸|产品规格|型号|颜色|尺码|尺寸)\s*[:：]\s*", r"\1", str(value or "")).replace(";", " ")


def read_export(path: Path, start: date, end: date) -> list[ExportLine]:
    book = load_workbook(path, read_only=True, data_only=True)
    try:
        rows = iter(book.active.values)
        headers = next(rows)
        columns = {key: headers.index(key) for key in EXPORT_FIELDS}
        include = False
        order = ""
        settled = False
        lines: list[ExportLine] = []
        for row in rows:
            values = {key: row[index] if index < len(row) else None for key, index in columns.items()}
            if values["代行注文番号"]:
                order = str(values["代行注文番号"])
                paid_on = _date(values["支払日時"])
                relevant_date = paid_on or _date(values["作成日時"])
                settled = paid_on is not None
                include = bool(relevant_date and start <= relevant_date <= end
                               and not re.search(r"キャンセル|取消|关闭", str(values["ステータス"] or "")))
            if include and values["数量(pcs)"] is not None:
                quantity = as_money(values["数量(pcs)"])
                if quantity is None or quantity <= 0 or quantity != int(quantity):
                    raise ValueError(f"数量の値が不正です: {order}")
                lines.append(ExportLine(
                    order, str(values["ASIN"] or "").strip(), str(values["商品リンク"] or ""),
                    _spec(values["規格"]), int(quantity), as_money(values["単価(元)"]),
                    as_money(values["決済運賃(元)"]) if settled else None,
                    as_money(values["決済商品代金(元)"]) if settled else None, settled,
                    as_money(values["提出運賃(元)"]),
                ))
        return lines
    finally:
        book.close()


def read_sales_costs(sheet: Worksheet) -> dict[str, SalesCost]:
    cost_headers_row = 3
    sheet_headers = sheet.row_values(HEADER_ROW)
    cost_headers = sheet.row_values(cost_headers_row)
    asin = find_column(sheet_headers, "ASIN")
    domestic = find_column(cost_headers, "国内送料")
    local = find_column(cost_headers, "現地価格")
    cost = max(index for index, header in enumerate(cost_headers[:local - 1], 1) if header == "購入価格")
    currency = cost + find_column(cost_headers[cost:local - 1], "通貨")
    columns = [asin, domestic, cost, local, currency]
    ranges = [
        f"{rowcol_to_a1(HEADER_ROW + 1, column)}:{rowcol_to_a1(sheet.row_count, column)}" for column in columns
    ]
    values = sheet.batch_get(ranges, value_render_option=ValueRenderOption.unformatted)
    result: dict[str, SalesCost] = {}
    for index, id_row in enumerate(values[0]):
        if not id_row or not re.fullmatch(r"[A-Z0-9]{10}", str(id_row[0])):
            continue
        key = str(id_row[0])
        cells = [col[index][0] if index < len(col) and col[index] else None for col in values[1:]]
        freight, yen, cny = map(as_money, cells[:3])
        rate = yen / cny if yen and yen > 0 and cny and cny > 0 and cells[3] == "CNY" else None
        if key in result:
            raise RuntimeError(f"売上/日に同じASINが複数あります: {key}")
        result[key] = SalesCost(freight, rate)
    return result
