#!/usr/bin/env python3
"""为路亚视频生成基于 OpenAI 兼容接口的大模型摘要。"""

from __future__ import annotations

import json
import os
import re
from pathlib import Path
from typing import Any

from openai import OpenAI
from openai import APIError, APIStatusError, RateLimitError

from lure_summary_polisher import polish_lure_summary


DEFAULT_SUMMARY_MODEL = "doubao-seed-2-0-pro-260215"
DEFAULT_OPENAI_BASE_URL = "https://ark.cn-beijing.volces.com/api/v3"
LOCAL_OPENAI_CONFIG_PATH = (
    Path.home() / ".codex" / "skills" / "douyin-video-research" / ".openai_compatible_credentials.json"
)
MAX_TRANSCRIPT_CHARS = 18000
MAX_SEGMENTS = 120
EVIDENCE_PATTERN = re.compile(r"^\[\d{2}:\d{2}-\d{2}:\d{2}\]\s.+$")
NOISY_ASR_TOKENS = ["滤破"]


def _clean_title(title: str) -> str:
    return re.sub(r"#.*", "", title).strip("！!。 ")


def _format_ts(seconds: float) -> str:
    total = int(seconds)
    minutes, secs = divmod(total, 60)
    return f"{minutes:02d}:{secs:02d}"


def _truncate_text(text: str, limit: int = MAX_TRANSCRIPT_CHARS) -> str:
    cleaned = text.strip()
    if len(cleaned) <= limit:
        return cleaned
    return cleaned[:limit].rstrip() + "\n[转写内容已截断]"


def _serialize_segments(transcript: dict[str, Any], limit: int = MAX_SEGMENTS) -> list[str]:
    lines: list[str] = []
    for item in (transcript.get("segments", []) or [])[:limit]:
        text = str(item.get("text", "")).strip()
        if not text:
            continue
        start = _format_ts(float(item.get("start", 0)))
        end = _format_ts(float(item.get("end", 0)))
        lines.append(f"[{start}-{end}] {text}")
    return lines


def _build_source(base_source: str | None, suffix: str) -> str:
    base = (base_source or "语音转写").strip()
    return f"{base} + {suffix}"


def _detect_provider_label(base_url: str) -> str:
    lowered = base_url.lower()
    if "ark.cn-beijing.volces.com" in lowered:
        return "doubao-ark"
    return "openai-compatible"


def _load_openai_compatible_settings(model: str | None = None) -> dict[str, str]:
    local_config: dict[str, Any] = {}
    if LOCAL_OPENAI_CONFIG_PATH.exists():
        local_config = json.loads(LOCAL_OPENAI_CONFIG_PATH.read_text(encoding="utf-8"))

    api_key = (
        os.getenv("DOUYIN_SUMMARY_API_KEY")
        or os.getenv("OPENAI_API_KEY")
        or os.getenv("ARK_API_KEY")
        or local_config.get("api_key")
    )
    if not api_key:
        raise RuntimeError("未配置 OpenAI 兼容接口 API Key")

    base_url = (
        os.getenv("DOUYIN_SUMMARY_BASE_URL")
        or os.getenv("OPENAI_BASE_URL")
        or os.getenv("ARK_BASE_URL")
        or local_config.get("base_url")
        or DEFAULT_OPENAI_BASE_URL
    )
    selected_model = (
        model
        or os.getenv("DOUYIN_SUMMARY_MODEL")
        or os.getenv("OPENAI_MODEL")
        or os.getenv("ARK_MODEL")
        or local_config.get("model")
        or DEFAULT_SUMMARY_MODEL
    )
    return {
        "api_key": str(api_key),
        "base_url": str(base_url),
        "model": str(selected_model),
    }


def _extract_json_block(text: str) -> dict[str, Any]:
    content = text.strip()
    if content.startswith("```"):
        content = re.sub(r"^```(?:json)?\s*", "", content)
        content = re.sub(r"\s*```$", "", content)
    try:
        return json.loads(content)
    except json.JSONDecodeError:
        match = re.search(r"\{.*\}", content, flags=re.DOTALL)
        if not match:
            raise
        return json.loads(match.group(0))


