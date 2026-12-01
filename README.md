# 股票提醒（twsig）

自己用的台股操盤桌面軟體：每天收盤後下載上市、上櫃的公開資料，照一份固定的規則檔算出隔天開盤的操作清單（買進、賣出、股數、金額），並記下每一筆有沒有照做、之後的結果。下單由使用者自己做，軟體永遠不下單。

只在 macOS 上使用：可以下載做好的 App，也可以從原始碼建置。

## 下載

到 GitHub 的 Releases 下載 `twsig-desk-0.3.0-arm64.zip`（只給 Apple 晶片的 Mac，macOS 13 以上），解開後把 `股票提醒.app` 先拖進「應用程式」資料夾再打開。App 自己帶著 Python 和引擎，不用另外裝任何東西。第一次打開時 macOS 會說無法確認開發者：到「系統設定 → 隱私權與安全性」按「仍要打開」。資料放在哪裡、搬到另一台 Mac，見 `docs/Mac外殼.md` 第十一節。

從 0.3.0 起 App 會自己更新：它每天最多到 GitHub 看一次有沒有新版，有的話「設定」頁會多一列「新版」，按「更新」就下載、換掉原本的 App、再重新打開，帳本和資料都不動。0.2.0 還不會，要照上面的做法自己下載新版、換掉舊的一次。做法、核對什麼、限制，見 `docs/Mac外殼.md` 第十二節。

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

## 從原始碼建置與第一次使用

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

要做可以下載的 App（和它的 zip）時改用 `app/mac/package.sh`，見 `docs/Mac外殼.md` 第十一節。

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
