from __future__ import annotations

import json
from pathlib import Path
from typing import Any

_STATE_KEY = "processed_message_ids"
_REPLY_TARGETS_KEY = "material_request_ids"
MATERIAL_REQUEST_STATE_FILE = ".material_request_state.json"


class ProcessedMessageStore:
    def __init__(self, path: str | Path) -> None:
        self._path = Path(path)

    def is_processed(self, message_id: str) -> bool:
        return str(message_id) in self._load()

    def mark_processed(self, message_ids: list[str]) -> None:
        state = self._load_state()
        known = state.setdefault(_STATE_KEY, [])
        for message_id in message_ids:
            if str(message_id) not in known:
                known.append(str(message_id))
        self._save_state(state)

    def set_material_request_ids(self, request_ids: dict[str, str]) -> None:
        state = self._load_state()
        state.setdefault(_REPLY_TARGETS_KEY, {}).update(request_ids)
        self._save_state(state)

    def material_request_ids(self) -> dict[str, str]:
        return dict(self._load_state().get(_REPLY_TARGETS_KEY, {}))

    def clear_material_request_ids(self, material_names: list[str]) -> None:
        state = self._load_state()
        targets = state.get(_REPLY_TARGETS_KEY, {})
        for name in material_names:
            targets.pop(name, None)
        self._save_state(state)

    def _load_state(self) -> dict[str, Any]:
        if not self._path.exists():
            return {}
        return json.loads(self._path.read_text())

    def _save_state(self, state: dict[str, Any]) -> None:
        self._path.parent.mkdir(parents=True, exist_ok=True)
        self._path.write_text(json.dumps(state, ensure_ascii=False, indent=2))

    def _load(self) -> list[str]:
        return list(self._load_state().get(_STATE_KEY, []))
