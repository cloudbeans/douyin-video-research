#!/usr/bin/env python3
"""抖音视频解析公共函数。"""

from __future__ import annotations

import json
import re
from dataclasses import asdict, dataclass
from datetime import datetime
from pathlib import Path
from typing import Any
from urllib.parse import urlparse

import requests

MOBILE_HEADERS = {
    "User-Agent": (
        "Mozilla/5.0 (iPhone; CPU iPhone OS 17_2 like Mac OS X) "
        "AppleWebKit/605.1.15 (KHTML, like Gecko) Version/17.0 "
        "Mobile/15E148 Safari/604.1"
    )
}

AWEME_ID_RE = re.compile(r"\b(\d{19})\b")


@dataclass
class VideoMetadata:
    video_id: str
    input_value: str
    resolved_url: str
    share_url: str
    title: str
    author: str
    author_signature: str
    create_time_iso: str | None
    duration_seconds: float | None
    play_url: str | None
    hashtags: list[str]
    stats: dict[str, Any]
    has_official_subtitles: bool
    subtitle_infos: Any
    caption_infos: Any

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


def _extract_aweme_id(value: str) -> str:
    match = AWEME_ID_RE.search(value)
    if match:
        return match.group(1)
    raise ValueError(f"无法从输入中识别 aweme_id: {value}")


def normalize_share_url(value: str) -> str:
    value = value.strip()
    if value.startswith(("http://", "https://")):
        return value
    return f"https://www.iesdouyin.com/share/video/{_extract_aweme_id(value)}"


def _choose_page_key(loader_data: dict[str, Any]) -> str:
    for key in ("video_(id)/page", "note_(id)/page"):
        if key in loader_data:
            return key
    raise ValueError(f"无法从 loaderData 中识别视频页面 key: {list(loader_data.keys())[:5]}")


def resolve_video(value: str, timeout: int = 20) -> VideoMetadata:
    """解析抖音分享页，返回统一元数据。"""
    share_url = normalize_share_url(value)
    first = requests.get(share_url, headers=MOBILE_HEADERS, timeout=timeout)
    first.raise_for_status()

    final_url = first.url
    aweme_id = _extract_aweme_id(final_url)
    canonical_url = f"https://www.iesdouyin.com/share/video/{aweme_id}"

    html = requests.get(canonical_url, headers=MOBILE_HEADERS, timeout=timeout)
    html.raise_for_status()

    match = re.search(r"window\._ROUTER_DATA\s*=\s*(.*?)</script>", html.text, re.S)
    if not match:
        raise ValueError("页面中未找到 _ROUTER_DATA，可能是分享页结构变化")

    router_data = json.loads(match.group(1).strip())
    loader_data = router_data.get("loaderData", {})
    page_key = _choose_page_key(loader_data)
    item = loader_data[page_key]["videoInfoRes"]["item_list"][0]

    video = item.get("video", {})
    author = item.get("author", {}) or {}
    subtitle_infos = video.get("subtitle_infos")
    caption_infos = video.get("caption_infos")

    create_ts = item.get("create_time")
    create_time_iso = None
    if create_ts:
        create_time_iso = datetime.fromtimestamp(create_ts).isoformat()

    hashtags = []
    for extra in item.get("text_extra", []) or []:
        tag = extra.get("hashtag_name")
        if tag:
            hashtags.append(tag)

    play_url = None
    play_addr = video.get("play_addr") or {}
    url_list = play_addr.get("url_list") or []
    if url_list:
        play_url = url_list[0].replace("playwm", "play")

    return VideoMetadata(
        video_id=aweme_id,
        input_value=value,
        resolved_url=final_url,
        share_url=canonical_url,
        title=item.get("desc", "").strip(),
        author=author.get("nickname", ""),
        author_signature=author.get("signature", ""),
        create_time_iso=create_time_iso,
        duration_seconds=(video.get("duration") or 0) / 1000 if video.get("duration") else None,
        play_url=play_url,
        hashtags=hashtags,
        stats=item.get("statistics", {}) or {},
        has_official_subtitles=bool(subtitle_infos or caption_infos),
        subtitle_infos=subtitle_infos,
        caption_infos=caption_infos,
    )


def default_output_dir(video_id: str) -> Path:
    return Path("/tmp/douyin-video-research") / video_id


def ensure_dir(path: Path) -> Path:
    path.mkdir(parents=True, exist_ok=True)
    return path


def safe_stem(value: str) -> str:
    value = re.sub(r'[\\/:*?"<>|]+', "_", value).strip()
    return value or "douyin-video"


def host_for_url(value: str) -> str:
    if not value.startswith(("http://", "https://")):
        return ""
    return urlparse(value).netloc

