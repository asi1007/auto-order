import argparse
import json
import logging
import sys
from dataclasses import asdict
from decimal import Decimal, InvalidOperation

from sales_data.infrastructure.sheets.layout import SALES_SHEET_NAME
from domain.value_objects.negotiated_cost import NegotiatedCost
from infrastructure.repositories.negotiated_cost import SheetsCostRepository
from usecases.negotiated_cost import sync_cost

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


def sync_discount(config: AppConfig, deal: NegotiatedCost, *, apply: bool) -> int:
    base = BaseSheetsRepository(config.credentials_file)
    repo = SheetsCostRepository(
        base.open_worksheet(config.purchase_management_sheet_url, config.purchase_management_sheet_name),
        base.open_worksheet(config.sales_url, SALES_SHEET_NAME),
    )
    changes = sync_cost(deal, repo, apply=apply)
    print(json.dumps({"order": deal.order_number, "product": "https://www.amazon.co.jp/dp/" + deal.asin,
                      "apply": apply, **asdict(changes)}, ensure_ascii=False))
    return 0


def record(config: AppConfig, asins: set[str], order_number: str, *,
           discount: NegotiatedCost | None = None) -> int:
    done = completed_order_groups(_load_groups(config), [(order_number, asins)])[0]
    group = done.order_group
    record_purchase_management(
        config.credentials_file,
        config.purchase_management_sheet_url,
        [done],
        config.purchase_management_sheet_name,
        discount=discount,
    )
    base = BaseSheetsRepository(config.credentials_file)
    SheetsSalesSheetRepository(config.credentials_file, client=base.client).clear_order_quantities(
        config.sales_url, sorted(asins)
    )
    ChatworkClient.from_env().send_notifications_for_order_groups([group])
    if discount is not None:
        try:
            sync_discount(config, discount, apply=True)
        except Exception as exc:
            raise RuntimeError(
                f"{order_number} は仕入管理に記録済みです。発注・recordを繰り返さず、"
                "sync-discount で売上/日と仕入管理の差分を確認してください"
            ) from exc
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
    sync_parser = sub.add_parser("sync-discount", help="記録済みの仕入と売上/日に交渉単価を反映（既定は差分確認）")
    sync_parser.add_argument("order_number")
    sync_parser.add_argument("--apply", action="store_true")
    for cmd in (record_parser, sync_parser):
        cmd.add_argument("--discount", nargs=4, action="append", required=cmd is sync_parser,
                         metavar=("ASIN", "販売単位の購入数", "割引後単価元", "送料別商品代元"))
    batch_parser = sub.add_parser("record-batch", help="同一ASINの全部材注文をまとめて記録する")
    batch_parser.add_argument("confirmations", nargs="+", help="注文番号:ASIN,ASIN の形式")
    batch_parser.add_argument("--purchase-url", action="append", default=[], help="注文番号:購入先URL（同一ASINの別部材を区別）")
    args = parser.parse_args()
    if len(getattr(args, "discount", None) or []) > 1:
        parser.error("--discount は1回に1明細です。残りの明細は記録後に sync-discount で照合してください")

    config = AppConfig.from_dotenv()
    assert config.validate(), "設定が不正です（.env/環境変数と認証情報ファイルを確認してください）"
    if args.command == "plan":
        return plan(config)
    if args.command == "record-batch":
        confirmations = [(number, set(asins.split(","))) for number, asins in (value.split(":", 1) for value in args.confirmations)]
        purchase_urls = dict(value.split(":", 1) for value in args.purchase_url)
        return record_batch(config, confirmations, purchase_urls_by_number=purchase_urls)
    discount = None
    if args.discount:
        asin, quantity, unit, goods = args.discount[0]
        try:
            discount = NegotiatedCost(args.order_number, asin, int(quantity), Decimal(unit), Decimal(goods))
        except (ValueError, InvalidOperation) as error:
            parser.error(f"割引条件を確認してください: {error}")
        if args.command == "sync-discount":
            return sync_discount(config, discount, apply=args.apply)
    return record(config, set(args.asins), args.order_number, discount=discount)


if __name__ == "__main__":
    logging.basicConfig(level=logging.WARNING, format="%(asctime)s - %(name)s - %(levelname)s - %(message)s")
    sys.exit(main())
