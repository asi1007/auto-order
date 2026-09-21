import argparse
import os

from dotenv import load_dotenv

from infrastructure.repositories.purchase_history_sheet_repository import (
    SheetsPurchaseHistoryRepository,
)
from usecases.last_orders import format_last_orders


def build_repository() -> SheetsPurchaseHistoryRepository:
    load_dotenv()
    credentials_file = os.getenv("GOOGLE_CREDENTIALS_FILE", "service_account.json")
    packing_sheet_url = os.getenv("PACKING_MATERIALS_SHEET_URL", "")
    packing_sheet_name = os.getenv("PACKING_MATERIALS_SHEET_NAME") or "使用資材"
    return SheetsPurchaseHistoryRepository(
        credentials_file,
        os.getenv("PURCHASE_HISTORY_SHEET_URL", packing_sheet_url),
        os.getenv("PURCHASE_HISTORY_SHEET_NAME") or packing_sheet_name,
    )


def main() -> None:
    parser = argparse.ArgumentParser(description="資材ごとの前回発注日・前回発注量を表示する")
    parser.add_argument("material_names", nargs="*", metavar="資材名称", help="省略すると発注実績のある全件")
    args = parser.parse_args()

    text = format_last_orders(build_repository().last_orders(), args.material_names)
    print(text or "発注実績がありません")


if __name__ == "__main__":
    main()
