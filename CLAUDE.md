# CLAUDE.md

This file provides guidance to Claude Code (claude.ai/code) when working with code in this repository.

## プロジェクト概要

イーウーパスポート発注自動化システム。Googleシート（売上/日・仕入情報）から発注データを読み込み、Playwrightでイーウーパスポートの注文フォームに自動入力する。発注結果は仕入管理シートに記録し、Chatwork通知も可能。

## コマンド

初回は automation のルートで `uv run ops/setup_python.py --chromium procurements/auto-order` を実行する。以下は `procurements/auto-order` 内で実行する。

```bash
# 残高確認（発注前に必ず実行。終了コード1=残高不足）
uv run --locked python check_balance.py

# 商品発注
uv run --locked python order_items.py

# 梱包材発注
uv run --locked python order_packing_materials.py

# 仕入管理シートの画像を売上/日で入れ直す（--dry-run で差分だけ表示）
uv run --locked python sync_purchase_images.py --since 2026-08-18

# テスト実行
uv run --locked python -m pytest

# 単一テストファイル
uv run --locked python -m pytest tests/test_sheets_reader.py

# 単一テスト関数
uv run --locked python -m pytest tests/test_sheets_reader.py::test_get_order_data_usecase_execute_success

# デプロイ（/deploy スキルで実行）
# git commit → git push → clasp push
```

## アーキテクチャ

DDD（ドメイン駆動設計）に基づく3層構造。エントリポイントは `order_items.py`（商品）、`order_packing_materials.py`（梱包材）、`check_balance.py`（発注前の残高確認）の3つ。

### 残高不足で発注してはならない

残高不足のまま `order_items.py` を走らせると、後半のグループが途中で失敗して**部分発注**になる。発注前に必ず `check_balance.py` を実行する。

**推奨残高は商品代金の 1.2 倍**（`SAFETY_MARGIN_RATE`）。実際の引き落としには送料・手数料が上乗せされるため、商品代金ちょうどでは足りない。2026-08-10 の発注では商品代金 13,380 元に対し実際は 16,400 元が引かれた。

### 発注フォームでは必ず「マッチ」を押す

倉庫（買付担当）から 2026-09-04 に依頼があった。手動注文フォームに打ち込んだ文字は 1688 と
紐付いていないため、店舗・商品・規格の特定に手間がかかる。`_match_order_item` が3つとも押す。

| マッチ | 挙動 |
|---|---|
| 店舗名マッチ | 1クリックで 1688 の正式店舗名に置換（例: 义乌众邦光学仪器有限公司） |
| 商品名マッチ | 1クリックで 1688 の商品名（日本語訳）に置換 |
| 仕様マッチ | ダイアログが開く。規格を選んで「確認」すると仕様名・単価・仕様画像が同期される |

**マッチは `button` ではなく `div`。** `button:has-text()` では掴めない。`div:text-is("店舗名マッチ")` を使う。
入力欄が空のうちは DOM に存在せず、値を入れると現れる。

**規格は完全一致か「区切りの一区画と完全一致」でしか選ばない。** 仕入情報シートの
「色・サイズ等指定」は 1688 の規格名の一部しか持たないことが多い
（シート `1号【白毛】` / 1688 `画刷-1号【白毛】-尼龙毛`）。部分一致にすると
`1号【白毛】` が `11号【白毛】` を巻き込むため、`-` `/` 等で割った区画の完全一致だけを許す。
候補が1つしかない場合は無条件で選ぶ（その規格しか買えないため）。

**候補があるのに一意に決まらないときは、そのグループを発注せず処理全体を中断する。**
テキストのまま提出すると YP 側で「手動注文」のままになり、倉庫が 1688 を特定できない
（2026-09-07 に `Y0806-260907001` が該当し、YP から問い合わせが来た）。勝手に近いものを
選ぶと違う色・サイズが届くため、`SpecMatchRequiredError` を投げて止め、候補一覧を出して
ユーザーに聞く。仕入情報シートの「色・サイズ等指定」を直してから再実行する。
なお **仕様マッチ自体が出ない**場合（規格を持たない商品）は警告だけ出して発注を続ける。

