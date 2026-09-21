---
description: /order-packing - イーウーパスポートで梱包材を自動発注する
alwaysApply: false
---

# /order-packing コマンド

イーウーパスポートで梱包材（段ボール・緩衝材等）を自動発注する。

## 共通設定

- 作業ディレクトリ: `/Users/wadaatsushi/Documents/automation/procurements/auto-order`
- Python: `/Users/wadaatsushi/Documents/automation/procurements/auto-order/.venv/bin/python`
- 設定ファイル: `.env`

## ⚠️ 多重起動事故防止（絶対厳守）

- `.venv/bin/python order_packing_materials.py` は**フォアグラウンドで1本だけ**実行する。`run_in_background: true` は使わない
- 出力を絞る用途で `| tail -N` `| head -N` を使わない → 出力が空に見えて再起動を誘発する
- 「動いてないように見える」ときは、まず `ps aux | grep order_packing` で存在確認する。**動いている限り再起動禁止**

## 発注前に前回の発注量・発注日を出す【必須】

数量の妥当性は、前回いくつ・いつ買ったかを見ないと判断できない。**発注数を決める前に必ず表示し、ユーザーへ提示する。**

```bash
cd /Users/wadaatsushi/Documents/automation/procurements/auto-order && .venv/bin/python show_last_orders.py            # 発注実績のある全件
cd /Users/wadaatsushi/Documents/automation/procurements/auto-order && .venv/bin/python show_last_orders.py OPP袋3 OPP袋8   # 資材を絞る
```

- 前回と違う数量にするなら理由を添える。判断が割れるなら数量をユーザーに聞く
- 「前回 なし」は発注実績が無い資材。**必ずユーザーに数量を確認する**（既定値を推測しない）
- `order_packing_materials.py` も実行時に「[前回の発注]」として同じ内容をログへ出す

## 数量欄は 1688 の販売単位で書く（ロット資材）

1688 の規格「`12*20(100个)*普通5丝`」は **1個＝100枚入りの袋**で、単価 2.2元もその1袋分。
倉庫は**数量欄を袋数として読む**ので、枚数（50,000）を入れると 50,000袋＝500万枚の発注に見える。
単価を枚単価（0.022）にしていたため合計金額だけは合い、長く気づかれなかった。

2026-09-21 の `Y0806-260921001`（OPP袋3 50,000枚）で倉庫から指摘され、先方が 500個/2.2元 へ直した。

`Order.form_quantity` / `unit_price_for_form` が変換する。**シートは枚数のままでよい**（残数計算と
発注ログが枚数で組まれているため）。

| 仕入先 | 例 | 数量欄 | 単価 |
|---|---|---|---|
| **1688**（`detail.1688.com`） | OPP袋・プチプチ・アクリルシール | **ロット数**（発注数 ÷ ロットサイズ） | **ロット単価**（＝1688の規格単価） |
| **星球彩印**など 1688 以外 | 各種説明書・サンクスカード | 発注数そのまま（枚数） | 枚単価 |

印刷依頼は規格マッチが効かず、数量「3」では印刷屋に通じないので枚数で送る。

- **1688 の資材は発注数がロットサイズの倍数でないと発注を止める。** 半端なロットは買えない
- 倉庫への報告文も 1688 の資材は「**50,000枚 = 500個**」と併記する

## 使用資材シートの「詳細」は 1688 の規格名と同じ表記で書く

`詳細` 列は発注フォームの「仕様マッチ」で 1688 の規格名と突き合わせる。表記がずれると
`規格を特定できません` で**発注せず中断する**（勝手に近いものを選ばない）。

2026-09-21 に OPP袋3 が `12*20（100个）*普通5怂` と入っており落ちた。正しくは `12*20(100个)*普通5丝`。
**半角カッコ、`丝`（`怂` `这` `位` `¾` `対` は誤り）、`个`（`↑` `介` は誤り）。**
落ちたときはログの「候補=」に 1688 側の正しい規格名が全部出るので、そこから選んでシートを直す。

## 実行

```bash
cd /Users/wadaatsushi/Documents/automation/procurements/auto-order && .venv/bin/python order_packing_materials.py > /tmp/order_packing_$(date +%Y%m%d_%H%M%S).log 2>&1
```

必要なログは完了後に `grep -E "ご注文番号|残高|✗|エラー|グループ処理中" /tmp/order_packing_*.log` などで抽出する。

## 実行後の記録【必須・省略厳禁】

ユーザーへの報告で終わらせず、同じターン内で Obsidian daily note（`obsidian/main/daily/YYYY-MM-DD.md` の「## Claude Code ログ」配下）へ **1セッション1行**で追記する。形式・記載項目は `/order` の「3. Obsidian daily note へ記録」を参照。「発注数が0より大きい行なし＝対象なし」で終了した場合も、その事実を記録する。

## 注意事項

- Playwright Chromiumが必要（`playwright install chromium`）
- headless=False で実行される（ブラウザ表示あり）
