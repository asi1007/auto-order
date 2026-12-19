import argparse
import json
import re
from datetime import date
from decimal import Decimal
from pathlib import Path
from tempfile import TemporaryDirectory

import gspread

from infrastructure.app_config import AppConfig
from infrastructure.repositories import SheetsPurchaseInfoSheetRepository
from infrastructure.yp_weekly_export import download_orders, read_export
from usecases.supplier_discount import compare_supplier_prices
from usecases.yp_weekly_audit import ExportLine


def order_history(source: Path | None) -> list[ExportLine]:
    if source is not None:
        return read_export(source, date.min, date.max)
    with TemporaryDirectory() as folder:
        export = Path(folder) / "orders.xlsx"
        download_orders(export)
        return read_export(export, date.min, date.max)


def main() -> int:
    parser = argparse.ArgumentParser(description="現行仕入先の決済実績と数量別の見積条件を確認（送信・発注なし）")
    parser.add_argument("asin")
    parser.add_argument("quantity", type=int, help="今回の希望販売数")
    parser.add_argument("--export", type=Path, help="取得済みのYP注文Excel。省略時は最新の全注文を取得")
    parser.add_argument("--usual", type=int, help="通常発注量を仕入単位で指定")
    parser.add_argument("--quote", type=Decimal, help="今回の提示単価（元/仕入単位）")
    parser.add_argument("--freight", type=Decimal, help="今回の中国国内送料の合計（元）")
    args = parser.parse_args()
    if not re.fullmatch(r"[A-Z0-9]{10}", args.asin) or args.quantity <= 0:
        parser.error("ASINと正の希望数を指定してください")
    config = AppConfig.from_dotenv()
    client = gspread.service_account(filename=config.credentials_file, scopes=gspread.auth.READONLY_SCOPES)
    repository = SheetsPurchaseInfoSheetRepository(config.credentials_file, client=client)
    sheet = repository.read(config.purchase_url)
    result = compare_supplier_prices(sheet, args.asin, args.quantity, order_history(args.export),
                                     quote=args.quote, freight=args.freight, usual=args.usual)
    print(json.dumps(result, default=str, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
