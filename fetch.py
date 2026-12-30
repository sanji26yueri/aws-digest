#!/usr/bin/env python3
"""AWS公式RSSを取得し、注目5件を先頭に置いた静的HTMLを生成する。

外部ライブラリ不要（標準ライブラリのみ）。
選定はAI任せにせず、キーワード・新しさ・情報源による説明可能なスコアで行う。
"""
import html
import json
import re
import urllib.request
import xml.etree.ElementTree as ET
from datetime import datetime, timedelta, timezone
from email.utils import parsedate_to_datetime
from pathlib import Path

ROOT = Path(__file__).parent
RECENT_DAYS = 14
TOP_LIMIT = 5
OTHER_LIMIT = 20

# 観点ごとのキーワードと重み。ここを育てるのが勉強ポイント。
RULES = {
    "セキュリティ": (
        ["security", "iam", "guardduty", "security hub", "encryption", "fips", "vpc", "access analyzer"],
        4,
    ),
    "ガバナンス": (
        ["organizations", "control tower", "policy", "policies", "governance", "config", "audit", "compliance", "systems manager"],
        4,
    ),
    "コスト": (["cost", "billing", "savings", "budget", "finops", "price"], 3),
    "AI/エージェント": (
        ["bedrock", "agent", "agents", "kiro", "generative ai", "llm", "guardrail", "guardrails"],
        3,
    ),
    "プラットフォーム": (
        ["eks", "ecs", "lambda", "terraform", "cdk", "devops", "infrastructure as code"],
        3,
    ),
    "ベリフィケーション": (
        ["testing", "validation", "verify", "evaluation", "guardrail", "guardrails", "policy", "policies"],
        4,
    ),
}

SOURCE_BONUS = {
    "AWS What's New": 1.5,
    "AWS Security Blog": 1.0,
    "AWS Management & Governance Blog": 1.0,
}

# 日常の優先度が低めの記事は少し下げる。
PENALTIES = [
    (r"now available in .*region", 4),
    (r"additional (aws )?regions", 4),
    (r"\binstances\b", 2),
    (r"user group", 5),
    (r"^how .+ (built|lowered|achieved|uses|using|modernized|migrated)", 4),
    (r"customer stor", 4),
]


def fetch(url):
    req = urllib.request.Request(url, headers={"User-Agent": "aws-digest/0.2"})
    with urllib.request.urlopen(req, timeout=30) as response:
        return ET.fromstring(response.read())


def contains(text, phrase):
    """部分文字列ではなく、単語・フレーズとして一致するかを見る。"""
    pattern = r"(?<![a-z0-9])" + re.escape(phrase) + r"(?![a-z0-9])"
    return re.search(pattern, text) is not None


def parse(feed):
    root = fetch(feed["url"])
    items = []
    for entry in root.iter("item"):
        title = (entry.findtext("title") or "").strip()
        link = (entry.findtext("link") or "").strip()
        date = (entry.findtext("pubDate") or "").strip()
        description = re.sub(r"<[^>]+>", " ", html.unescape(entry.findtext("description") or ""))
        description = re.sub(r"\s+", " ", description).strip()
        try:
            published = parsedate_to_datetime(date)
        except (TypeError, ValueError):
            published = None
        items.append(
            {
                "title": title,
                "link": link,
                "date": date,
                "description": description,
                "source": feed["name"],
                "feed_tags": list(feed["tags"]),
                "published": published,
            }
        )
    return items


def score_item(item, newest):
    title = item["title"].lower()
    description = item["description"].lower()
    age_days = max(0, (newest - item["published"]).days)
    score = max(0, 10 - age_days) * 0.45 + SOURCE_BONUS.get(item["source"], 0)
    reasons = []

    for category, (words, weight) in RULES.items():
        title_hits = [word for word in words if contains(title, word)]
        description_hits = [
            word for word in words if word not in title_hits and contains(description, word)
        ]
        if title_hits:
            points = weight + min(2, len(title_hits) - 1)
            score += points
            reasons.append({"category": category, "hits": title_hits, "points": points})
        elif description_hits:
            # 本文だけの一致は、タイトル一致より弱く評価する。
            points = weight * 0.35
            score += points
            reasons.append({"category": category, "hits": description_hits, "points": points})

    for pattern, penalty in PENALTIES:
        if re.search(pattern, title):
            score -= penalty

    item["score"] = round(score, 1)
    item["reasons"] = sorted(reasons, key=lambda reason: reason["points"], reverse=True)
    item["primary_category"] = item["reasons"][0]["category"] if item["reasons"] else "全般"
    item["tags"] = sorted(
        set(item["feed_tags"]) | {reason["category"] for reason in reasons}
    )
    return item


