# Databricks 新模型通知

每天臺灣時間約 09:17 檢查 Databricks 官方的 [Unity Gateway 更新紀錄](https://docs.databricks.com/aws/en/release-notes/unity-gateway/)。有新模型公告時，自動開一個 Issue 並指派給 repo 擁有者，由 GitHub 寄信或推播。

- 不需要 Databricks 帳號，也不用設定密鑰。
- 第一次執行只記錄現有公告，並開一則「開始監看」的 Issue。
- 只看公告標題：結尾是「on Unity Gateway」或「as a Databricks-hosted model」才算新模型，功能更新、停用等公告會略過。每次執行紀錄會列出每則公告的判斷結果。
- 看過的新模型公告記在 `data/announcements.json`。
- 抓取失敗或頁面格式改變時，會開「模型檢查失敗」的 Issue。

## 改發到 Teams channel

1. 在 Teams 的 Workflows 用「Send webhook alerts to a channel」範本建立流程，觸發權限選「Anyone」，複製產生的網址。
2. 到 repo 的 Settings → Secrets and variables → Actions，新增名為 `TEAMS_WEBHOOK_URL` 的 secret，貼上網址。拿到網址的人都能發訊息，不要寫進程式。

設定後，新模型改用 Adaptive Card 發到 Teams，不再開 Issue；「模型檢查失敗」仍然開 Issue。沒設定時維持開 Issue。

## 手動執行

到 Actions 的「檢查新模型」按 Run workflow。勾選「只送出一則測試通知」可以確認通知是否正常。

## 本機測試

```
python3 -m unittest
```
