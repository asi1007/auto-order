---
description: /order-items - イーウーパスポートで商品を発注する（Googleシートから発注データを集計し、ログイン済みの Chrome で注文フォームに入力）
alwaysApply: false
---

# /order-items コマンド

GoogleシートからASINベースで発注数を集計し、イーウーパスポートの注文フォームに入力して発注する。

## 共通設定

- 作業ディレクトリ: `/Users/wadaatsushi/Documents/automation/procurements/auto-order`
- Python: `/Users/wadaatsushi/Documents/automation/procurements/auto-order/.venv/bin/python`
- 設定ファイル: `.env`

## 画面操作は claude-in-chrome で行う【2026-10-21〜】

YP のログイン画面に **Cloudflare Turnstile** が付き、Playwright（`order_items.py` / `check_balance.py`）は
ログインで必ずタイムアウトする（判定ウィジェットが通信を続け `networkidle` に達しない）。
**判定を自動で突破する改修はしない。** ユーザーのログイン済み Chrome を `claude-in-chrome` で操作する。
ユーザー指示（2026-10-21）: 「次回からもchromeで発注」。

Chrome がログアウトしていたら**ユーザーにログインしてもらう**（パスワード入力と Turnstile は人がやる）。

前後のシート処理は `manual_order.py` が担う。**仕入管理へ手で書いたり、発注数を手で消したりしない。**

| 段 | やること | 実行 |
|---|---|---|
| 1 | 発注内容をグループ単位で出す | `.venv/bin/python manual_order.py plan` |
| 2 | 残高を見る | Chrome で `https://yp.buyer-central.com/home` の「利用可能残高」。`recommended_balance_cny`（商品代金×1.2）未満なら発注せず不足額を報告する |
| 3 | カートが空か見る | `/goods/cart`。残っていると一緒に発注される |
| 4 | **購入の承認を取る** | グループごとの商品（売上/日の日本語名）・数量・金額を表で出し、ユーザーの OK を待つ |
| 5 | グループごとに入力して提出 | 下記「手動注文フォーム」 |
| 6 | **1グループ成立するたびに**記録 | `.venv/bin/python manual_order.py record <注文番号> <ASIN…>` |

`record` は仕入管理への記録・売上/日の発注数クリア・Chatwork 通知（chatwork文章/添付がある商品だけ）を
`order_items.py` と同じ処理で行う。**グループの ASIN は全部渡す**（一部だけだと残りの発注数が残って
二重発注になるので CLI が弾く）。成立するたびに記録するのは、途中で止まったときに二重発注しないため。

### 手動注文フォーム（`/manual`）

1グループ＝1フォーム＝1注文。`plan` の `store_name` と `lines` をそのまま入れる。

1. 店舗名 → 商品名・商品URL → 仕様名 → 数量 → 単価 の順に入れる（クリックしてタイプする。Quasar なので値の直接代入は効かない）
2. **「店舗名マッチ」「商品名マッチ」「仕様マッチ」を押す。** マッチは値を入れると現れる
3. 仕様マッチのダイアログで `spec_name` と**完全一致**の規格を選んで「確認」。軸が2本（例 `全垫 2CM`）なら第1軸を先に押す。
   **一致が無い・複数あるときは提出せずユーザーに聞く**（理由は `CLAUDE.md`「発注フォームでは必ずマッチを押す」）
4. 2商品目以降は「商品N」ラベル左の「+」で行を足し、同じことを繰り返す
5. 「カートに追加」→ カートの数量・小計を確認 →「決済」→「注文提出」→ 確認ダイアログの「注文提出」
6. `/order/list` に出る最新の `Y0806-…` が注文番号。提出前より増えていなければ成立していない

**規格を紐付けると単価は 1688 の価格に固定され、書き換えられない**（Playwright 版のようにシートの値へ戻せない）。
カートの小計が承認時の金額から ±10% 以上ずれたら、提出前に止めて聞く。数量割引で下がることがある
（2026-10-21 の防止カードは 1,000〜9,999枚で 1.2→0.99元）。

**JPY 残高の両替は自動では行われない。** `order_items.py` は発注前に全額を人民元へ両替していた。
資金の移動なので、必要ならホームの「通貨両替」をユーザーに実行してもらう。