実データ8商品で確認したところ7件が一致した（2026-09-04）。外れたのは 1688 側がサイズのみ
（`XS` `S` …）でシートが `白色S` と色を含んでいたケース。

**規格を紐付けると YP が 1688 の価格で単価を上書きする。** 残高確認（`check_balance.py`）も
仕入管理への記録も仕入情報シートの単価で組んであるため、`_restore_unit_price` がシートの値へ
戻している。差があった場合は WARNING に両方の値を出す。

### YP が注文を断っても画面は変わらない

在庫不足などで断られると、YP は注文確認画面のままトーストを一瞬出すだけで、
**理由は注文作成 API（`POST /purchases/orders/cart`）の応答の `message` にしか残らない**
（`status: false` / `code: 10400`）。以前はこれを見ておらず「注文番号が更新されない＝未成立の可能性」
としか分からなかった。`_click_and_read_submission` が応答を読み、断られたら `OrderRejectedError` で
そのグループを止める。不成立が確定しているので記録も発注数のクリアもせず、`order_items.py` の最後に
理由をまとめて出す。

2026-10-16 に `B0F85B7Y6W`（拡大鏡付きゲージ）で 1688 在庫 999 に対し 1,000 個を出して断られた。
**手動注文フォームに 999 と入れてもカートでは 1,000 に切り上がった**（カートの数量欄では 999 を受け付ける）。
在庫の上限ちょうどで買うときは、カートで数量を直して提出する必要がある。

### 本体・付属部材の注文は完成品1行に統合する

成立した注文は即時記録しつつ、同じ発注実行で成立した注文を累積して既存のASIN単位集約へ渡す。
`SheetsPurchaseManagementRepository.upsert` が、ASINと注文番号の共通部分で今回の行を特定して更新する。
本体400個＋紐400本は完成品400個で、注文番号は改行区切り、原価は両部材を合算する。
同じASINでも注文番号が重ならない過去の仕入ロットは統合しない。状態・到着日等の運用列は変更しない。
2026-09-16の逐次記録導入で毎回1グループだけを渡し、既存の注文横断集約が効かなくなっていた。
回帰テストは `tests/test_incremental_purchase_recording.py`。

### 仕入回数（新商品の初回仕入を赤くする）

仕入管理シートの末尾に **「仕入回数」列**（2026-09-14 時点で CD 列）がある。同一 ASIN を何度目に
仕入れたかを発注時に書き、**1回目＝新商品として初めて仕入れた行は商品名セルを薄赤**にする。

- 回数は **「過去仕入れログ」＋「仕入管理」** を合わせて数える。在庫切れ行は毎月2日に
  過去仕入れログへアーカイブされるため、仕入管理だけを見ると回数が巻き戻る
- 数える単位は**行ではなく購入日**。同一発注が複数行に分かれている行が実在するため、
  同一 ASIN・同一購入日は 1 回として扱う
- **過去仕入れログは行によって値が1列ずれている。** 前半はヘッダー通りだが、後半の行は
  「ステータス」列に購入日が入っている。ヘッダー名だけで購入日を引くと **589行中311行**が
  `#REF! ()` か空になる。`resolve_purchase_date` が候補列を順に見て
  **最初に現れる日付シリアル**（44000〜48000）を採る。注文番号の月日と突合して 203/205 が一致
- **履歴が読めなかったときは回数を空欄にする。** 1 を入れると全行が「初回仕入」として
  赤くなってしまうため、`_with_purchase_counts` は履歴取得に失敗したら何も書かない
- 追加した列は隣の列から**日付書式を引き継ぐ**（1 が `1899/12/31` と表示される）。
  書き込みのたびに数値書式（`NUMBER` / `0`）を当て直している

過去分の埋め直しは次のコマンド。何度実行しても同じ結果になる。

```bash
uv run --locked python backfill_purchase_count.py --dry-run   # 件数と先頭10行を表示
uv run --locked python backfill_purchase_count.py
```

### 空欄を直前の行で埋めてはいけない

