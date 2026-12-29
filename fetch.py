#!/usr/bin/env python3
"""AWS公式RSSを取得して、新着一覧の静的HTMLを生成する。
外部ライブラリ不要（標準ライブラリのみ）。"""
import json, html, urllib.request, xml.etree.ElementTree as ET
from datetime import datetime, timezone, timedelta
from pathlib import Path

ROOT = Path(__file__).parent
KEYWORDS = {  # 観点ごとのキーワード。ここを育てるのが勉強ポイント
    "セキュリティ": ["security", "iam", "guardduty", "security hub", "encryption", "vpc"],
    "ガバナンス": ["organizations", "control tower", "policy", "governance", "config"],
    "コスト": ["cost", "billing", "savings", "budget"],
    "AI/エージェント": ["bedrock", "agent", "kiro", "generative ai", "llm"],
    "プラットフォーム": ["eks", "ecs", "lambda", "terraform", "cdk", "devops"],
}

def fetch(url):
    req = urllib.request.Request(url, headers={"User-Agent": "aws-digest/0.1"})
    with urllib.request.urlopen(req, timeout=30) as r:
        return ET.fromstring(r.read())

def parse(feed):
    root = fetch(feed["url"])
    items = []
    for it in root.iter("item"):
        title = (it.findtext("title") or "").strip()
        link = (it.findtext("link") or "").strip()
        date = (it.findtext("pubDate") or "").strip()
        desc = (it.findtext("description") or "").strip()
        text = (title + " " + desc).lower()
        tags = list(feed["tags"]) + [k for k, ws in KEYWORDS.items() if any(w in text for w in ws)]
        items.append({"title": title, "link": link, "date": date,
                      "source": feed["name"], "tags": sorted(set(tags))})
    return items

def main():
    feeds = json.loads((ROOT / "feeds.json").read_text())
    all_items = []
    for f in feeds:
        try:
            all_items += parse(f)
            print(f"ok: {f['name']}")
        except Exception as e:
            print(f"NG: {f['name']}: {e}")
    seen, uniq = set(), []
    for i in all_items:
        if i["link"] not in seen:
            seen.add(i["link"]); uniq.append(i)
    now = datetime.now(timezone(timedelta(hours=9))).strftime("%Y-%m-%d %H:%M JST")
    rows = "\n".join(
        f'<li><span class="src">{html.escape(i["source"])}</span> '
        f'<a href="{html.escape(i["link"])}">{html.escape(i["title"])}</a> '
        f'<span class="tags">{" ".join("#"+t for t in i["tags"])}</span>'
        f'<div class="date">{html.escape(i["date"])}</div></li>' for i in uniq[:100])
    page = f"""<!DOCTYPE html><html lang="ja"><head><meta charset="utf-8">
<title>AWSアップデートまとめ</title><style>
body{{font-family:sans-serif;max-width:860px;margin:2em auto;padding:0 1em;line-height:1.6}}
.src{{color:#e47911;font-size:.85em}} .tags{{color:#555;font-size:.85em}} .date{{color:#888;font-size:.8em}}
li{{margin-bottom:.8em}}</style></head><body>
<h1>AWSアップデートまとめ</h1><p>更新: {now} / {len(uniq)}件</p><ul>{rows}</ul></body></html>"""
    (ROOT / "site").mkdir(parents=True, exist_ok=True)
    (ROOT / "site" / "index.html").write_text(page)
    (ROOT / "site" / "items.json").write_text(json.dumps(uniq, ensure_ascii=False, indent=1))
    print(f"generated site/index.html ({len(uniq)} items)")

if __name__ == "__main__":
    main()
