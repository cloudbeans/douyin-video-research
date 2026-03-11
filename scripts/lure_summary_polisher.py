#!/usr/bin/env python3
"""把路亚转写整理成更可读的教学摘要。"""

from __future__ import annotations

import json
import re
from pathlib import Path
from typing import Any


FILLER_LINES = {
    "可以",
    "对不对",
    "怎么说呢",
    "今天ok",
    "ok",
    "当然了",
}

SCENE_KEYWORDS = {
    "qiaozui_surface_feed": [
        "翘嘴炸水",
        "炸水",
        "桥洞",
        "饵鱼",
        "铅笔",
        "米诺",
        "之字狗",
        "不给口",
        "匀收",
        "停顿",
        "换个时间点",
    ],
    "spot_selection": [
        "可以重复",
        "随机",
        "买彩票",
        "迎风",
        "背面",
        "铧尖",
        "三个位置",
        "复制这个模式",
        "阴凉的位置",
        "高效",
        "时间有限",
    ],
}

EVIDENCE_GROUPS = {
    "qiaozui_surface_feed": [
        ["声音很闷", "看不到翘嘴", "鱼被打飞", "误把"],
        ["不会超过半小时", "面积比较大", "成片的炸"],
        ["饵鱼", "四到五厘米"],
        ["三到五克", "铅笔", "米诺", "之字狗"],
        ["近二十分钟", "近四十分钟", "暂时离开"],
        ["位置有鱼"],
        ["换个时间点", "下午一点半", "桥洞"],
        ["匀收", "停顿", "钓到了"],
        ["不给口", "别着急", "几个小时", "有收获"],
    ],
    "spot_selection": [
        ["可以重复", "钓鱼也是可以重复的"],
        ["随机", "买彩票"],
        ["迎风", "背面", "铧尖", "三个位置", "试一试"],
        ["复制这个模式", "连续地选择", "阴凉的位置中鱼"],
        ["高效", "时间有限", "生命也有限"],
    ],
}


def _clean_title(title: str) -> str:
    return re.sub(r"#.*", "", title).strip("！!。 ")


def _normalize_lines(text: str) -> list[str]:
    lines = []
    for raw_line in text.splitlines():
        line = raw_line.strip()
        if not line:
            continue
        if line.lower() in FILLER_LINES:
            continue
        lines.append(line)
    return lines


def _format_ts(seconds: float) -> str:
    total = int(seconds)
    minutes, secs = divmod(total, 60)
    return f"{minutes:02d}:{secs:02d}"


def _contains_any(text: str, keywords: list[str]) -> bool:
    return any(keyword in text for keyword in keywords)


def _keyword_score(text: str, keywords: list[str]) -> int:
    return sum(1 for keyword in keywords if keyword in text)


def _select_evidence(transcript: dict[str, Any], keywords: list[str], limit: int = 1) -> list[str]:
    results: list[str] = []
    for item in transcript.get("segments", []) or []:
        text = str(item.get("text", "")).strip()
        if not text:
            continue
        if any(keyword in text for keyword in keywords):
            start = _format_ts(float(item.get("start", 0)))
            end = _format_ts(float(item.get("end", 0)))
            results.append(f"[{start}-{end}] {text}")
        if len(results) >= limit:
            break
    return results


def _collect_grouped_evidence(transcript: dict[str, Any], group_name: str, limit: int = 9) -> list[str]:
    evidence: list[str] = []
    for keywords in EVIDENCE_GROUPS.get(group_name, []):
        evidence.extend(_select_evidence(transcript, keywords, limit=1))

    seen: set[str] = set()
    deduplicated = [item for item in evidence if not (item in seen or seen.add(item))]
    return deduplicated[:limit]


