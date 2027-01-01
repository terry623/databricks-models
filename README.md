# Databricks 新模型通知

每天臺灣時間約 09:17 檢查 Databricks 官方的 [Unity Gateway 更新紀錄](https://docs.databricks.com/aws/en/release-notes/unity-gateway/)。有新模型公告時，自動開一個 Issue 並指派給 repo 擁有者，由 GitHub 寄信或推播。

- 不需要 Databricks 帳號，也不用設定密鑰。
- 第一次執行只記錄現有公告，並開一則「開始監看」的 Issue。
- 只看公告標題：結尾是「on Unity Gateway」或「as a Databricks-hosted model」才算新模型，功能更新、停用等公告會略過。每次執行紀錄會列出每則公告的判斷結果。
- 看過的新模型公告記在 `data/announcements.json`。
- 抓取失敗或頁面格式改變時，會開「模型檢查失敗」的 Issue。

## 手動執行

到 Actions 的「檢查新模型」按 Run workflow。勾選「只送出一則測試通知」可以確認通知是否正常。

## 本機測試

```
python3 -m unittest
```
