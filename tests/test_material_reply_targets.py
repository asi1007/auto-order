from pathlib import Path
from unittest.mock import Mock, patch

from infrastructure.processed_message_store import ProcessedMessageStore
from order_packing_materials import build_material_order_report, notify_material_order_to_warehouse
from domain.entities.order import Order
from domain.entities.order_group import OrderGroup


def _group(name: str, number: str | None = "Y0806-261106002") -> OrderGroup:
    return OrderGroup(order_group=[Order(asin=name, material_name=name, product_name=name,
        purchase_url="星球彩印", order_quantity=3000, unit_price=1.3)], order_number=number)


def test_処理済みを更新しても返信先が残る(tmp_path: Path) -> None:
    store = ProcessedMessageStore(tmp_path / "state.json")
    store.mark_processed(["old"])
    store.set_material_request_ids({"2L特注ダンボール": "123", "A4特注ダンボール": "456"})
    store.mark_processed(["new"])
    store.clear_material_request_ids(["2L特注ダンボール"])

    restored = ProcessedMessageStore(tmp_path / "state.json")
    assert restored.is_processed("old") and restored.is_processed("new")
    assert restored.material_request_ids() == {"A4特注ダンボール": "456"}


def test_発注報告に元依頼への返信リンクを付ける() -> None:
    report = build_material_order_report([_group("2L特注ダンボール")], reply_message_id="123", room_id="99")
    assert report.startswith("[rp aid=986396 to=99-123]")
    assert "[To:" not in report
    assert "2L特注ダンボール（3,000個）Y0806-261106002" in report


def test_依頼ごとに返信し成功した資材の返信先だけ消す(tmp_path: Path) -> None:
    store = ProcessedMessageStore(tmp_path / "state.json")
    store.set_material_request_ids({"A3": "123", "A4": "456", "A5": "789"})
    client = Mock(default_room_id="99")
    client.get_message.return_value = {"body": "補充依頼", "account": {"account_id": 986396}, "send_time": 123}
    client.post_message.side_effect = [True, False]

    with patch("order_packing_materials.ChatworkClient.from_env", return_value=client):
        assert not notify_material_order_to_warehouse([_group("A3"), _group("A4"), _group("A5", None)], store=store)

    bodies = [call.args[1] for call in client.post_message.call_args_list]
    assert len(bodies) == 2
    assert bodies[0].startswith("[rp aid=986396 to=99-123]") and "・A4" not in bodies[0]
    assert bodies[1].startswith("[rp aid=986396 to=99-456]") and "・A3" not in bodies[1]
    assert store.material_request_ids() == {"A4": "456", "A5": "789"}


def test_同じ依頼の別注文を一通にまとめ依頼のない資材は独立通知する(tmp_path: Path) -> None:
    store = ProcessedMessageStore(tmp_path / "state.json")
    store.set_material_request_ids({"A3": "123", "A4": "123"})
    client = Mock(default_room_id="99")
    client.get_message.return_value = {"body": "補充依頼", "account": {"account_id": 986396}, "send_time": 123}
    client.post_message.return_value = True

    with patch("order_packing_materials.ChatworkClient.from_env", return_value=client):
        assert notify_material_order_to_warehouse([
            _group("A3"), _group("A4", "Y0806-261106003"), _group("手動資材"),
        ], store=store)

    bodies = [call.args[1] for call in client.post_message.call_args_list]
    assert len(bodies) == 2
    assert bodies[0].startswith("[rp aid=986396 to=99-123]")
    assert "・A3" in bodies[0] and "・A4" in bodies[0]
    assert "手動資材" not in bodies[0]
    assert bodies[1].startswith("[To:986396]") and "手動資材" in bodies[1]
    assert store.material_request_ids() == {}


def test_元依頼を引用して発注報告する(tmp_path: Path) -> None:
    store = ProcessedMessageStore(tmp_path / 'state.json')
    store.set_material_request_ids({'A3': '123'})
    client = Mock(default_room_id='99')
    client.get_message.return_value = {'body': 'プチプチ袋30*35が在庫なくて、再注文してお願いいたします。', 'account': {'account_id': 986396}, 'send_time': 1794452456}
    client.post_message.return_value = True
    with patch('order_packing_materials.ChatworkClient.from_env', return_value=client):
        assert notify_material_order_to_warehouse([_group('A3')], store=store)
    body = client.post_message.call_args.args[1]
    assert '[qt][qtmeta aid=986396 time=1794452456]プチプチ袋30*35が在庫なくて、再注文してお願いいたします。[/qt]' in body
    assert body.index('[/qt]') < body.index('下記の資材を発注しました。')


def test_元依頼を取得できなければ引用なしで送らず返信先を残す(tmp_path: Path) -> None:
    store = ProcessedMessageStore(tmp_path / 'state.json')
    store.set_material_request_ids({'A3': '123'})
    client = Mock(default_room_id='99')
    client.get_message.return_value = None
    with patch('order_packing_materials.ChatworkClient.from_env', return_value=client):
        assert not notify_material_order_to_warehouse([_group('A3')], store=store)
    client.post_message.assert_not_called()
    assert store.material_request_ids() == {'A3': '123'}