def _detect_scene(title: str, joined_text: str) -> str:
    haystack = f"{title}\n{joined_text}"
    qiaozui_score = _keyword_score(haystack, SCENE_KEYWORDS["qiaozui_surface_feed"])
    spot_score = _keyword_score(haystack, SCENE_KEYWORDS["spot_selection"])

    if ("翘嘴" in haystack and "炸水" in haystack) or qiaozui_score >= 3:
        return "qiaozui_surface_feed"
    if spot_score >= 2:
        return "spot_selection"
    return "generic_lure"


def _build_qiaozui_surface_feed_summary(
    title: str,
    transcript: dict[str, Any],
    joined_text: str,
) -> dict[str, Any]:
    key_points: list[str] = []
    practical_steps: list[str] = []
    cautions: list[str] = []

    if _contains_any(joined_text, ["声音很闷", "看不到翘嘴", "鱼被打飞", "误把"]):
        key_points.append("作者先解释怎么识别翘嘴炸水：声音发闷，常看不到鱼体，但能看到小鱼被打飞，新手也容易把别的鱼种炸水误判成翘嘴。")
    if _contains_any(joined_text, ["不会超过半小时", "面积比较大", "成片的炸"]):
        key_points.append("视频给出的经验是，翘嘴炸水通常持续时间不长，往往不超过半小时，而且经常是一片区域连续炸。")
    if _contains_any(joined_text, ["饵鱼", "四到五厘米", "三到五克", "铅笔", "米诺", "之字狗"]):
        key_points.append("遇到炸水时，作者先按现场饵鱼大小配饵；这次判断饵鱼约 4 到 5 厘米，所以优先 3 到 5 克的小型铅笔、米诺和之字狗。")
    if _contains_any(joined_text, ["近二十分钟", "近四十分钟", "暂时离开", "位置有鱼"]):
        key_points.append("当场试了较长时间没口后，作者没有把这个点判死，而是把它当成“确定有鱼、只是窗口没开”的位置。")
    if _contains_any(joined_text, ["下午一点半", "桥洞", "匀收", "停顿", "钓到了"]):
        key_points.append("隔了几个小时回到桥洞复打，改用小铅笔慢匀收加停顿，最终把鱼钓到，说明回访窗口比当场硬磨更有效。")

    practical_steps.append("先观察炸水范围、声音和饵鱼大小，确认是不是翘嘴在追饵。")
    if _contains_any(joined_text, ["四到五厘米", "三到五克", "铅笔", "米诺", "之字狗"]):
        practical_steps.append("优先用尺寸接近饵鱼的小饵去试，这条视频里对应的是 3 到 5 克的小型铅笔、米诺和之字狗。")
    if _contains_any(joined_text, ["近二十分钟", "近四十分钟", "暂时离开"]):
        practical_steps.append("如果炸水慢慢消失且连续试了一段时间还没口，可以先撤，不要在当下窗口死守。")
    if _contains_any(joined_text, ["换个时间点", "下午一点半", "桥洞"]):
        practical_steps.append("隔几个小时回到同一个有鱼信号的点位复打，优先复查桥洞、边角或刚才炸水最集中的区域。")
    if _contains_any(joined_text, ["匀收", "停顿", "钓到了"]):
        practical_steps.append("回访时用小饵做慢匀收加停顿，让饵在翘嘴可能回游的线路上多停留一拍。")

    cautions.append("炸水不等于当下必中，它更像是在提醒你“这里有鱼”，而不是“现在立刻开口”。")
    if _contains_any(joined_text, ["近四十分钟", "暂时离开", "几个小时"]):
        cautions.append("当场没口很正常，不要因为看到炸水就长时间硬磨；换窗口回访往往更划算。")
    if _contains_any(joined_text, ["饵鱼", "四到五厘米", "三到五克"]):
        cautions.append("饵型和尺寸尽量贴近现场饵鱼，否则容易只看到炸水却始终不给口。")

    evidence = _collect_grouped_evidence(transcript, "qiaozui_surface_feed")
    return {
        "title": title,
        "scene": "qiaozui_surface_feed",
        "domain": "lure-fishing",
        "source": "语音转写 + 术语纠错 + 摘要润色",
        "one_sentence_summary": "视频讲的是翘嘴炸水时的应对思路：先按饵鱼大小匹配小饵试一轮，当下没口也别死磕，隔几个小时回到原点复打，往往更容易出鱼。",
        "key_points": key_points,
        "practical_steps": practical_steps,
        "cautions": cautions,
        "evidence_quotes": evidence,
        "confidence_note": "这是基于转写文本、路亚术语纠错和场景化摘要规则整理出的教学笔记，不是逐字字幕。",
    }