### 旧手順（Playwright。Turnstile が外れたときだけ）

`order_items.py` は**フォアグラウンドで1本だけ**。`run_in_background` も `| tail` も使わずログへリダイレクトし、
止まって見えたら `ps aux | grep order_items` で確認する。動いている限り再起動しない。

```bash
cd /Users/wadaatsushi/Documents/automation/procurements/auto-order && .venv/bin/python check_balance.py
cd /Users/wadaatsushi/Documents/automation/procurements/auto-order && .venv/bin/python order_items.py > /tmp/order_items_$(date +%Y%m%d_%H%M%S).log 2>&1
```

## 実行後の記録【必須・省略厳禁】

ユーザーへの報告で終わらせず、同じターン内で Obsidian daily note（`obsidian/main/daily/YYYY-MM-DD.md` の「## Claude Code ログ」配下）へ **1セッション1行**で追記する。形式・記載項目は `/order` の「3. Obsidian daily note へ記録」を参照。対象0件や残高不足で見送った場合もその事実を記録する。

## 処理概要

1. Google Sheetsから発注データ読み取り（売上/仕入情報/仕入管理シート）
2. ASINごとに発注数を集計
3. 購入URLごとにグループ化（最大5商品/フォーム）
4. Playwrightでイーウーパスポートに自動入力
5. 仕入管理シートにASINごと1行で記録（同一ASINが複数注文に分かれた場合は1行に統合）

## 同一ASINの原価は必ず足し算する【自動化済】

仕入情報シートには、**1つのASINに対して複数行（主部材＋補助部材）**が登録されていることがある。

例: `B0FCHM6QQR` A4アクリルフォトフレーム（摆挂两用款）
| 仕入情報 | 商品 | 単価 |
|---|---|---|
| 主部材 | 摆挂两用款 A4アクリルフレーム | 10.60 元 |
| 補助部材 | 钢丝绳（壁掛け用ワイヤー） | 0.98 元 |

これらは購入先URLが違うため**別々の注文番号**になるが、仕入管理シートには**1行**で記録する。
このとき **AS列(現地価格CNY)・AQ列(購入価格JPY)は主部材の単価ではなく、全部材を合算した「1個あたり実原価」**（上例なら **11.58 元**）を入れる。主部材の単価だけを載せると原価が過少になり、利益計算が狂う。

- 実装: `_merge_same_asin_across_groups` / `_sum_unit_price_per_main_quantity`（[infrastructure/purchase_management_recorder.py](infrastructure/purchase_management_recorder.py)）
- 計算式: `全部材の総額（数量×単価）の合計 ÷ 主部材の数量`。補助部材が主部材と同数なら単純な足し算と一致し、1商品に2本使う等で数量が違っても正しくスケールする
- 数量・納品分類・売値は「総額が最大の item」＝主部材から採用。注文番号とURLは改行区切りで併記
- **手作業で仕入管理シートに追記するときも同じルールを適用する**（下の単発追記セクション参照）

## DDD構成

- `domain/entities/` — Order, OrderGroup
- `domain/value_objects/` — SalesSheet, PurchaseInfoSheet等
- `domain/services/` — OrderMergeService
- `usecases/` — GetOrderDataUseCase
- `infrastructure/` — gspread実装, Playwright自動化, Chatwork通知

## テスト

```bash
cd /Users/wadaatsushi/Documents/automation/procurements/auto-order && .venv/bin/python -m pytest
```

## 注意事項

- 最小発注数: 10個以上（計算後）
- Playwright Chromiumが必要（`playwright install chromium`）
- headless=False で実行される（ブラウザ表示あり）

## 報告フォーマット指針

実行ログには `product_name`（仕入情報シートの`題名`＝1688の中国語）が出力されるが、**ユーザー向け報告では中国語名を転載しない**。

代わりに **売上/日シートの`商品名`列（4行目ヘッダー、H列）の日本語名** を使う。ASINで照合して引く。

参考:
- ヘッダー検出: `ASIN` + `発注数` がある行が4行目（1行目の `ASIN_SELL` `TITLE_SELL` は別ヘッダーなので注意）
- コード上は `Order.sales_product_name` に同じ値が入る設計（`OrderMergeService` 参照）
