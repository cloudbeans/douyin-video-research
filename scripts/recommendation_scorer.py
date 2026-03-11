#!/usr/bin/env python3
"""为抖音候选视频生成推荐评分。"""

from __future__ import annotations

import json
import math
import re
from datetime import datetime
from pathlib import Path
from typing import Any


TEACHING_KEYWORDS = [
    "教程",
    "教学",
    "秘籍",
    "技巧",
    "入门",
    "讲解",
    "干货",
    "课堂",
]

BEGINNER_KEYWORDS = [
    "新手",
    "入门",
    "基础",
    "一分钟",
    "干货",
]

TECHNIQUE_KEYWORDS = [
    "标点",
    "铧尖",
    "翘嘴",
    "鳜鱼",
    "鲈鱼",
    "黑鱼",
    "米诺",
    "亮片",
    "VIB",
    "倒钓",
    "德州",
    "搜索",
    "中鱼",
]

SERIES_HINTS = [
    "第",
    "系列",
    "课堂",
]


def _clean_title(title: str) -> str:
    return re.sub(r"#.*", "", title).strip()


def _clamp(value: float, low: int = 0, high: int = 100) -> int:
    return max(low, min(int(round(value)), high))


def _contains_any(text: str, keywords: list[str]) -> int:
    lower = text.lower()
    return sum(1 for keyword in keywords if keyword.lower() in lower)


def _score_teaching_value(title: str, summary: dict[str, Any] | None) -> tuple[int, list[str]]:
    score = 40
    reasons: list[str] = []
    hits = _contains_any(title, TEACHING_KEYWORDS)
    if hits:
        score += min(30, hits * 8)
        reasons.append("标题明显带教学导向。")
    if summary:
        key_points = len(summary.get("key_points", []))
        practical_steps = len(summary.get("practical_steps", []))
        evidence_quotes = len(summary.get("evidence_quotes", []))
        score += min(18, key_points * 3)
        score += min(12, practical_steps * 4)
        score += min(8, evidence_quotes)
        if key_points or practical_steps:
            reasons.append("摘要中能提炼出明确方法和步骤。")
    return _clamp(score), reasons


def _score_beginner_friendliness(title: str, summary: dict[str, Any] | None, duration_seconds: float | None) -> tuple[int, list[str]]:
    score = 45
    reasons: list[str] = []
    hits = _contains_any(title, BEGINNER_KEYWORDS)
    if hits:
        score += min(20, hits * 8)
        reasons.append("标题对新手更友好。")
    if duration_seconds:
        if duration_seconds <= 150:
            score += 10
            reasons.append("时长较短，适合快速吸收。")
        elif duration_seconds <= 300:
            score += 5
    if summary and len(summary.get("practical_steps", [])) >= 2:
        score += 10
        reasons.append("输出里有可直接执行的实操步骤。")
    return _clamp(score), reasons


def _score_technique_density(title: str, transcript: dict[str, Any] | None, summary: dict[str, Any] | None) -> tuple[int, list[str]]:
    score = 35
    reasons: list[str] = []
    haystack = _clean_title(title)
    if transcript:
        haystack += "\n" + str(transcript.get("text", ""))
    hits = _contains_any(haystack, TECHNIQUE_KEYWORDS)
    if hits:
        score += min(35, hits * 4)
        reasons.append("视频涉及较多路亚术语或具体技法。")
    if summary and len(summary.get("key_points", [])) >= 4:
        score += 10
        reasons.append("摘要里能沉淀出较多技法要点。")
    return _clamp(score), reasons


def _score_credibility(metadata: dict[str, Any], summary: dict[str, Any] | None) -> tuple[int, list[str]]:
    score = 40
    reasons: list[str] = []
    title = str(metadata.get("title", ""))
    if any(hint in title for hint in SERIES_HINTS):
        score += 8
        reasons.append("标题有系列化特征。")
    author = str(metadata.get("author", "")).strip()
    if author:
        score += 5
        reasons.append("作者信息明确。")
    signature = str(metadata.get("author_signature", "")).strip()
    if signature:
        score += 5
    if summary and summary.get("evidence_quotes"):
        score += 12
        reasons.append("有带时间戳的证据片段支持判断。")
    stats = metadata.get("stats", {}) or {}
    collect_count = int(stats.get("collect_count", 0) or 0)
    digg_count = int(stats.get("digg_count", 0) or 0)
    if collect_count >= 5:
        score += 8
        reasons.append("收藏数据说明有一定复看价值。")
    if digg_count >= 20:
        score += 6
    return _clamp(score), reasons


