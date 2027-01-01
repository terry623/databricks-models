"""檢查 Databricks Unity Gateway 更新紀錄，有新模型就發到 Teams channel 或開 GitHub Issue。只用標準函式庫與 gh CLI。"""
import argparse
import json
import os
import re
import subprocess
import sys
import urllib.request
from datetime import datetime
from pathlib import Path

PAGE = "https://docs.databricks.com/aws/en/release-notes/unity-gateway/"
STATE = Path(__file__).parent / "data" / "announcements.json"
TEAMS_BATCH = 20  # Teams 訊息上限 28 KB，一張卡最多放這麼多模型
LABEL_NEW = "new-model"
LABEL_ERROR = "watch-error"
LABEL_START = "watch-started"

# 例如「X is now available on Unity Gateway」「X on Unity Gateway」「X now available as a Databricks-hosted model」
MODEL_TITLE = re.compile(
    r"^(?P<name>.+?)(?: (?:is|are))?(?: now)?(?: available)? (?:on Unity Gateway|as a Databricks-hosted model)$", re.I
)
DATE = re.compile(r"\b((?:January|February|March|April|May|June|July|August|September|October|November|December) \d{1,2}, \d{4})\b")
SERVICE = re.compile(r"system\.ai\.[\w.-]*\w")
KEY_MARK = re.compile(r"<!-- key: (.*?) -->")


def fetch(url):
    req = urllib.request.Request(url, headers={"User-Agent": "model-watch"})
    with urllib.request.urlopen(req, timeout=60) as res:
        return res.read().decode("utf-8")


def normalize(text):
    return re.sub(r"[^a-z0-9.]+", " ", text.lower()).strip()


def slug(title):
    return re.sub(r"\s", "-", re.sub(r"[^\w\s-]", "", title.lower()))


def parse_entries(markdown):
    """回傳每則更新：{title, date, url, services, model, key}；不是新模型時 model 與 key 為 None。"""
    entries = []
    for section in re.split(r"(?m)^(?=### )", markdown)[1:]:
        heading, _, body = section.partition("\n")
        title = re.sub(r"<[^>]+>|`", "", heading[4:]).strip()
        date = DATE.search(body)
        if not date:
            continue
        match = MODEL_TITLE.match(title)
        model = match["name"] if match else None
        entries.append({
            "title": title,
            "date": datetime.strptime(date[1], "%B %d, %Y").strftime("%Y-%m-%d"),
            "url": f"{PAGE}#{slug(title)}",
            "services": sorted(set(SERVICE.findall(body))),
            "model": model,
            "key": normalize(model) if model else None,
        })
    return entries


def validate(entries):
    # 不比較數量變化：跨年時官方可能換新頁，舊公告會整批消失
    if not entries:
        raise ValueError("更新紀錄頁解析不到任何公告，官方頁面格式可能改了")
    if len(entries) >= 20 and not any(e["model"] for e in entries):
        raise ValueError(f"{len(entries)} 則公告裡沒有任何新模型，標題寫法可能改了")


def issue_text(new):
    names = [e["model"] for e in new]
    title = f"新模型上架：{'、'.join(names[:3])}"
    if len(names) > 3:
        title += f" 等 {len(names)} 則"
    lines = ["Databricks Unity Gateway 更新紀錄出現新模型：", ""]
    for e in new:
        lines += [f"### {e['model']}", f"- 公告日期：{e['date']}"]
        if e["services"]:
            lines.append("- 公告提到的模型名稱：" + "、".join(f"`{s}`" for s in e["services"]))
        lines += [f"- [官方公告]({e['url']})", f"<!-- key: {e['key']} -->", ""]
    lines.append("官方會分批開放，你的帳號可能要等一週以上才能使用。")
    return title[:250], "\n".join(lines)


def gh(*args, stdin=None):
    return subprocess.run(
        ["gh", *args], input=stdin, text=True, check=True, stdout=subprocess.PIPE
    ).stdout


def list_issues(label, state):
    return json.loads(
        gh("issue", "list", "--label", label, "--state", state, "--limit", "1000", "--json", "number,body")
    )


def create_issue(title, body, label):
    gh("label", "create", label, "--force")
    print(gh("issue", "create", "--title", title, "--body-file", "-", "--label", label,
             "--assignee", os.environ["ASSIGNEE"], stdin=body))


def text_block(text, **options):
    return {"type": "TextBlock", "text": text, "wrap": True, **options}


