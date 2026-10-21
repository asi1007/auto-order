import argparse
import json
import logging
import sys
from dataclasses import asdict

from check_balance import SAFETY_MARGIN_RATE
from domain.entities.order import Order
from domain.entities.order_group import OrderGroup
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
from usecases.manual_order_plan import find_group_by_asins, form_lines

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
    group = find_group_by_asins(_load_groups(config), asins)
    done = OrderGroup(order_group=group, order_number=order_number)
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


def main() -> int:
    parser = argparse.ArgumentParser(description="Chrome で手動注文するときの前後処理")
    sub = parser.add_subparsers(dest="command", required=True)
    sub.add_parser("plan", help="手動注文フォームに入れる内容をグループごとに出す")
    record_parser = sub.add_parser("record", help="成立した注文を仕入管理へ記録し、発注数を消して Chatwork へ通知する")
    record_parser.add_argument("order_number", help="例: Y0806-261021001")
    record_parser.add_argument("asins", nargs="+", help="その注文に入れた ASIN（グループの全件）")
    args = parser.parse_args()

    config = AppConfig.from_dotenv()
    assert config.validate(), "設定が不正です（.env/環境変数と認証情報ファイルを確認してください）"
    if args.command == "plan":
        return plan(config)
    return record(config, set(args.asins), args.order_number)


if __name__ == "__main__":
    logging.basicConfig(level=logging.WARNING, format="%(asctime)s - %(name)s - %(levelname)s - %(message)s")
    sys.exit(main())
