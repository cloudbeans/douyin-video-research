#!/usr/bin/env python3
"""下载抖音视频、抽帧并按需做 ASR 转写。"""

from __future__ import annotations

import argparse
import json
import math
import subprocess
from pathlib import Path

import requests

from asr_transcribe import transcribe_audio
from douyin_common import default_output_dir, ensure_dir, resolve_video, safe_stem
from lure_summary_polisher import render_markdown
from recommendation_scorer import render_score_markdown, score_video_recommendation
from summary_generator import generate_lure_summary


def download_video(url: str, target: Path, timeout: int = 60) -> None:
    with requests.get(url, stream=True, timeout=timeout) as response:
        response.raise_for_status()
        with target.open("wb") as handle:
            for chunk in response.iter_content(chunk_size=1024 * 1024):
                if chunk:
                    handle.write(chunk)


def run_ffmpeg(args: list[str]) -> None:
    subprocess.run(args, check=True, capture_output=True, text=True)


def extract_frames(video_path: Path, frames_dir: Path, duration: float | None, max_frames: int) -> list[str]:
    ensure_dir(frames_dir)
    if duration and duration > 0:
        interval = max(duration / max_frames, 4.0)
        fps_filter = f"fps=1/{interval:.3f}"
    else:
        fps_filter = "fps=1/6"

    run_ffmpeg(
        [
            "ffmpeg",
            "-y",
            "-i",
            str(video_path),
            "-vf",
            f"{fps_filter},scale=720:-1",
            str(frames_dir / "frame-%03d.jpg"),
        ]
    )
    return sorted(path.name for path in frames_dir.glob("frame-*.jpg"))


def extract_audio(video_path: Path, audio_path: Path) -> None:
    run_ffmpeg(
        [
            "ffmpeg",
            "-y",
            "-i",
            str(video_path),
            "-vn",
            "-ac",
            "1",
            "-ar",
            "16000",
            str(audio_path),
        ]
    )


