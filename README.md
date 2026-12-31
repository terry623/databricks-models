# Databricks 新模型通知

每天臺灣時間約 09:17 比對 Databricks 官方的[支援模型清單](https://docs.databricks.com/aws/en/machine-learning/foundation-model-apis/supported-models)。Unity Gateway 有新模型時，自動開一個 Issue 並指派給 repo 擁有者，由 GitHub 寄信或推播。

- 不需要 Databricks 帳號，也不用設定密鑰。
- 第一次執行只建立初始清單，並開一則「開始監看」的 Issue。
- 看過的模型記在 `data/models.json`。
- 抓取失敗或清單異常變短時，會開「模型檢查失敗」的 Issue。

## 手動執行

到 Actions 的「檢查新模型」按 Run workflow。勾選「只送出一則測試通知」可以確認通知是否正常。

## 本機測試

```
python3 -m unittest
```