仕入管理へ行を追加したあと、**直前の行から数式をコピー**している（挿入した行には数式が入らないため）。
このとき「その列が空かどうか」だけで判断すると、**別商品の値が入る**。

実際に画像列（`=HYPERLINK(..., IMAGE(...))` という数式）で起きた。新商品は
**発注が画像登録より先**なので、発注時点の売上/日の画像は空になる。その結果
仕入管理には直前の行＝まったく別商品の画像が入った（2026-09 の 5 商品）。
売上/日は後から `set_sales_image.py` が直すが、仕入管理はコピーなので追従しない。

**item が値を持つ列（`_create_value_mapping` のキー）はコピー対象から外す。**
空欄は「その行に値が無い」という事実であって、直前行の値で埋めてよい根拠ではない。
列名を別に並べるとマッピングとずれるので、判定はマッピングのキーから引く。

ずれてしまった行は次のコマンドで入れ直す。売上/日 を正、仕入管理をその写しとして扱う。
売上/日 にも画像が無い ASIN は**空にする**（別商品の画像を残す方が有害）。

```bash
uv run --locked python sync_purchase_images.py --dry-run              # 全期間の差分
uv run --locked python sync_purchase_images.py --since 2026-08-18     # 購入日で絞る
uv run --locked python sync_purchase_images.py --asin B0XXXXXXXX      # ASIN で絞る
```

### レイヤー構成

- **domain/entities/**: `Order`（発注情報）、`OrderGroup`（注文番号付きグループ）
- **domain/value_objects/**: 各Googleシートの構造を表す値オブジェクト（`SalesSheet`, `PurchaseInfoSheet`, `PurchaseManagement` 等）
- **domain/repositories/**: 外部永続化のインターフェース（`Protocol`で定義）
- **domain/services/**: `OrderMergeService` — 売上/日と仕入情報をASINで突合し発注データを生成
- **usecases/**: `GetOrderDataUseCase`（発注データ取得）、`group_orders_by_url`（URL別グループ化）
- **infrastructure/**: 外部I/O実装 — gspreadによるGoogleシート操作、Playwrightによるブラウザ自動化、Chatwork通知

### 主要フロー（商品発注）

1. `.env` から設定読み込み（`AppConfig.from_dotenv()`）
2. Googleシート2枚（売上/日・仕入情報）をASINで突合 → 発注数計算（発注数 × 1商品辺り発注数、10以上のみ対象）
3. 同一購入先URLでグループ化（最大5商品/グループ）
4. Playwrightでイーウーパスポートのフォームに自動入力（`OrderAutomation.process_orders`）
5. 仕入管理シートに結果を記録
6. 発注完了分のASINの発注数をクリア
7. Chatwork通知

### リポジトリパターン

`domain/repositories/` に `Protocol` でインターフェースを定義し、`infrastructure/repositories/` に gspread を使った実装を配置。`BaseSheetsRepository` が gspread クライアントの初期化を担当し、各リポジトリがこれを継承。

## 環境変数（.env）

`env.example` を参照。主要な変数:
- `GOOGLE_CREDENTIALS_FILE`: Google Sheets認証情報ファイルパス
- `SALES_SHEET_URL`, `PURCHASE_SHEET_URL`, `PURCHASE_MANAGEMENT_SHEET_URL`: 各シートURL
- `PURCHASE_MANAGEMENT_SHEET_NAME`: 仕入管理ワークシート名
- `YIWUPASSPORT_EMAIL`, `YIWUPASSPORT_PASSWORD`: イーウーパスポートログイン情報
- `HEADLESS`: ブラウザ表示制御（True/False）
- `CHATWORK_API_TOKEN`, `CHATWORK_ROOM_ID`: Chatwork通知設定（オプション）
- `PACKING_MATERIALS_SHEET_URL`, `PURCHASE_HISTORY_SHEET_URL`: 梱包材関連シートURL

## テスト

pytestを使用。外部I/O（gspread, Playwright, Chatwork）はモック化してテスト。テストは `tests/` ディレクトリに配置。