def _normalize_list(raw_value: Any, *, minimum: int = 0, maximum: int = 8) -> list[str]:
    if not isinstance(raw_value, list):
        return []
    items = []
    for item in raw_value:
        text = str(item).strip()
        if text:
            items.append(text)
        if len(items) >= maximum:
            break
    if len(items) < minimum:
        return []
    return items


def _strip_noisy_items(items: list[str], *, minimum: int = 0) -> list[str]:
    cleaned = [item for item in items if not any(token in item for token in NOISY_ASR_TOKENS)]
    if len(cleaned) >= minimum:
        return cleaned
    return items


def _validate_llm_summary(summary: dict[str, Any]) -> tuple[bool, str | None]:
    if not str(summary.get("one_sentence_summary", "")).strip():
        return False, "缺少一句话总结"
    if len(_normalize_list(summary.get("key_points"), minimum=2, maximum=8)) < 2:
        return False, "核心要点不足"
    if len(_normalize_list(summary.get("practical_steps"), minimum=2, maximum=8)) < 2:
        return False, "实操步骤不足"
    evidence_quotes = _normalize_list(summary.get("evidence_quotes"), maximum=10)
    if len(evidence_quotes) < 2:
        return False, "证据片段不足"
    if not all(EVIDENCE_PATTERN.match(item) for item in evidence_quotes[: min(3, len(evidence_quotes))]):
        return False, "证据片段缺少时间戳格式"
    return True, None


def _fallback_summary(
    metadata: dict[str, Any],
    transcript: dict[str, Any],
    *,
    reason: str | None = None,
) -> dict[str, Any]:
    summary = polish_lure_summary(metadata, transcript)
    summary["source"] = _build_source(transcript.get("source"), "规则摘要")
    summary["generation_method"] = "rule"
    summary["summary_provider"] = "rule"
    if reason:
        summary["fallback_reason"] = reason
    note = str(summary.get("confidence_note", "")).strip()
    if note and "规则" not in note:
        summary["confidence_note"] = f"{note} 当前结果来自规则摘要回退。"
    elif not note:
        summary["confidence_note"] = "这是基于转写文本和规则模板整理出的教学笔记，不是逐字字幕。"
    return summary


def _build_messages(metadata: dict[str, Any], transcript: dict[str, Any]) -> list[dict[str, str]]:
    title = _clean_title(str(metadata.get("title", "")))
    hashtags = " ".join(metadata.get("hashtags", []) or [])
    transcript_text = _truncate_text(str(transcript.get("text", "")))
    segments_text = "\n".join(_serialize_segments(transcript))

    system_prompt = (
        "你是中文路亚视频摘要助手。"
        "你的任务是基于给定转写和元数据，整理出结构化教学摘要。"
        "只能依据输入内容总结，不要臆测视频里没讲过的动作、鱼情或装备。"
        "如果转写里有口语噪声，可在不改变原意的前提下去噪。"
        "如果某个词明显是 ASR 噪声且无法从上下文确认，请直接略过，不要强行解释。"
        "必须只返回 JSON，不要输出额外解释。"
    )
    user_prompt = f"""
请把下面这条路亚视频整理成 JSON，对象字段必须严格包含：
- title: 字符串
- scene: 字符串，优先从 `qiaozui_surface_feed`、`spot_selection`、`generic_lure` 中选择
- one_sentence_summary: 字符串
- key_points: 3 到 6 条字符串
- practical_steps: 3 到 6 条字符串
- cautions: 0 到 4 条字符串
- evidence_quotes: 4 到 8 条字符串，每条必须使用 `[MM:SS-MM:SS] 文本` 格式，且尽量直接取自给定 segments
- confidence_note: 字符串，说明这是基于转写整理出的摘要，不是逐字字幕

整理规则：
1. 语言必须是中文，简洁、具体、可执行。
2. `one_sentence_summary` 必须讲清视频的主张或打法核心。
3. `key_points` 写视频真正讲到的判断依据、思路或经验，不要套话。
4. `practical_steps` 写成能照着执行的动作顺序。
5. `cautions` 只保留视频里明确讲到或由转写直接支持的风险提醒。
6. `evidence_quotes` 必须优先选最能支撑结论的时间戳片段，不要伪造时间戳。
7. 如果转写里信息不够，就少写，不要脑补。
8. 遇到明显不确定的术语或动作词，不要自行翻译成确定结论，必要时直接省略。

视频标题：
{title}

作者：
{metadata.get("author", "")}

发布时间：
{metadata.get("create_time_iso", "")}

话题：
{hashtags}

转写全文：
{transcript_text}

带时间戳片段：
{segments_text}
""".strip()
    return [
        {"role": "system", "content": system_prompt},
        {"role": "user", "content": user_prompt},
    ]


