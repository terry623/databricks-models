"""檢查 Databricks Unity Gateway 更新紀錄，有新模型就開 GitHub Issue。只用標準函式庫與 gh CLI。"""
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
LABEL_NEW = "new-model"
LABEL_ERROR = "watch-error"
LABEL_START = "watch-started"

# 例如「X is now available on Unity Gateway」「X on Unity Gateway」「X now available as a Databricks-hosted model」
MODEL_TITLE = re.compile(
    r"^(?P<name>.+?)(?: (?:is|are))?(?: now)?(?: available)? (?:on Unity Gateway|as a Databricks-hosted model)$", re.I
)
# 標題寫法不同時，改看內文是否說明這是可以呼叫的模型
MODEL_BODY = re.compile(r"access (?:this|these) models? (?:using|through|via) (?:the )?\W*Foundation Model APIs", re.I)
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
        model = match["name"] if match else title if MODEL_BODY.search(body) else None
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
            create_issue(*issue_text(pending), LABEL_NEW)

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
        create_issue("測試通知", "收到這則代表通知設定正常，可以直接關閉。", "test")
        return
    try:
        check()
    except Exception as err:
        report_error(err)
        raise


if __name__ == "__main__":
    sys.exit(main())