def choose_top(items, limit=TOP_LIMIT):
    """上位から選ぶ。ただしカテゴリと情報源が偏りすぎないようにする。"""
    ranked = sorted(items, key=lambda item: (item["score"], item["published"]), reverse=True)
    chosen = []
    category_counts = {}
    source_counts = {}
    for item in ranked:
        category = item["primary_category"]
        source = item["source"]
        if category_counts.get(category, 0) >= 2:
            continue
        if source_counts.get(source, 0) >= 2:
            continue
        chosen.append(item)
        category_counts[category] = category_counts.get(category, 0) + 1
        source_counts[source] = source_counts.get(source, 0) + 1
        if len(chosen) == limit:
            break
    return chosen


def reason_text(item):
    if not item["reasons"]:
        return "直近の公式アップデートとして選定"
    labels = []
    for reason in item["reasons"][:3]:
        hits = ", ".join(reason["hits"][:2])
        labels.append(f"{reason['category']}（{hits}）")
    return " / ".join(labels) + " に関係するため注目"


def summary_text(item, limit=340):
    """公式RSSの説明文から、冒頭の要点をそのまま抜き出す（AI要約ではない）。"""
    text = item["description"].strip()
    if not text:
        return "公式RSSに説明文がありません。詳細は公式リンクで確認してください。"
    sentences = re.split(r"(?<=[.!?])\s+", text)
    summary = ""
    for sentence in sentences:
        if summary and len(summary) + len(sentence) + 1 > limit:
            break
        summary = f"{summary} {sentence}".strip()
        if len(summary) >= 180:
            break
    if len(summary) > limit:
        summary = summary[:limit].rsplit(" ", 1)[0] + "…"
    return summary