def create_contact_sheet(frames_dir: Path, output_path: Path) -> str | None:
    try:
        from PIL import Image, ImageDraw
    except Exception:
        return None

    frames = sorted(frames_dir.glob("frame-*.jpg"))
    if not frames:
        return None

    thumbs = []
    for index, path in enumerate(frames, start=1):
        image = Image.open(path).convert("RGB")
        image.thumbnail((240, 426))
        canvas = Image.new("RGB", (240, 456), "white")
        x_pos = (240 - image.width) // 2
        canvas.paste(image, (x_pos, 0))
        draw = ImageDraw.Draw(canvas)
        draw.rectangle((0, 426, 240, 456), fill="black")
        draw.text((8, 432), f"{index}: {path.name}", fill="white")
        thumbs.append(canvas)

    cols = 3
    rows = math.ceil(len(thumbs) / cols)
    sheet = Image.new("RGB", (240 * cols, 456 * rows), (245, 245, 245))
    for index, thumb in enumerate(thumbs):
        x_pos = (index % cols) * 240
        y_pos = (index // cols) * 456
        sheet.paste(thumb, (x_pos, y_pos))

    sheet.save(output_path, quality=90)
    return output_path.name


def main() -> None:
    parser = argparse.ArgumentParser(description="准备抖音视频摘要用证据文件")
    parser.add_argument("input_value", help="抖音链接、分享链接、jingxuan 链接或 aweme_id")
    parser.add_argument("--output-dir", help="输出目录，默认写入 /tmp/douyin-video-research/<video_id>")
    parser.add_argument("--max-frames", type=int, default=12, help="最多抽取多少帧，默认 12")
    parser.add_argument("--transcribe", action="store_true", help="额外执行 ASR 转写")
    parser.add_argument(
        "--asr-provider",
        default="auto",
        choices=["auto", "dashscope", "faster-whisper"],
        help="ASR 提供方，默认 auto",
    )
    parser.add_argument("--asr-model", default=None, help="ASR 模型名")
    parser.add_argument("--asr-context", default=None, help="提升垂类词汇识别的上下文文本")
    parser.add_argument(
        "--summary-provider",
        default="openai",
        choices=["openai", "rule"],
        help="摘要提供方，默认 openai（使用 OpenAI 兼容接口）",
    )
    parser.add_argument("--summary-model", default=None, help="摘要模型名，默认 doubao-seed-2-0-pro-260215")
    args = parser.parse_args()

    metadata = resolve_video(args.input_value)
    output_dir = Path(args.output_dir) if args.output_dir else default_output_dir(metadata.video_id)
    ensure_dir(output_dir)
    ensure_dir(output_dir / "frames")

    title_stem = safe_stem(metadata.title or metadata.video_id)
    video_path = output_dir / f"{title_stem}.mp4"
    audio_path = output_dir / f"{title_stem}.wav"

    if metadata.play_url is None:
        raise SystemExit("当前页面未解析到视频播放地址，无法继续")

    if not video_path.exists():
        download_video(metadata.play_url, video_path)

    frame_names = extract_frames(
        video_path=video_path,
        frames_dir=output_dir / "frames",
        duration=metadata.duration_seconds,
        max_frames=max(args.max_frames, 1),
    )

    if not audio_path.exists():
        extract_audio(video_path, audio_path)

    contact_sheet_name = create_contact_sheet(output_dir / "frames", output_dir / "contact-sheet.jpg")

    transcript = None
    transcript_path = None
    transcript_text_path = None
    polished_summary = None
    polished_summary_path = None
    polished_summary_md_path = None
    recommendation_score = None
    recommendation_score_path = None
    recommendation_score_md_path = None
    if args.transcribe:
        asr_hints = "\n".join(
            part
            for part in [
                metadata.title,
                " ".join(metadata.hashtags),
                args.asr_context,
            ]
            if part
        )
        transcript = transcribe_audio(
            audio_path=audio_path,
            provider=args.asr_provider,
            model=args.asr_model,
            context=args.asr_context,
            hints=asr_hints,
        )
        transcript_path = output_dir / "transcript.json"
        transcript_path.write_text(json.dumps(transcript, ensure_ascii=False, indent=2))
        if transcript.get("success") and transcript.get("text"):
            transcript_text_path = output_dir / "transcript.txt"
            transcript_text_path.write_text(str(transcript["text"]))
        if transcript.get("success") and transcript.get("domain") == "lure-fishing":
            polished_summary = generate_lure_summary(
                metadata.to_dict(),
                transcript,
                provider=args.summary_provider,
                model=args.summary_model,
            )
            polished_summary_path = output_dir / "summary.json"
            polished_summary_path.write_text(json.dumps(polished_summary, ensure_ascii=False, indent=2))
            polished_summary_md_path = output_dir / "summary.md"
            polished_summary_md_path.write_text(render_markdown(polished_summary, metadata.to_dict()))

    recommendation_score = score_video_recommendation(
        metadata=metadata.to_dict(),
        transcript=transcript,
        summary=polished_summary,
    )
    recommendation_score_path = output_dir / "score.json"
    recommendation_score_path.write_text(json.dumps(recommendation_score, ensure_ascii=False, indent=2))
    recommendation_score_md_path = output_dir / "score.md"
    recommendation_score_md_path.write_text(render_score_markdown(recommendation_score))

    manifest = {
        "metadata": metadata.to_dict(),
        "output_dir": str(output_dir),
        "video_path": str(video_path),
        "audio_path": str(audio_path),
        "frames_dir": str(output_dir / "frames"),
        "frames": frame_names,
        "contact_sheet": str(output_dir / contact_sheet_name) if contact_sheet_name else None,
        "transcript_path": str(transcript_path) if transcript_path else None,
        "transcript_text_path": str(transcript_text_path) if transcript_text_path else None,
        "transcript": transcript,
        "summary_path": str(polished_summary_path) if polished_summary_path else None,
        "summary_markdown_path": str(polished_summary_md_path) if polished_summary_md_path else None,
        "summary": polished_summary,
        "score_path": str(recommendation_score_path) if recommendation_score_path else None,
        "score_markdown_path": str(recommendation_score_md_path) if recommendation_score_md_path else None,
        "score": recommendation_score,
    }

    manifest_path = output_dir / "manifest.json"
    manifest_path.write_text(json.dumps(manifest, ensure_ascii=False, indent=2))
    print(json.dumps(manifest, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
