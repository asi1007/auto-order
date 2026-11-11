import argparse
import json
import logging
import sys
from dataclasses import asdict

from check_balance import SAFETY_MARGIN_RATE
from domain.entities.order import Order
from infrastructure import (
    AppConfig,
    ChatworkClient,
    NoOrderDataException,
    OrderAutomation,
    get_order_data,
    group_orders_by_url,
    record_purchase_management,
)
from infrastructure.repositories import BaseSheetsRepository, SheetsSalesSheetRepository
from usecases import estimate_required_amount
from usecases.manual_order_plan import form_lines, completed_order_groups

# YP のログインに Cloudflare Turnstile が付き（2026-10-21）、order_items.py は入れなくなった。
# 画面の入力はログイン済みの Chrome で人の代わりに行い、前後のシート処理だけをこの CLI が担う。


def _load_groups(config: AppConfig) -> list[list[Order]]:
    order_list = get_order_data(config.credentials_file, config.sales_url, config.purchase_url)
    return group_orders_by_url(order_list, max_items_per_group=5)


def plan(config: AppConfig) -> int:
    try:
        groups = _load_groups(config)
    except NoOrderDataException:
        print(json.dumps({"groups": []}, ensure_ascii=False))
        return 0
    required = estimate_required_amount(groups)
    print(json.dumps(
        {
            "required_cny": round(required, 2),
            "recommended_balance_cny": round(required * SAFETY_MARGIN_RATE, 2),
            "groups": [
                {
                    "store_name": OrderAutomation._extract_store_name(group[0].purchase_url),
                    "lines": [asdict(line) for line in form_lines(group)],
                }
                for group in groups
            ],
        },
        ensure_ascii=False,
        indent=1,
    ))
    return 0


def record(config: AppConfig, asins: set[str], order_number: str) -> int:
    done = completed_order_groups(_load_groups(config), [(order_number, asins)])[0]
    group = done.order_group
    record_purchase_management(
        config.credentials_file,
        config.purchase_management_sheet_url,
        [done],
        config.purchase_management_sheet_name,
    )
    base = BaseSheetsRepository(config.credentials_file)
    SheetsSalesSheetRepository(config.credentials_file, client=base.client).clear_order_quantities(
        config.sales_url, sorted(asins)
    )
    ChatworkClient.from_env().send_notifications_for_order_groups([group])
    print(f"記録しました: {order_number} {sorted(asins)}")
    return 0



def record_batch(
    config: AppConfig, confirmations: list[tuple[str, set[str]]],
    purchase_urls_by_number: dict[str, str] | None = None,
) -> int:
    completed = completed_order_groups(
        _load_groups(config), confirmations, purchase_urls_by_number=purchase_urls_by_number,
    )
    record_purchase_management(
        config.credentials_file, config.purchase_management_sheet_url,
        completed, config.purchase_management_sheet_name,
    )
    asins = sorted({order.asin for result in completed for order in result.order_group})
    base = BaseSheetsRepository(config.credentials_file)
    SheetsSalesSheetRepository(config.credentials_file, client=base.client).clear_order_quantities(
        config.sales_url, asins
    )
    ChatworkClient.from_env().send_notifications_for_order_groups([r.order_group for r in completed])
    print(f"一括記録しました: {[r.order_number for r in completed]} {asins}")
    return 0


def main() -> int:
    parser = argparse.ArgumentParser(description="Chrome で手動注文するときの前後処理")
    sub = parser.add_subparsers(dest="command", required=True)
    sub.add_parser("plan", help="手動注文フォームに入れる内容をグループごとに出す")
    record_parser = sub.add_parser("record", help="成立した注文を仕入管理へ記録し、発注数を消して Chatwork へ通知する")
    record_parser.add_argument("order_number", help="例: Y0806-261021001")
    record_parser.add_argument("asins", nargs="+", help="その注文に入れた ASIN（グループの全件）")
    batch_parser = sub.add_parser("record-batch", help="同一ASINの全部材注文をまとめて記録する")
    batch_parser.add_argument("confirmations", nargs="+", help="注文番号:ASIN,ASIN の形式")
    batch_parser.add_argument("--purchase-url", action="append", default=[], help="注文番号:購入先URL（同一ASINの別部材を区別）")
    args = parser.parse_args()

    config = AppConfig.from_dotenv()
    assert config.validate(), "設定が不正です（.env/環境変数と認証情報ファイルを確認してください）"
    if args.command == "plan":
        return plan(config)
    if args.command == "record-batch":
        confirmations = [(number, set(asins.split(","))) for number, asins in (value.split(":", 1) for value in args.confirmations)]
        purchase_urls = dict(value.split(":", 1) for value in args.purchase_url)
        return record_batch(config, confirmations, purchase_urls_by_number=purchase_urls)
    return record(config, set(args.asins), args.order_number)


if __name__ == "__main__":
    logging.basicConfig(level=logging.WARNING, format="%(asctime)s - %(name)s - %(levelname)s - %(message)s")
    sys.exit(main())