def render_page(top, others, recent_count, total_count, generated_at):
    cards = []
    for rank, item in enumerate(top, 1):
        chips = "".join(
            f'<span class="chip">{html.escape(reason["category"])}</span>'
            for reason in item["reasons"][:3]
        )
        cards.append(
            f"""
        <article class="card">
          <div class="rank">{rank}</div>
          <div>
            <div class="chips">{chips}</div>
            <h2><a href="{html.escape(item['link'])}">{html.escape(item['title'])}</a></h2>
            <p class="summary">{html.escape(summary_text(item))}</p>
            <p class="reason"><strong>注目理由：</strong>{html.escape(reason_text(item))}</p>
            <p class="meta">{html.escape(item['source'])} ・ {item['published']:%Y-%m-%d} ・ score {item['score']}</p>
          </div>
        </article>"""
        )

    other_rows = "\n".join(
        f'<li><span>{item["published"]:%m/%d}</span> '
        f'<a href="{html.escape(item["link"])}">{html.escape(item["title"])}</a> '
        f'<small>{html.escape(item["source"])}</small></li>'
        for item in others
    )

    return f"""<!DOCTYPE html>
<html lang="ja"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width, initial-scale=1">
<title>AWSアップデートまとめ</title>
<style>
*{{box-sizing:border-box}} body{{margin:0;background:#f4f6f8;color:#17212b;font-family:-apple-system,BlinkMacSystemFont,"Segoe UI",sans-serif;line-height:1.55}}
main{{max-width:920px;margin:0 auto;padding:28px 18px 48px}} header{{background:#17212b;color:white;border-radius:18px;padding:26px 28px;margin-bottom:22px}}
header h1{{margin:0 0 8px;font-size:clamp(26px,5vw,40px)}} header p{{margin:0;color:#cbd5e1}} .accent{{color:#ff9900}}
.section-title{{display:flex;align-items:baseline;flex-wrap:wrap;gap:10px;margin:24px 2px 14px}} .section-title h2{{margin:0;font-size:24px}} .section-title span{{color:#64748b;font-size:14px}}
.card{{display:grid;grid-template-columns:52px 1fr;gap:16px;background:white;border:1px solid #e2e8f0;border-radius:16px;padding:20px;margin-bottom:14px;box-shadow:0 4px 18px rgba(15,23,42,.05)}}
.rank{{width:44px;height:44px;border-radius:50%;background:#ff9900;color:#17212b;display:grid;place-items:center;font-size:22px;font-weight:800}}
.card h2{{font-size:20px;line-height:1.35;margin:8px 0}} a{{color:#075985;text-decoration:none}} a:hover{{text-decoration:underline}}
.chips{{display:flex;flex-wrap:wrap;gap:6px}} .chip{{background:#e0f2fe;color:#075985;border-radius:999px;padding:2px 9px;font-size:12px;font-weight:700}}
.summary{{margin:8px 0;color:#1f2937}} .reason{{margin:8px 0;color:#334155}} .meta{{margin:0;color:#7c8a99;font-size:13px}}
details{{background:white;border:1px solid #e2e8f0;border-radius:16px;padding:18px 20px}} summary{{cursor:pointer;font-weight:800;font-size:18px}}
details ul{{padding-left:20px}} details li{{margin:10px 0}} details li span{{color:#64748b;font-variant-numeric:tabular-nums}} details small{{color:#94a3b8}}
@media(max-width:560px){{main{{padding:14px 10px 32px}}header{{padding:20px}}.card{{grid-template-columns:40px 1fr;padding:16px;gap:12px}}.rank{{width:36px;height:36px;font-size:18px}}.card h2{{font-size:18px}}}}
</style></head><body><main>
<header><h1>AWSアップデート<span class="accent">まとめ</span></h1>
<p>更新: {generated_at} ・ 直近{RECENT_DAYS}日 {recent_count}件（取得総数 {total_count}件）から、まず読む{len(top)}件を抽出</p></header>
<div class="section-title"><h2>まず読む{len(top)}件</h2><span>セキュリティ／ガバナンス／コスト／AI／プラットフォーム／ベリフィケーション</span></div>
{''.join(cards)}
<details><summary>その他の新着を見る</summary><ul>{other_rows}</ul></details>
</main></body></html>"""


def serializable(item):
    return {
        "title": item["title"],
        "link": item["link"],
        "date": item["date"],
        "source": item["source"],
        "tags": item["tags"],
        "score": item["score"],
        "primary_category": item["primary_category"],
        "reasons": item["reasons"],
    }


def main():
    feeds = json.loads((ROOT / "feeds.json").read_text())
    all_items = []
    for feed in feeds:
        try:
            all_items += parse(feed)
            print(f"ok: {feed['name']}")
        except Exception as error:
            print(f"NG: {feed['name']}: {error}")

    seen = set()
    unique = []
    for item in all_items:
        if item["link"] and item["link"] not in seen and item["published"] is not None:
            seen.add(item["link"])
            unique.append(item)
    if not unique:
        raise RuntimeError("RSSから記事を取得できませんでした")

    newest = max(item["published"] for item in unique)
    recent = [
        score_item(item, newest)
        for item in unique
        if newest - item["published"] <= timedelta(days=RECENT_DAYS)
    ]
    top = choose_top(recent)
    top_links = {item["link"] for item in top}
    others = sorted(
        [item for item in recent if item["link"] not in top_links],
        key=lambda item: item["published"],
        reverse=True,
    )[:OTHER_LIMIT]

    generated_at = datetime.now(timezone(timedelta(hours=9))).strftime("%Y-%m-%d %H:%M JST")
    page = render_page(top, others, len(recent), len(unique), generated_at)

    site = ROOT / "site"
    site.mkdir(parents=True, exist_ok=True)
    (site / "index.html").write_text(page)
    (site / "items.json").write_text(
        json.dumps([serializable(item) for item in recent], ensure_ascii=False, indent=1)
    )
    print(f"generated site/index.html ({len(recent)} recent items, top {len(top)})")
    for rank, item in enumerate(top, 1):
        print(f"{rank}. [{item['score']}] {item['title']}")


if __name__ == "__main__":
    main()
