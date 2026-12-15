import argparse
from collections import Counter
from datetime import date, datetime, timedelta, timezone
import json
from pathlib import Path
from tempfile import TemporaryDirectory
import tomllib
from zoneinfo import ZoneInfo

import gspread

from infrastructure.app_config import AppConfig
from infrastructure.repositories.base_sheets_repository import BaseSheetsRepository
from infrastructure.repositories.purchase_info_sheet_repository import SheetsPurchaseInfoSheetRepository
from infrastructure.yp_weekly_export import download_orders, read_export, read_sales_costs
from reorder_candidates import PROJECT_DIR
from usecases.yp_weekly_audit import Comparison, audit


LOCAL_EXPORTS = Path.home() / "Library/Application Support/automation/yp-weekly-audit"
REPORTS = PROJECT_DIR.parent.parent / "obsidian/main/イーウー週次照合"


def write_report(path: Path, source: Path, start: date, end: date, records: list[Comparison]) -> None:
    counts = Counter(record.status for record in records)
    lines = [
        f"# イーウー週次照合 {start}〜{end}",
        "",
        f"取得ファイル `{source}`",
        "",
        "支払日時が対象期間内の注文と、作成日時が対象期間内の未決済注文を確認。"
        "仕入情報の単価は元/仕入単位。売上/日の国内送料は円/販売単位として、"
        "同シートの購入価格と現地価格から求めた換算レートを使用。",
        "",
        "、".join(f"{label} {count}件" for label, count in sorted(counts.items())) or "対象注文なし",
        "",
        "| 項目 | 注文番号 | 商品 | 判定 | YP | シート | 詳細 |",
        "|---|---|---|---|---:|---:|---|",
    ]
    for row in sorted(records, key=lambda item: (item.status == "一致", item.kind, item.order)):
        asin = f"[{row.asin}](https://www.amazon.co.jp/dp/{row.asin})" if row.asin else "—"
        actual = f"{row.actual:.4f}" if row.actual is not None else "—"
        expected = f"{row.expected:.4f}" if row.expected is not None else "—"
        detail = row.detail.replace("|", "｜").replace("\n", " ")
        lines.append(f"| {row.kind} | {row.order} | {asin} | {row.status} | {actual} | {expected} | {detail} |")
    path.parent.mkdir(parents=True, exist_ok=True)
    with TemporaryDirectory(dir=path.parent) as directory:
        draft = Path(directory) / path.name
        draft.write_text("\n".join(lines) + "\n")
        draft.replace(path)


def main() -> int:
    parser = argparse.ArgumentParser(description="イーウーの決済単価と国内送料を仕入情報・売上/日と照合")
    parser.add_argument("--through", type=date.fromisoformat, help="集計の最終日（含む。省略時は直近の完了週の日曜日）")
    parser.add_argument("--export", type=Path, help="既に取得したイーウー注文エクスポートで再照合")
    args = parser.parse_args()
    today = datetime.now(ZoneInfo("Asia/Tokyo")).date()
    end = args.through or today - timedelta(days=today.weekday() + 1)
    start = end - timedelta(days=6)
    source = args.export
    if source is None:
        LOCAL_EXPORTS.mkdir(mode=0o700, parents=True, exist_ok=True)
        with TemporaryDirectory(dir=LOCAL_EXPORTS) as directory:
            temporary = Path(directory) / "orders.xlsx"
            download_orders(temporary)
            lines = read_export(temporary, start, end)
            source = LOCAL_EXPORTS / f"{start}_{end}_注文.xlsx"
            temporary.replace(source)
    else:
        lines = read_export(source, start, end)

    config = AppConfig.from_dotenv(dotenv_path=str(PROJECT_DIR / ".env"))
    credentials = str(PROJECT_DIR / config.credentials_file)
    client = gspread.service_account(filename=credentials, scopes=gspread.auth.READONLY_SCOPES)
    client.set_timeout(60)
    base = BaseSheetsRepository(credentials, client=client)
    purchase = SheetsPurchaseInfoSheetRepository(credentials, client=client).read(config.purchase_url)
    sales = base.open_worksheet(config.sales_url, "売上/日")
    result = audit(lines, purchase.items, read_sales_costs(sales))
    report_path = REPORTS / f"{start}_{end}.md"
    write_report(report_path, source, start, end, result)
    print(json.dumps({
        "timestamp": datetime.now(timezone.utc).isoformat(), "level": "INFO",
        "version": tomllib.loads((PROJECT_DIR / "pyproject.toml").read_text())["project"]["version"],
        "message": "イーウー注文単価・国内送料の週次照合を保存",
        "logger": "yp_weekly_audit",
        "context": {"orders": len({line.order for line in lines}), "results": dict(Counter(row.status for row in result)),
                    "report": str(report_path)},
    }, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