def _build_spot_selection_summary(
    title: str,
    transcript: dict[str, Any],
    joined_text: str,
) -> dict[str, Any]:
    key_points: list[str] = []
    practical_steps: list[str] = []
    cautions: list[str] = []

    if "可以重复" in joined_text:
        key_points.append("好标点的核心不是偶然中鱼，而是能被重复验证、可持续复用的位置。")
    if "随机" in joined_text or "买彩票" in joined_text:
        key_points.append("随机抛投后偶然中鱼，不应被当成稳定有效的作钓策略。")
        cautions.append("不要把偶然中鱼当成长期有效的找点依据。")
    if _contains_any(joined_text, ["迎风", "背面", "铧尖"]):
        key_points.append("像铧尖这类地形，要把迎风面、背风面和尖端位置分别试出来，而不是先入为主。")
        practical_steps.append("到一个标点后，先把迎风面、背风面和尖端依次试一轮。")
    if _contains_any(joined_text, ["复制这个模式", "连续地选择"]):
        key_points.append("一旦发现某类位置连续出鱼，就应该复制这个模式，而不是回到无序试点。")
        practical_steps.append("连续试 2 到 3 个相似标点，确认哪一类位置更稳定出鱼。")
    if "阴凉的位置" in joined_text:
        practical_steps.append("如果多个标点都显示阴凉面更容易中鱼，后续优先搜阴凉面。")
    if _contains_any(joined_text, ["高效", "时间有限"]):
        key_points.append("作钓时间有限，找标点应服务于效率，而不是把时间耗在无规律的乱试上。")
        cautions.append("不要这里试一点、那里试一点，把时间浪费在没有模式的搜索上。")
    if "不以鱼获为目的" in joined_text:
        cautions.append("视频也提醒：如果是放松式作钓，不必执着效率，开心也成立。")

    if not key_points:
        key_points.append("视频围绕路亚找标点展开，重点强调用可复现的方式判断什么位置值得反复作钓。")
    if not practical_steps:
        practical_steps.append("围绕同类地形连续试点，记录哪一类位置更容易中鱼。")

    evidence = _collect_grouped_evidence(transcript, "spot_selection")
    return {
        "title": title,
        "scene": "spot_selection",
        "domain": "lure-fishing",
        "source": "语音转写 + 术语纠错 + 摘要润色",
        "one_sentence_summary": "视频主张用“可重复验证”的思路找路亚标点，先测试同一地形的不同位置，再复制持续出鱼的模式。",
        "key_points": key_points,
        "practical_steps": practical_steps,
        "cautions": cautions,
        "evidence_quotes": evidence,
        "confidence_note": "这是基于转写文本、路亚术语纠错和场景化摘要规则整理出的教学笔记，不是逐字字幕。",
    }