def _generate_with_openai_compatible(
    metadata: dict[str, Any],
    transcript: dict[str, Any],
    *,
    model: str | None = None,
) -> dict[str, Any]:
    settings = _load_openai_compatible_settings(model=model)
    client = OpenAI(api_key=settings["api_key"], base_url=settings["base_url"])
    selected_model = settings["model"]
    try:
        completion = client.chat.completions.create(
            model=selected_model,
            temperature=0.2,
            messages=_build_messages(metadata, transcript),
        )
    except RateLimitError as exc:
        raise RuntimeError(f"大模型摘要调用失败：{exc}") from exc
    except APIStatusError as exc:
        raise RuntimeError(f"大模型摘要调用失败：HTTP {exc.status_code}") from exc
    except APIError as exc:
        raise RuntimeError(f"大模型摘要调用失败：{exc}") from exc
    except Exception as exc:
        raise RuntimeError(f"大模型摘要调用失败：{exc}") from exc

    content = completion.choices[0].message.content or ""
    raw_summary = _extract_json_block(content)
    valid, reason = _validate_llm_summary(raw_summary)
    if not valid:
        raise RuntimeError(f"LLM 摘要结果不合格: {reason}")

    summary = {
        "title": _clean_title(str(raw_summary.get("title") or metadata.get("title", ""))),
        "scene": str(raw_summary.get("scene", "generic_lure")).strip() or "generic_lure",
        "domain": "lure-fishing",
        "source": _build_source(transcript.get("source"), "豆包摘要"),
        "generation_method": "llm",
        "summary_provider": _detect_provider_label(settings["base_url"]),
        "summary_model": selected_model,
        "one_sentence_summary": str(raw_summary.get("one_sentence_summary", "")).strip(),
        "key_points": _strip_noisy_items(_normalize_list(raw_summary.get("key_points"), minimum=2, maximum=8), minimum=2),
        "practical_steps": _strip_noisy_items(_normalize_list(raw_summary.get("practical_steps"), minimum=2, maximum=8), minimum=2),
        "cautions": _strip_noisy_items(_normalize_list(raw_summary.get("cautions"), maximum=6)),
        "evidence_quotes": _strip_noisy_items(_normalize_list(raw_summary.get("evidence_quotes"), minimum=2, maximum=10), minimum=2),
        "confidence_note": str(raw_summary.get("confidence_note", "")).strip()
        or "这是基于转写文本和时间戳片段整理出的教学笔记，不是逐字字幕。",
    }
    if any(token in summary["confidence_note"] for token in NOISY_ASR_TOKENS):
        summary["confidence_note"] = "这是基于转写文本和时间戳片段整理出的教学笔记，不是逐字字幕。个别口语噪声已按保守原则省略。"
    return summary


def generate_lure_summary(
    metadata: dict[str, Any],
    transcript: dict[str, Any],
    *,
    provider: str = "openai",
    model: str | None = None,
) -> dict[str, Any]:
    if provider == "rule":
        return _fallback_summary(metadata, transcript)
    if provider != "openai":
        raise RuntimeError(f"不支持的摘要提供方: {provider}")
    return _generate_with_openai_compatible(metadata, transcript, model=model)
