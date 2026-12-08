import logging
import os
from dotenv import load_dotenv
from infrastructure.repositories.packing_materials_sheet_repository import SheetsPackingMaterialsSheetRepository
from infrastructure import group_orders_by_url, OrderAutomation, NoOrderDataException, validate_config, record_purchase_history
from domain.entities.order import Order
from infrastructure.chatwork_client import ChatworkClient
from infrastructure.repositories.purchase_history_sheet_repository import SheetsPurchaseHistoryRepository
from usecases.last_orders import format_last_orders
from domain.entities.order_group import OrderGroup
from infrastructure.processed_message_store import MATERIAL_REQUEST_STATE_FILE, ProcessedMessageStore


logger = logging.getLogger(__name__)

UNIT_PRICE_DECIMALS = 4
WAREHOUSE_ACCOUNT_ID = "986396"
WAREHOUSE_ACCOUNT_NAME = "徐雪蘭"


def build_material_order_report(
    order_groups: list[OrderGroup], *, reply_message_id: str | None = None,
    room_id: str = "397092794",
    reply_message: dict | None = None,
) -> str | None:
    lines = [
        f"・{order.material_name or order.asin}（{_report_quantity(order)}）{group.order_number}"
        for group in order_groups
        if group.order_number
        for order in group.order_group
    ]
    if not lines:
        return None

    return "\n".join(
        [
            (f"[rp aid={WAREHOUSE_ACCOUNT_ID} to={room_id}-{reply_message_id}]"
             if reply_message_id else f"[To:{WAREHOUSE_ACCOUNT_ID}]{WAREHOUSE_ACCOUNT_NAME}さん"),
            *([f"[qt][qtmeta aid={reply_message['account']['account_id']} "
               f"time={reply_message['send_time']}]{reply_message['body']}[/qt]"]
              if reply_message is not None else []),
            "お世話になっております。",
            "下記の資材を発注しました。",
            "",
            *lines,
            "",
            "ご確認のほどよろしくお願いいたします。",
        ]
    )


def _report_quantity(order: Order) -> str:
    # 倉庫は「個」を1688の販売単位（袋・ロット）として読む。ロット資材は枚数だけだと桁が違って見える
    if not order.is_lot_priced:
        return f"{order.order_quantity:,}個"
    return f"{order.order_quantity:,}枚 = {order.form_quantity:,}個"


def send_material_attachments(results, chatwork_client) -> None:
    # 説明書などの入稿データを倉庫へ渡す。発注が成立したものだけ送る。
    groups = [result.order_group for result in results if result.order_number]
    if not groups:
        return
    chatwork_client.send_notifications_for_order_groups(groups)


def to_unit_price_per_piece(price: float | None, lot_size: int | None) -> float | None:
    # 使用資材シートの価格は「ロットサイズあたり」で入っている（ロット1なら1個あたり）
    if not price or price <= 0:
        return None
    if not lot_size or lot_size <= 1:
        return float(price)
    return round(float(price) / int(lot_size), UNIT_PRICE_DECIMALS)


def convert_packing_materials_to_order_format(packing_materials_item) -> Order:
    assert packing_materials_item is not None, "packing_materials_itemはNoneであってはなりません"
    assert packing_materials_item.material_name, "資材名称は必須です"
    assert packing_materials_item.product_name, "商品名は必須です"
    assert packing_materials_item.url, "URLは必須です"
    assert packing_materials_item.order_quantity > 0, "発注数は0より大きい必要があります"


    order = Order(
        asin=str(packing_materials_item.material_name),
        material_name=str(packing_materials_item.material_name),
        product_name=str(packing_materials_item.product_name),
        purchase_url=str(packing_materials_item.url),
        color_size_spec=str(packing_materials_item.detail),
        order_quantity=int(packing_materials_item.order_quantity),
        lot_size=int(packing_materials_item.lot_size),
        unit_price=to_unit_price_per_piece(packing_materials_item.price, packing_materials_item.lot_size),
        chatwork_message=str(getattr(packing_materials_item, "chatwork_message", "") or ""),
        chatwork_attachment=str(getattr(packing_materials_item, "chatwork_attachment", "") or ""),
    )
    if order.is_lot_priced and order.order_quantity % order.effective_lot_size:
        # 半端なロットは仕入先から買えない。フォームの数量が小数になる前に止める
        raise ValueError(
            f"発注数がロットサイズの倍数ではありません（{order.material_name}: "
            f"発注数 {order.order_quantity} / ロットサイズ {order.effective_lot_size}）"
        )
    return order


def notify_material_order_to_warehouse(
    order_groups: list[OrderGroup], *, store: ProcessedMessageStore | None = None,
) -> bool:
    store = store if store is not None else ProcessedMessageStore(MATERIAL_REQUEST_STATE_FILE)
    targets = store.material_request_ids()
    replies: dict[str | None, list[OrderGroup]] = {}
    for result in order_groups:
        if not result.order_number:
            continue
        for order in result.order_group:
            target = targets.get(order.material_name or order.asin)
            replies.setdefault(target, []).append(OrderGroup(
                order_group=[order], order_number=result.order_number,
            ))
    client = ChatworkClient.from_env()
    all_sent = bool(replies)
    for target, groups in replies.items():
        original = client.get_message(client.default_room_id, target) if target else None
        if target and original is None:
            all_sent = False
            logger.warning("引用元を取得できないため資材発注報告を保留しました")
            continue
        report = build_material_order_report(
            groups, reply_message_id=target, room_id=client.default_room_id,
            reply_message=original,
        )
        if report and client.post_message(client.default_room_id, report):
            store.clear_material_request_ids([
                order.material_name or order.asin for group in groups for order in group.order_group
            ])
            logger.info("✓ Chatworkへ資材発注を報告しました")
        else:
            all_sent = False
            logger.warning("Chatworkへの資材発注報告に失敗しました")
    return all_sent


