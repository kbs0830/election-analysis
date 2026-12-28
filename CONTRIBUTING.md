# 回報與貢獻 · Contributing

English issues are welcome.

## 回報錯誤

開一張 [issue](https://github.com/kbs0830/election-analysis/issues)，附上：

- 哪一頁、哪一個地方、哪一屆（直接貼網址最好，網址會記住你選的條件）
- 看到的數字，以及你認為正確的數字和出處（例如中選會公告）
- 顯示問題請附瀏覽器與裝置

請不要在 issue 裡放個人資料。

## 原則

- **先有證據**：改數字要說明來源，附改前改後的差異；修錯誤先寫一個會失敗的測試。
- **跟官方總數一致**：`python src/validate.py` 要 0 錯誤。
- **雙擊就能開**：`site/` 不能依賴伺服器或外部網路。
- **政治中立**：只呈現資料與限制，不替結果下政治評價。看不出影響，就寫看不出影響。
- **中英文一起改**：頁面文字有變，`i18n/en.json` 也要更新。

## 送出修改之前

```powershell
.venv\Scripts\pip install --require-hashes -r requirements-e2e.lock
.venv\Scripts\python -m ruff check src tests
.venv\Scripts\python src\check_js.py
.venv\Scripts\python -m pytest --ignore=tests/e2e
.venv\Scripts\python -m pytest tests/e2e
```

新的資料來源先登記在 [SOURCES.md](SOURCES.md)。資料的處理步驟見 [README](README.md#怎麼跑)。
