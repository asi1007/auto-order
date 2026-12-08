from unittest.mock import Mock, patch
import requests
from infrastructure.chatwork_client import ChatworkClient


def test_引用元をメッセージID指定で取得する() -> None:
    message = {'body': '補充依頼', 'account': {'account_id': 986396}, 'send_time': 123}
    response = Mock()
    response.json.return_value = message
    with patch('infrastructure.chatwork_client.requests.get', return_value=response) as get:
        assert ChatworkClient('token').get_message('99', '123') == message
    assert get.call_args.args[0] == 'https://api.chatwork.com/v2/rooms/99/messages/123'


def test_取得失敗は引用元なしとして返す() -> None:
    with patch('infrastructure.chatwork_client.requests.get', side_effect=requests.RequestException('failure')):
        assert ChatworkClient('token').get_message('99', '123') is None