def get_packing_materials_order_data(credentials_file: str, packing_materials_url: str, sheet_name: str = None) -> list[Order]:
    assert credentials_file, "credentials_fileは必須です"
    assert packing_materials_url, "packing_materials_urlは必須です"

    logger.info("[ステップ1] Googleシートから梱包材発注データを読み込んでいます...")
    repository = SheetsPackingMaterialsSheetRepository(credentials_file)
    packing_materials_sheet = repository.read(packing_materials_url, sheet_name or "使用資材")
    assert packing_materials_sheet is not None, "packing_materials_sheetはNoneであってはなりません"

    order_list: list[Order] = []
    for item in packing_materials_sheet.items:
        assert item.order_quantity >= 0, f"発注数は0以上である必要があります（商品: {item.product_name}）"
        if item.order_quantity > 0:
            order_info = convert_packing_materials_to_order_format(item)
            order_list.append(order_info)

    if not order_list:
        logger.info("処理する発注データがありません（発注数が0より大きい行がありません）")
        raise NoOrderDataException("処理する発注データがありません")

    logger.info(f"✓ {len(order_list)}件の梱包材発注データを読み込みました")
    assert len(order_list) > 0, "order_listは空であってはなりません"

    logger.info("[発注データ一覧]")
    logger.info("-" * 60)
    for i, order in enumerate(order_list, 1):
        assert order.product_name, f"order[{i}]に商品名がありません"
        assert order.purchase_url, f"order[{i}]に購入先URLがありません"
        assert order.order_quantity > 0, f"order[{i}]の発注数は0より大きい必要があります"

        logger.info("  商品%s: %s", i, order.product_name)
        logger.info("         URL: %s", order.purchase_url)
        logger.info("         発注数: %s, 単価: %s", order.order_quantity, order.unit_price_for_form)
        if order.color_size_spec:
            logger.info("         詳細: %s", order.color_size_spec)

    return order_list


def log_last_orders(credentials_file: str, history_sheet_url: str, history_sheet_name: str, order_list: list[Order]) -> None:
    # 発注量が妥当かは前回いくつ・いつ買ったかを見ないと判断できない
    repository = SheetsPurchaseHistoryRepository(credentials_file, history_sheet_url, history_sheet_name)
    material_names = [order.material_name or order.asin for order in order_list]
    logger.info("[前回の発注]")
    logger.info("-" * 60)
    for line in format_last_orders(repository.last_orders(), material_names).splitlines():
        logger.info("  %s", line)


def order_packing_materials():
    load_dotenv()

    credentials_file = os.getenv("GOOGLE_CREDENTIALS_FILE", "credentials.json")
    packing_materials_url = os.getenv("PACKING_MATERIALS_SHEET_URL")
    purchase_history_url = os.getenv("PURCHASE_HISTORY_SHEET_URL")
    purchase_history_sheet_name = os.getenv("PURCHASE_HISTORY_SHEET_NAME")
    headless = os.getenv("HEADLESS", "False").lower() == "true"
    packing_materials_sheet_name = os.getenv("PACKING_MATERIALS_SHEET_NAME")
    automation = OrderAutomation.from_env(headless=headless)

    if not validate_config(
        credentials_file,
        sheet_urls=[packing_materials_url],
        sheet_url_names=["PACKING_MATERIALS_SHEET_URL"],
    ):
        return

    try:
        order_list = get_packing_materials_order_data(credentials_file, packing_materials_url, packing_materials_sheet_name)
        assert order_list, "order_listは空であってはなりません"

        log_last_orders(credentials_file, purchase_history_url, purchase_history_sheet_name, order_list)

        order_groups = group_orders_by_url(order_list, max_items_per_group=5)
        assert order_groups, "order_groupsは空であってはなりません"

        # グループが成立するたびに記録する。まとめて行うと途中で落ちたときに
        # 成立済みの注文が購入履歴に残らない（2026-09-16 に商品発注側で発生）
        def _record_one(result) -> None:
            if not result.order_number:
                return
            record_purchase_history(
                credentials_file,
                purchase_history_url,
                [result],
                purchase_history_sheet_name,
            )
            names = sorted({
                str(getattr(order, "material_name", "") or getattr(order, "asin", "")).strip()
                for order in result.order_group
                if getattr(order, "material_name", "") or getattr(order, "asin", "")
            })
            if names:
                repo = SheetsPackingMaterialsSheetRepository(credentials_file)
                repo.clear_order_quantities(
                    packing_materials_url,
                    names,
                    sheet_name=packing_materials_sheet_name or "使用資材",
                )

        results = automation.process_orders(order_groups, on_group_done=_record_one)

        notify_material_order_to_warehouse(results)
        send_material_attachments(results, ChatworkClient.from_env())

    except NoOrderDataException:
        return
    except Exception as e:
        logger.exception("エラーが発生しました: %s", e)


if __name__ == "__main__":
    logging.basicConfig(
        level=logging.INFO,
        format="%(asctime)s - %(name)s - %(levelname)s - %(message)s",
    )
    order_packing_materials()