def teams_row(e):
    return {
        "type": "Container", "separator": True, "spacing": "Medium",
        "selectAction": {"type": "Action.OpenUrl", "title": f"開啟 {e['model']} 官方公告", "url": e["url"]},
        "items": [{"type": "ColumnSet", "columns": [
            {"type": "Column", "width": "stretch", "items": [
                text_block(e["model"], weight="Bolder"),
                text_block(f"公告日期 {e['date']}", isSubtle=True, size="Small", spacing="None"),
            ]},
            {"type": "Column", "width": "auto", "verticalContentAlignment": "Center",
             "items": [{"type": "TextBlock", "text": "公告 ›", "color": "Accent"}]},
        ]}],
    }


def teams_message(new):
    card = {
        "$schema": "http://adaptivecards.io/schemas/adaptive-card.json",
        "type": "AdaptiveCard",
        "version": "1.5",
        "body": [
            text_block("Databricks Unity Gateway", isSubtle=True, size="Small"),
            text_block(f"新模型上架：{len(new)} 個", size="Large", weight="Bolder", spacing="None"),
            *map(teams_row, new),
            text_block("官方會分批開放，可能要等一週以上才能使用。",
                       isSubtle=True, size="Small", separator=True, spacing="Medium"),
        ],
        "actions": [{"type": "Action.OpenUrl", "title": "查看全部更新紀錄", "url": PAGE}],
    }
    return {"type": "message", "attachments": [
        {"contentType": "application/vnd.microsoft.card.adaptive", "content": card}]}


def send_teams(webhook, new):
    for i in range(0, len(new), TEAMS_BATCH):
        data = json.dumps(teams_message(new[i:i + TEAMS_BATCH]), ensure_ascii=False).encode()
        try:
            req = urllib.request.Request(webhook, data=data, headers={"Content-Type": "application/json"})
            urllib.request.urlopen(req, timeout=60).close()
        except Exception as err:
            # 錯誤會寫進 Issue，原始訊息可能含有 webhook 網址，只留類型與狀態碼
            detail = getattr(err, "code", None) or type(err).__name__
            raise RuntimeError(f"Teams 發送失敗（{detail}）") from None


def notify(new):
    """有設定 TEAMS_WEBHOOK_URL 就發到 Teams，否則開 Issue。"""
    webhook = os.environ.get("TEAMS_WEBHOOK_URL", "").strip()
    if webhook:
        send_teams(webhook, new)
    else:
        create_issue(*issue_text(new), LABEL_NEW)


def check():
    seen = set(json.loads(STATE.read_text())["seen"]) if STATE.exists() else set()
    entries = parse_entries(fetch(PAGE + "index.md"))
    validate(entries)
    for e in entries:
        print(f"{'[模型]' if e['model'] else '[略過]'} {e['date']} {e['model'] or e['title']}")
    models = {e["key"]: e for e in entries if e["model"]}
    new = {k: e for k, e in models.items() if k not in seen}
    print(f"共 {len(entries)} 則公告，{len(models)} 則是新模型，未見過 {len(new)} 則")

    if not seen:
        if not list_issues(LABEL_START, "all"):
            create_issue(
                "開始監看 Databricks 新模型",
                f"已記錄現有的 {len(models)} 則新模型公告。之後有新模型會另外開 Issue 通知你，這則可以直接關閉。",
                LABEL_START,
            )
    elif new:
        # 上次若開了 Issue 卻沒存到紀錄，避免重複通知
        notified = {k for i in list_issues(LABEL_NEW, "all") for k in KEY_MARK.findall(i["body"])}
        pending = [e for k, e in new.items() if k not in notified]
        if pending:
            notify(pending)

    # seen 只增不減：公告移到別頁或暫時消失時不會重複通知
    if new:
        STATE.parent.mkdir(exist_ok=True)
        STATE.write_text(json.dumps({"seen": sorted(seen | set(models))}, indent=2) + "\n")


def report_error(err):
    if list_issues(LABEL_ERROR, "open"):
        print("已有未關閉的異常 Issue，不重複開")
        return
    body = f"這次檢查沒有成功，期間可能漏掉新模型：\n\n```\n{type(err).__name__}: {err}\n```\n\n"
    if os.environ.get("RUN_URL"):
        body += f"[執行紀錄]({os.environ['RUN_URL']})\n\n"
    create_issue("模型檢查失敗", body + "修好後請關閉這個 Issue，下次異常才會再通知。", LABEL_ERROR)


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--test-notification", action="store_true")
    if parser.parse_args().test_notification:
        webhook = os.environ.get("TEAMS_WEBHOOK_URL", "").strip()
        if webhook:
            send_teams(webhook, [{"model": "測試通知（不是真的新模型）", "date": f"{datetime.now():%Y-%m-%d}", "url": PAGE}])
            return
        create_issue("測試通知", "收到這則代表通知設定正常，可以直接關閉。", "test")
        return
    try:
        check()
    except Exception as err:
        report_error(err)
        raise


if __name__ == "__main__":
    sys.exit(main())