def _build_generic_summary(title: str, transcript: dict[str, Any], joined_text: str) -> dict[str, Any]:
    evidence = []
    for item in transcript.get("segments", []) or []:
        text = str(item.get("text", "")).strip()
        if not text:
            continue
        start = _format_ts(float(item.get("start", 0)))
        end = _format_ts(float(item.get("end", 0)))
        evidence.append(f"[{start}-{end}] {text}")
        if len(evidence) >= 6:
            break

    summary_sentence = "视频围绕路亚实战经验展开，当前无法稳定识别到更细的子场景，因此保留为通用结构化摘要。"
    if "翘嘴" in joined_text:
        summary_sentence = "视频围绕翘嘴路亚实战展开，当前保留通用摘要，重点提取作钓思路、操作步骤和可确认的证据片段。"

    return {
        "title": title,
        "scene": "generic_lure",
        "domain": "lure-fishing",
        "source": "语音转写 + 术语纠错 + 摘要润色",
        "one_sentence_summary": summary_sentence,
        "key_points": [
            "优先从转写里提取可执行的作钓动作、点位判断和口窗信息，而不是把口语内容直接拼成逐字稿。",
            "当暂时识别不出具体教学场景时，摘要会退回通用模式，只保留能被证据片段支撑的结论。",
        ],
        "practical_steps": [
            "先按时间顺序通读证据片段，确认视频主要在讲点位、手法、饵型还是窗口期。",
            "只输出能在转写里找到依据的动作建议，避免凭经验扩写成视频里没讲过的内容。",
        ],
        "cautions": [
            "如果转写噪声较大，这类通用摘要只适合作为阅读辅助，不能代替人工复看视频。",
        ],
        "evidence_quotes": evidence,
        "confidence_note": "这是基于转写文本、路亚术语纠错和通用摘要规则整理出的教学笔记，不是逐字字幕。",
    }


def polish_lure_summary(metadata: dict[str, Any], transcript: dict[str, Any]) -> dict[str, Any]:
    title = _clean_title(str(metadata.get("title", "")))
    lines = _normalize_lines(str(transcript.get("text", "")))
    joined = "\n".join(lines)
    scene = _detect_scene(title, joined)

    if scene == "qiaozui_surface_feed":
        return _build_qiaozui_surface_feed_summary(title, transcript, joined)
    if scene == "spot_selection":
        return _build_spot_selection_summary(title, transcript, joined)
    return _build_generic_summary(title, transcript, joined)


def render_markdown(summary: dict[str, Any], metadata: dict[str, Any]) -> str:
    lines = [
        f"# {summary['title']}",
        "",
        "## 一句话总结",
        summary["one_sentence_summary"],
        "",
        "## 核心要点",
    ]
    lines.extend(f"- {item}" for item in summary["key_points"])
    lines.extend(["", "## 实操步骤"])
    lines.extend(f"- {item}" for item in summary["practical_steps"])
    if summary.get("cautions"):
        lines.extend(["", "## 注意点"])
        lines.extend(f"- {item}" for item in summary["cautions"])
    if summary.get("evidence_quotes"):
        lines.extend(["", "## 证据片段"])
        lines.extend(f"- {item}" for item in summary["evidence_quotes"])
    lines.extend(
        [
            "",
            "## 说明",
            f"- 来源：{summary['source']}",
            f"- 摘要方式：{summary.get('generation_method', 'unknown')}",
            f"- 摘要提供方：{summary.get('summary_provider', 'unknown')}",
            f"- 作者：{metadata.get('author', '')}",
            f"- 发布时间：{metadata.get('create_time_iso', '')}",
        ]
    )
    if summary.get("summary_model"):
        lines.append(f"- 摘要模型：{summary['summary_model']}")
    if summary.get("fallback_reason"):
        lines.append(f"- 回退原因：{summary['fallback_reason']}")
    lines.extend(
        [
            f"- 备注：{summary['confidence_note']}",
            "",
        ]
    )
    return "\n".join(lines)


def main() -> None:
    import argparse

    parser = argparse.ArgumentParser(description="润色路亚类视频摘要")
    parser.add_argument("manifest_path", help="manifest.json 路径")
    args = parser.parse_args()

    manifest = json.loads(Path(args.manifest_path).read_text(encoding="utf-8"))
    summary = polish_lure_summary(manifest["metadata"], manifest["transcript"])
    print(json.dumps(summary, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
