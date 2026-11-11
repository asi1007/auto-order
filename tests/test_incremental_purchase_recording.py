from __future__ import annotations

from dataclasses import replace
from types import SimpleNamespace
from unittest.mock import Mock

import pytest

from domain.entities.order import Order
from domain.entities.order_group import OrderGroup
from domain.value_objects.purchase_management import PurchaseManagementItem
from infrastructure.repositories.purchase_management_sheet_repository import SheetsPurchaseManagementRepository


def _item(numbers: str = 'MAIN\nCORD') -> PurchaseManagementItem:
    return PurchaseManagementItem(purchase_date='2026-11-06', order_number=numbers, asin='PRODUCT', product_name='A4本体', url='main\ncord', detail='', quantity=400, unit_price=11.58)


def _repository(records: list[list[str]]) -> tuple[SheetsPurchaseManagementRepository, Mock]:
    repository = object.__new__(SheetsPurchaseManagementRepository)
    repository._header_cells = ['注文番号', '状態', 'ASIN', '到着日', '購入数', '現地価格', '仕入回数']
    worksheet = Mock()
    worksheet.get_all_values.return_value = [[], [], [], repository._header_cells, *records]
    repository._worksheet = worksheet
    repository.append = Mock()
    return repository, worksheet


def test_upsert_updates_matching_order_preserving_operational_columns() -> None:
    repository, worksheet = _repository([['MAIN', '梱包依頼必要', 'PRODUCT', '11/06', '400', '10.6', '3']])
    repository.upsert(_item())
    repository.append.assert_not_called()
    writes = {entry['range']: entry['values'][0][0] for entry in worksheet.batch_update.call_args.args[0]}
    assert writes['A5'] == 'MAIN\nCORD'
    assert writes['E5'] == 400
    assert writes['F5'] == 11.58
    assert 'B5' not in writes and 'D5' not in writes


def test_upsert_does_not_merge_a_different_purchase_of_the_same_asin() -> None:
    repository, worksheet = _repository([['OLD', '', 'PRODUCT', '', '400', '10', '2']])
    repository.upsert(_item())
    repository.append.assert_called_once_with(_item())
    worksheet.batch_update.assert_not_called()


def test_upsert_rejects_multiple_matching_rows_instead_of_arbitrarily_selecting() -> None:
    repository, worksheet = _repository([['MAIN', '', 'PRODUCT'], ['CORD', '', 'PRODUCT']])
    with pytest.raises(ValueError):
        repository.upsert(_item())
    repository.append.assert_not_called()
    worksheet.batch_update.assert_not_called()


@pytest.mark.parametrize('fail_after_first', [False, True])
def test_actual_order_callback_preserves_incremental_records_and_merges_components(monkeypatch: pytest.MonkeyPatch, fail_after_first: bool) -> None:
    import order_items as entry
    import infrastructure.purchase_management_recorder as recorder

    main = Order(asin='PRODUCT', product_name='本体', sales_product_name='A4本体', purchase_url='main', order_quantity=400, sales_order_quantity=400, unit_price=10.6)
    cord = replace(main, product_name='紐', purchase_url='cord', unit_price=0.98)
    completed = [OrderGroup([main], 'MAIN'), OrderGroup([cord], 'CORD')]
    saved: dict[str, PurchaseManagementItem] = {}
    repository = Mock()
    repository.upsert.side_effect = lambda item: saved.update({item.asin: item})
    repository.append.side_effect = lambda item: saved.update({str(len(saved)): item})
    monkeypatch.setattr(recorder, 'BaseSheetsRepository', Mock())
    monkeypatch.setattr(recorder, 'SheetsPurchaseManagementRepository', Mock(return_value=repository))
    monkeypatch.setattr(recorder, '_load_purchase_history', lambda *args, **kwargs: [])
    monkeypatch.setattr(recorder, 'convert_cny_to_jpy', lambda value: value * 20)
    config = SimpleNamespace(credentials_file='creds', sales_url='sales', purchase_url='purchases', purchase_management_sheet_url='management', purchase_management_sheet_name='仕入管理', headless=True, validate=lambda: True)
    monkeypatch.setattr(entry.AppConfig, 'from_dotenv', lambda: config)
    monkeypatch.setattr(entry, 'get_order_data', lambda *args: [main, cord])
    monkeypatch.setattr(entry, 'group_orders_by_url', lambda *args, **kwargs: [[main], [cord]])
    monkeypatch.setattr(entry, 'BaseSheetsRepository', Mock())
    monkeypatch.setattr(entry, 'SheetsSalesSheetRepository', Mock())
    monkeypatch.setattr(entry.ChatworkClient, 'from_env', Mock())

    def process(groups: list[list[Order]], on_group_done: object) -> list[OrderGroup]:
        on_group_done(completed[0])
        assert len(saved) == 1
        assert next(iter(saved.values())).quantity == 400
        if fail_after_first:
            raise RuntimeError('二つ目の発注前に停止')
        on_group_done(completed[1])
        return completed

    automation = Mock(pending_spec_questions=[])
    automation.process_orders.side_effect = process
    monkeypatch.setattr(entry.OrderAutomation, 'from_env', Mock(return_value=automation))
    entry.order_items()
    assert len(saved) == 1
    item = next(iter(saved.values()))
    assert item.quantity == 400
    if not fail_after_first:
        assert item.order_number == 'MAIN\nCORD'
        assert item.unit_price == pytest.approx(11.58)
        assert item.url == 'main\ncord'


def test_upsert_replay_keeps_newline_orders_without_appending() -> None:
    repository, worksheet = _repository([['MAIN\nCORD', '', 'PRODUCT', '', '400', '11.58', '3']])
    repository.upsert(_item())
    repository.append.assert_not_called()
    assert next(value for value in worksheet.batch_update.call_args.args[0] if value['range'] == 'A5')['values'] == [['MAIN\nCORD']]


def test_upsert_refuses_to_drop_an_existing_component_order() -> None:
    repository, worksheet = _repository([['MAIN\nCORD', '', 'PRODUCT', '', '400', '11.58', '3']])
    with pytest.raises(ValueError):
        repository.upsert(_item('MAIN'))
    worksheet.batch_update.assert_not_called()