def _score_freshness(metadata: dict[str, Any]) -> tuple[int, list[str]]:
    score = 50
    reasons: list[str] = []
    iso_time = metadata.get("create_time_iso")
    if not iso_time:
        return score, reasons
    try:
        created_at = datetime.fromisoformat(str(iso_time))
        days = (datetime.now() - created_at).days
    except Exception:
        return score, reasons
    if days <= 30:
        score = 95
        reasons.append("发布时间很新。")
    elif days <= 180:
        score = 85
        reasons.append("发布时间较新。")
    elif days <= 365:
        score = 72
    elif days <= 730:
        score = 60
    else:
        score = 45
    return score, reasons


def _score_engagement(metadata: dict[str, Any]) -> tuple[int, list[str]]:
    stats = metadata.get("stats", {}) or {}
    digg = int(stats.get("digg_count", 0) or 0)
    collect = int(stats.get("collect_count", 0) or 0)
    comment = int(stats.get("comment_count", 0) or 0)
    raw = 30 + math.log1p(digg) * 12 + math.log1p(collect) * 18 + math.log1p(comment) * 8
    score = _clamp(raw)
    reasons = []
    if collect > 0:
        reasons.append("有一定收藏和互动数据。")
    return score, reasons


def score_video_recommendation(
    metadata: dict[str, Any],
    transcript: dict[str, Any] | None = None,
    summary: dict[str, Any] | None = None,
) -> dict[str, Any]:
    title = str(metadata.get("title", ""))
    duration_seconds = metadata.get("duration_seconds")

    teaching_value, teaching_reasons = _score_teaching_value(title, summary)
    beginner_friendliness, beginner_reasons = _score_beginner_friendliness(title, summary, duration_seconds)
    technique_density, technique_reasons = _score_technique_density(title, transcript, summary)
    credibility, credibility_reasons = _score_credibility(metadata, summary)
    freshness, freshness_reasons = _score_freshness(metadata)
    engagement, engagement_reasons = _score_engagement(metadata)

    total_score = _clamp(
        teaching_value * 0.28
        + beginner_friendliness * 0.18
        + technique_density * 0.22
        + credibility * 0.18
        + freshness * 0.08
        + engagement * 0.06
    )

    recommendation_level = (
        "强烈推荐" if total_score >= 85 else
        "推荐" if total_score >= 72 else
        "可选" if total_score >= 60 else
        "一般"
    )

    reasons = []
    for bucket in (
        teaching_reasons,
        beginner_reasons,
        technique_reasons,
        credibility_reasons,
        freshness_reasons,
        engagement_reasons,
    ):
        for item in bucket:
            if item not in reasons:
                reasons.append(item)

    return {
        "title": _clean_title(title),
        "total_score": total_score,
        "recommendation_level": recommendation_level,
        "dimension_scores": {
            "teaching_value": teaching_value,
            "beginner_friendliness": beginner_friendliness,
            "technique_density": technique_density,
            "credibility": credibility,
            "freshness": freshness,
            "engagement": engagement,
        },
        "score_reasons": reasons,
        "note": "这是基于标题、热度、摘要结构和证据片段的启发式评分，不等于平台官方热度。",
    }


def render_score_markdown(score: dict[str, Any]) -> str:
    lines = [
        f"# {score['title']}",
        "",
        f"- 总分：{score['total_score']}",
        f"- 推荐等级：{score['recommendation_level']}",
        "",
        "## 维度分",
    ]
    for key, value in score["dimension_scores"].items():
        lines.append(f"- {key}: {value}")
    lines.extend(["", "## 评分依据"])
    lines.extend(f"- {item}" for item in score["score_reasons"])
    lines.extend(["", "## 说明", f"- {score['note']}", ""])
    return "\n".join(lines)


def main() -> None:
    import argparse

    parser = argparse.ArgumentParser(description="对抖音候选视频做推荐评分")
    parser.add_argument("manifest_path", help="manifest.json 路径")
    args = parser.parse_args()

    manifest = json.loads(Path(args.manifest_path).read_text())
    score = score_video_recommendation(
        metadata=manifest["metadata"],
        transcript=manifest.get("transcript"),
        summary=manifest.get("summary"),
    )
    print(json.dumps(score, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
