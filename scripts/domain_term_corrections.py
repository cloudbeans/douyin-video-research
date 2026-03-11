#!/usr/bin/env python3
"""垂类术语纠错，目前先覆盖路亚钓鱼场景。"""

from __future__ import annotations

import re
from dataclasses import dataclass


LURE_HINT_KEYWORDS = [
    "路亚",
    "钓鱼",
    "翘嘴",
    "鳜鱼",
    "鲈鱼",
    "黑鱼",
    "马口",
    "米诺",
    "亮片",
    "vib",
    "德州",
    "倒钓",
    "铧尖",
    "标点",
    "咬口",
    "炸水",
    "作钓",
    "水滴轮",
    "纺车轮",
]


@dataclass(frozen=True)
class CorrectionRule:
    pattern: str
    replacement: str
    note: str


LURE_RULES = [
    CorrectionRule(r"步空军", "不空军", "修正常见钓鱼口头语"),
    CorrectionRule(r"陆亚", "路亚", "修正核心术语"),
    CorrectionRule(r"调路亚", "钓路亚", "修正动作词"),
    CorrectionRule(r"调手", "钓手", "修正钓手术语"),
    CorrectionRule(r"误把", "误把", "占位规则，保持正确词组"),
    CorrectionRule(r"五把", "误把", "修正常见误识别"),
    CorrectionRule(r"联用", "鲢鳙", "修正鱼种名称"),
    CorrectionRule(r"摇口", "咬口", "修正鱼讯术语"),
    CorrectionRule(r"不给烤", "不给口", "修正鱼讯术语"),
    CorrectionRule(r"滑尖", "铧尖", "修正地形术语"),
    CorrectionRule(r"花间", "铧尖", "修正地形术语"),
    CorrectionRule(r"华尖", "铧尖", "修正地形术语"),
    CorrectionRule(r"做雕", "作钓", "修正钓鱼动作术语"),
    CorrectionRule(r"作料", "作钓", "修正钓鱼动作术语"),
    CorrectionRule(r"做掉", "作钓", "修正钓鱼动作术语"),
    CorrectionRule(r"掉不到", "钓不到", "修正钓获术语"),
    CorrectionRule(r"掉到了", "钓到了", "修正钓获术语"),
    CorrectionRule(r"重鱼", "中鱼", "修正钓获术语"),
    CorrectionRule(r"赢风", "迎风", "修正风向术语"),
    CorrectionRule(r"背风度", "背风处", "修正位置术语"),
    CorrectionRule(r"赢两个位置", "阴凉的位置", "修正环境描述"),
    CorrectionRule(r"阴两个位置", "阴凉的位置", "修正环境描述"),
    CorrectionRule(r"阴凉的位置中鱼", "阴凉的位置中鱼", "占位规则，保持正确词组"),
    CorrectionRule(r"不以疑惑为目的", "不以鱼获为目的", "修正钓鱼表达"),
    CorrectionRule(r"有效于", "有效的", "修正常见口语误识别"),
    CorrectionRule(r"调舍", "钓手", "修正钓手术语"),
    CorrectionRule(r"调愿", "钓鱼", "修正常见误识别"),
    CorrectionRule(r"耳鱼", "饵鱼", "修正饵鱼术语"),
    CorrectionRule(r"像饵鱼的耳", "像饵鱼的饵", "修正饵型表达"),
    CorrectionRule(r"知子狗", "之字狗", "修正假饵术语"),
    CorrectionRule(r"3\.4颗铅笔", "3.4克铅笔", "修正饵重表达"),
    CorrectionRule(r"圆收", "匀收", "修正收线术语"),
    CorrectionRule(r"榨水", "炸水", "修正表层攻击术语"),
]


def detect_domain(hints: str | None = None, text: str | None = None) -> str | None:
    haystack = f"{hints or ''}\n{text or ''}".lower()
    for keyword in LURE_HINT_KEYWORDS:
        if keyword.lower() in haystack:
            return "lure-fishing"
    return None


def _apply_rules(text: str, rules: list[CorrectionRule]) -> tuple[str, list[dict[str, str]]]:
    corrected = text
    applied: list[dict[str, str]] = []
    for rule in rules:
        updated, count = re.subn(rule.pattern, rule.replacement, corrected)
        if count > 0:
            corrected = updated
            applied.append(
                {
                    "pattern": rule.pattern,
                    "replacement": rule.replacement,
                    "count": str(count),
                    "note": rule.note,
                }
            )
    return corrected, applied


def apply_domain_corrections(
    text: str,
    *,
    hints: str | None = None,
    domain: str | None = None,
) -> tuple[str, str | None, list[dict[str, str]]]:
    selected_domain = domain or detect_domain(hints=hints, text=text)
    if selected_domain != "lure-fishing":
        return text, selected_domain, []
    corrected, applied = _apply_rules(text, LURE_RULES)
    return corrected, selected_domain, applied
