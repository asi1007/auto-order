import asyncio
import json
import os
import signal
from pathlib import Path
import tomllib
from typing import Any

from infrastructure.order_automation import BASE_URL

_EXPORT_STATE = """
async (page) => {
  const tab = await page.context().newPage();
  try {
    await tab.goto(HOME_URL, {waitUntil: "domcontentloaded", timeout: 12000});
    await tab.getByText(/利用可能残高/).first().waitFor({timeout: 8000});
    const origin = new URL(HOME_URL).origin;
    const hostname = new URL(origin).hostname;
    const state = await tab.context().storageState();
    return {
      cookies: state.cookies.filter(({domain}) => {
        const suffix = domain.replace(/^\\./, "");
        return hostname === suffix || hostname.endsWith("." + suffix);
      }),
      origins: state.origins.filter(entry => entry.origin === origin),
    };
  } finally {
    await tab.close();
  }
}
""".replace("HOME_URL", json.dumps(f"{BASE_URL}/home"))


def export_yiwu_chrome_session(destination: Path) -> None:
    config_path = Path.home() / ".codex" / "config.toml"
    config = tomllib.loads(config_path.read_text())["mcp_servers"]["playwright"]
    if "--extension" not in config["args"]:
        raise RuntimeError("PlaywrightのChrome拡張接続が未設定です")
    state = asyncio.run(_read_state(config))
    destination.write_text(json.dumps(state))


async def _read_state(config: dict[str, Any]) -> dict[str, object]:
    path = os.pathsep.join(
        [str(Path.home() / ".local" / "bin"), "/opt/homebrew/bin", os.defpath, os.environ.get("PATH", "")]
    )
    process = await asyncio.create_subprocess_exec(
        config["command"], *config["args"],
        stdin=asyncio.subprocess.PIPE, stdout=asyncio.subprocess.PIPE,
        stderr=asyncio.subprocess.DEVNULL, start_new_session=True, limit=1024 * 1024,
        env={**os.environ, "PATH": path, **config.get("env", {})},
    )
    try:
        async with asyncio.timeout(35):
            await _request(process, "initialize", {
                "protocolVersion": "2024-11-05", "capabilities": {},
                "clientInfo": {"name": "reorder-candidates", "version": "1.0"},
            }, 1)
            await _request(process, "notifications/initialized", {}, None)
            result = await _request(process, "tools/call", {
                "name": "browser_run_code_unsafe", "arguments": {"code": _EXPORT_STATE},
            }, 2)
            if result.get("isError"):
                raise RuntimeError("Chromeからイーウーのセッションを取得できません")
            report = result["content"][0]["text"]
            body = report.split("### Result\n", 1)[1].split("\n###", 1)[0].strip()
            return json.loads(body)
    finally:
        try:
            os.killpg(process.pid, signal.SIGTERM)
        except ProcessLookupError:
            pass
        await process.wait()


async def _request(
    process: asyncio.subprocess.Process, method: str, params: dict[str, object], request_id: int | None,
) -> dict[str, object]:
    assert process.stdin is not None and process.stdout is not None
    message = {"jsonrpc": "2.0", "method": method, "params": params}
    if request_id is not None:
        message["id"] = request_id
    process.stdin.write(json.dumps(message).encode() + b"\n")
    await process.stdin.drain()
    if request_id is None:
        return {}
    while line := await process.stdout.readline():
        response = json.loads(line)
        if response.get("id") == request_id:
            if "error" in response:
                raise RuntimeError("PlaywrightのChrome拡張接続に失敗しました")
            return response["result"]
    raise RuntimeError("PlaywrightのChrome拡張接続が終了しました")
