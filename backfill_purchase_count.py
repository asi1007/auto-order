import argparse
import logging
import sys

from infrastructure import AppConfig
from infrastructure.repositories import (
    BaseSheetsRepository,
    SheetsPurchaseCountHistoryRepository,
    SheetsPurchaseManagementRepository,
)
from usecases.backfill_purchase_count import ManagementRow, build_purchase_count_updates


logger = logging.getLogger(__name__)


def _parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description="仕入管理シートの既存行に仕入回数（同一ASINを何度目に仕入れたか）を書き戻す"
    )
    parser.add_argument("--dry-run", action="store_true", help="書き込まずに結果だけ表示する")
    return parser.parse_args()


def backfill_purchase_count(*, dry_run: bool) -> int:
    config = AppConfig.from_dotenv()
    base = BaseSheetsRepository(config.credentials_file)

    history = SheetsPurchaseCountHistoryRepository(
        credentials_file=config.credentials_file,
        sheet_url=config.purchase_management_sheet_url,
        management_sheet_name=config.purchase_management_sheet_name,
        client=base.client,
    )
    archived = history.load_archived()
    management_rows = [
        ManagementRow(row_number=row_number, asin=record.asin, purchase_date=record.purchase_date)
        for row_number, record in history.load_management_rows()
    ]

    updates = build_purchase_count_updates(archived, management_rows)
    logger.info(
        "過去仕入れログ %d行 / 仕入管理 %d行 から仕入回数を算出しました（更新対象 %d行）",
        len(archived), len(management_rows), len(updates),
    )

    counts_by_row = dict(updates)
    for row in management_rows[:10]:
        logger.info("行%d %s → %s回目", row.row_number, row.asin, counts_by_row.get(row.row_number, "-"))

    if dry_run:
        logger.info("--dry-run のため書き込みは行いませんでした")
        return 0

    repository = SheetsPurchaseManagementRepository(
        credentials_file=config.credentials_file,
        sheet_url=config.purchase_management_sheet_url,
        sheet_name=config.purchase_management_sheet_name,
        client=base.client,
    )
    repository.update_purchase_counts(updates)
    logger.info("✓ %d行に仕入回数を書き込みました", len(updates))
    return 0


def main() -> int:
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")
    args = _parse_args()
    return backfill_purchase_count(dry_run=args.dry_run)


if __name__ == "__main__":
    sys.exit(main())
