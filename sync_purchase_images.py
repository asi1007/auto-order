import argparse
import logging
from datetime import date, datetime

import gspread
from gspread.utils import rowcol_to_a1
from oauth2client.service_account import ServiceAccountCredentials

from domain.services.purchase_image_sync import (
    ImageUpdate,
    build_image_updates,
    find_header_row,
    parse_image_map,
    parse_purchase_rows,
)
from infrastructure import AppConfig


logger = logging.getLogger(__name__)

SALES_SHEET_NAME = "売上/日"
SCOPE = ["https://spreadsheets.google.com/feeds", "https://www.googleapis.com/auth/drive"]


def _open_client(credentials_file: str) -> gspread.Client:
    credentials = ServiceAccountCredentials.from_json_keyfile_name(credentials_file, SCOPE)
    return gspread.authorize(credentials)


def _read_formulas(client: gspread.Client, sheet_url: str, sheet_name: str) -> list[list[str]]:
    worksheet = client.open_by_url(sheet_url).worksheet(sheet_name)
    return worksheet.get_all_values(value_render_option="FORMULA")


def _image_column_index(values: list[list[str]], header_row_index: int) -> int:
    header = values[header_row_index]
    for index, cell in enumerate(header):
        if "画像" in str(cell).strip():
            return index
    raise ValueError("仕入管理シートに画像列がありません")


def _apply(worksheet, updates: list[ImageUpdate], image_column_index: int) -> None:
    payload = [
        {
            "range": rowcol_to_a1(update.row_number, image_column_index + 1),
            "values": [[update.image_formula]],
        }
        for update in updates
    ]
    worksheet.batch_update(payload, value_input_option="USER_ENTERED")


def sync_purchase_images(since: date | None, asins: set[str] | None, dry_run: bool) -> int:
    config = AppConfig.from_dotenv()
    client = _open_client(config.credentials_file)

    sales_values = _read_formulas(client, config.sales_url, SALES_SHEET_NAME)
    images_by_asin = parse_image_map(sales_values, find_header_row(sales_values))

    management_values = _read_formulas(
        client, config.purchase_management_sheet_url, config.purchase_management_sheet_name
    )
    management_header_row = find_header_row(management_values)
    rows = parse_purchase_rows(management_values, management_header_row)
    if asins:
        rows = [row for row in rows if row.asin in asins]

    updates = build_image_updates(rows, images_by_asin, since=since)
    image_column_index = _image_column_index(management_values, management_header_row)

    for update in updates:
        row = next(r for r in rows if r.row_number == update.row_number)
        logger.info(
            "行%d %s: %s → %s",
            update.row_number,
            row.asin,
            row.image_formula[:60] or "(空)",
            update.image_formula[:60] or "(空)",
        )

    if not updates:
        logger.info("ずれている画像はありません")
        return 0

    if dry_run:
        logger.info("dry-run のため書き込みません（%d行）", len(updates))
        return len(updates)

    worksheet = client.open_by_url(config.purchase_management_sheet_url).worksheet(
        config.purchase_management_sheet_name
    )
    _apply(worksheet, updates, image_column_index)
    logger.info("画像を %d行 入れ直しました", len(updates))
    return len(updates)


def main() -> None:
    parser = argparse.ArgumentParser(
        description="仕入管理シートの画像を売上/日シートの画像で入れ直す"
    )
    parser.add_argument("--since", help="この購入日以降の行だけを対象にする (YYYY-MM-DD)")
    parser.add_argument("--asin", nargs="*", help="対象ASINを絞る")
    parser.add_argument("--dry-run", action="store_true", help="書き込まずに差分だけ出す")
    args = parser.parse_args()

    logging.basicConfig(level=logging.INFO, format="%(message)s")

    since = datetime.strptime(args.since, "%Y-%m-%d").date() if args.since else None
    sync_purchase_images(since=since, asins=set(args.asin) if args.asin else None, dry_run=args.dry_run)


if __name__ == "__main__":
    main()
