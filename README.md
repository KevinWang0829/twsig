# 股票提醒（twsig）

自己用的台股操盤桌面軟體：每天收盤後下載上市、上櫃的公開資料，照一份固定的規則檔算出隔天開盤的操作清單（買進、賣出、股數、金額），並記下每一筆有沒有照做、之後的結果。下單由使用者自己做，軟體永遠不下單。

只在 macOS 上、從原始碼建置後使用；沒有可以直接下載安裝的版本。

## 組成

| 部分 | 位置 | 說明 |
|---|---|---|
| 研究引擎與每日執行 | `src/twsig` | Python：下載資料、算每日狀態與操作清單、帳本、通知紀錄、本機伺服器 |
| 頁面 | `app/web` | 純 ES modules，沒有建置步驟；今天、持股、候選、點子、成績單、設定 |
| Mac 外殼 | `app/mac` | Swift：視窗、每天的排程、通知 |
| 規則與研究結果 | `rules`、`registrations`、`reports` | 規則檔、事先登記的假設、回測與檢驗結果 |

## 需要的東西

- macOS 13 以上，Xcode 的命令列工具（Swift 5.9、Python 3.9）
- Node.js（只有跑頁面測試時需要）

## 建置與第一次使用

```bash
python3 -m venv .venv
```

```bash
.venv/bin/pip install -e . pytest
```

```bash
app/mac/build.sh
```

建好之後雙擊 `app/mac/build/股票提醒.app`。第一次打開會下載歷史資料（很久），之後每天約半分鐘。細節見 `docs/Mac外殼.md`。

## 測試

```bash
.venv/bin/pytest -q
```

```bash
node --test "app/tests/*.test.js"
```

```bash
swift test --package-path app/mac
```

## 文件

- `docs/2026-11-26-台股訊號工具-design.md`、`docs/2026-11-28-Mac桌面軟體-design.md`：設計與每一項裁定
- `docs/指令說明.md`：指令
- `docs/畫面說明.md`：每一頁顯示什麼、數字從哪裡來
- `docs/本機介面.md`：頁面和本機伺服器之間的端點
- `docs/操作清單格式.md`、`docs/每日狀態格式.md`：檔案格式
- `docs/Mac外殼.md`：Mac 外殼、排程、通知、移除
- `reports/回測報告.md`：回測結果與限制

## 限制

規則的回測結果與每一項限制寫在 `reports/` 和設計文件裡，請先讀過。資料來自證交所與櫃買中心的公開網頁，格式改變時下載會失敗。這是個人工具，不保證任何結果。
