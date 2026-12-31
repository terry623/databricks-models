"""比對 Databricks 官方支援模型清單，有新模型就開 GitHub Issue。只用標準函式庫與 gh CLI。"""
import argparse
import json
import os
import re
import subprocess
import sys
import urllib.request
import xml.etree.ElementTree as ET
from pathlib import Path

DOCS = "https://docs.databricks.com/aws/en/machine-learning/foundation-model-apis/supported-models"
FEED = "https://docs.databricks.com/aws/en/feed.xml"
RELEASE_NOTES = "https://docs.databricks.com/aws/en/release-notes/unity-gateway/"
STATE = Path(__file__).parent / "data" / "models.json"
MIN_MODELS = 10  # 少於這個數量視為頁面格式改變
MIN_RATIO = 0.6  # 比上次的清單少超過四成也視為異常
LABEL_NEW = "new-model"
LABEL_ERROR = "watch-error"

NAME_LINE = re.compile(r"Model service name\W*?(system\.ai\.[\w.-]*\w)", re.I)
SERVICE = re.compile(r"system\.ai\.[\w.-]*\w")


def fetch(url):
    req = urllib.request.Request(url, headers={"User-Agent": "model-watch"})
    with urllib.request.urlopen(req, timeout=60) as res:
        return res.read().decode("utf-8")


def parse_models(markdown):
    """回傳 {模型服務名稱: {title, url}}。"""
    models = {}
    for section in re.split(r"(?m)^(?=#{2,4} )", markdown):
        heading = section.split("\n", 1)[0].lstrip("# ")
        anchor = re.search(r'id="([^"]+)"', heading)
        title = re.sub(r"<[^>]+>", "", heading).strip()
        url = f"{DOCS}#{anchor.group(1)}" if anchor else DOCS
        for name in NAME_LINE.findall(section):
            models.setdefault(name, {"title": title or name, "url": url})
    return models


def validate(current, previous):
    if len(current) < MIN_MODELS:
        raise ValueError(f"只解析到 {len(current)} 個模型，官方頁面格式可能改了")
    if previous and len(current) < previous * MIN_RATIO:
        raise ValueError(f"模型數量從 {previous} 掉到 {len(current)}，可能沒有抓完整")


def normalize(text):
    return re.sub(r"[^a-z0-9.]+", " ", text.lower()).strip()


def find_announcement(title, feed_xml):
    """在 RSS 找對應公告，回傳 (日期, 連結)；找不到回傳 None。"""
    pattern = re.compile(re.escape(normalize(title)) + r" (is|are|now|on)\b")
    for item in ET.fromstring(feed_xml).iter("item"):
        if pattern.match(normalize(item.findtext("title", ""))):
            return item.findtext("pubDate", "")[:16].strip(), item.findtext("link", "")
    return None


def issue_text(new, feed_xml):
    names = [m["title"] for m in new.values()]
    title = f"新模型上架：{'、'.join(names[:3])}"
    if len(names) > 3:
        title += f" 等 {len(names)} 個"
    lines = ["Databricks Unity Gateway 的支援清單出現新模型：", ""]
    for name, model in new.items():
        lines += [f"### {model['title']}", f"- 模型名稱：`{name}`", f"- [官方說明]({model['url']})"]
        found = None
        try:
            found = find_announcement(model["title"], feed_xml) if feed_xml else None
        except ET.ParseError:
            pass
        if found:
            lines.append(f"- [上架公告]({found[1]})（{found[0]}）")
        else:
            lines.append(f"- 找不到對應公告，可查看[更新紀錄]({RELEASE_NOTES})")
        lines.append("")
    lines.append("文件有列出不代表你所在的區域已經能用，請以官方說明為準。")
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
    state = json.loads(STATE.read_text()) if STATE.exists() else {"last_count": 0, "seen": []}
    markdown = fetch(DOCS + ".md")
    current = parse_models(markdown)
    validate(current, state["last_count"])
    seen = set(state["seen"])
    new = {k: v for k, v in current.items() if k not in seen}
    print(f"目前 {len(current)} 個模型，未見過 {len(new)} 個")
    if other := set(SERVICE.findall(markdown)) - set(current):
        print(f"頁面提到但不是模型名稱欄位的項目：{sorted(other)}")

    if not seen:
        create_issue(
            "開始監看 Databricks 新模型",
            f"已建立初始清單，共 {len(current)} 個模型。之後有新模型會另外開 Issue 通知你，這則可以直接關閉。",
            "watch-started",
        )
    elif new:
        # 上次若開了 Issue 卻沒存到清單，避免重複通知
        notified = {n for i in list_issues(LABEL_NEW, "all") for n in SERVICE.findall(i["body"])}
        pending = {k: v for k, v in new.items() if k not in notified}
        if pending:
            try:
                feed = fetch(FEED)
            except OSError as err:
                print(f"RSS 抓取失敗，略過公告連結：{err}")
                feed = ""
            create_issue(*issue_text(pending, feed), LABEL_NEW)

    # seen 只增不減：模型暫時消失又出現時不會重複通知
    result = {"last_count": len(current), "seen": sorted(seen | set(current))}
    if result != state:
        STATE.parent.mkdir(exist_ok=True)
        STATE.write_text(json.dumps(result, indent=2) + "\n")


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
