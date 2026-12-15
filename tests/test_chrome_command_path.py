import asyncio
import os
from unittest.mock import AsyncMock, patch

import pytest

from infrastructure.yiwu_chrome_session import _read_state


def test_chrome_process_uses_callers_search_path(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("PATH", "/test/実行 PC/bin")
    start = AsyncMock(side_effect=FileNotFoundError("dummy"))
    with patch.object(asyncio, "create_subprocess_exec", start), pytest.raises(FileNotFoundError):
        asyncio.run(_read_state({"command": "dummy", "args": []}))
    assert start.call_args.kwargs["env"]["PATH"].split(os.pathsep)[0] == "/test/実行 PC/bin"
