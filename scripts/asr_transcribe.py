#!/usr/bin/env python3
"""为 douyin-video-research 提供统一 ASR 接口。"""

from __future__ import annotations

import json
import os
from pathlib import Path
from typing import Any

from domain_term_corrections import apply_domain_corrections


def _result_base(provider: str, success: bool, **extra: Any) -> dict[str, Any]:
    data = {"provider": provider, "success": success}
    data.update(extra)
    return data


def _transcribe_dashscope(audio_path: Path, model: str | None, context: str | None) -> dict[str, Any]:
    from douyin_mcp_server.asr_module import create_asr_instance

    asr = create_asr_instance(api_key=os.getenv("DASHSCOPE_API_KEY"), model=model or "qwen3-asr-flash")
    result = asr.recognize_file(
        file_path=audio_path,
        context=context,
        language="zh",
        enable_lid=True,
        enable_itn=False,
    )
    if result.get("success"):
        return _result_base(
            provider="dashscope",
            success=True,
            text=result.get("text", ""),
            language=result.get("language"),
            usage=result.get("usage"),
            request_id=result.get("request_id"),
            source="语音转写",
        )
    return _result_base(provider="dashscope", success=False, error=result.get("error", "未知错误"))


def _transcribe_faster_whisper(audio_path: Path, model: str | None) -> dict[str, Any]:
    from faster_whisper import WhisperModel

    selected_model = model or os.getenv("DOUYIN_ASR_LOCAL_MODEL") or "large-v3"
    compute_type = os.getenv("DOUYIN_ASR_COMPUTE_TYPE") or "int8"
    device = os.getenv("DOUYIN_ASR_DEVICE") or "cpu"

    whisper_model = WhisperModel(selected_model, device=device, compute_type=compute_type)
    segments, info = whisper_model.transcribe(
        str(audio_path),
        language="zh",
        vad_filter=True,
        beam_size=5,
        condition_on_previous_text=False,
    )

    items = []
    texts = []
    for segment in segments:
        text = (segment.text or "").strip()
        if not text:
            continue
        items.append(
            {
                "start": round(segment.start, 2),
                "end": round(segment.end, 2),
                "text": text,
            }
        )
        texts.append(text)

    return _result_base(
        provider="faster-whisper",
        success=True,
        text="\n".join(texts),
        language=getattr(info, "language", None),
        duration=getattr(info, "duration", None),
        segments=items,
        model=selected_model,
        source="语音转写",
    )


def transcribe_audio(
    audio_path: Path,
    provider: str = "auto",
    model: str | None = None,
    context: str | None = None,
    hints: str | None = None,
    domain: str | None = None,
) -> dict[str, Any]:
    """按优先级执行 ASR，并返回统一结果。"""
    audio_path = Path(audio_path)
    if not audio_path.exists():
        return _result_base(provider="none", success=False, error=f"音频文件不存在: {audio_path}")

    errors: list[str] = []
    providers = ["dashscope", "faster-whisper"] if provider == "auto" else [provider]

    for name in providers:
        try:
            if name == "dashscope":
                if not os.getenv("DASHSCOPE_API_KEY"):
                    errors.append("dashscope: 未设置 DASHSCOPE_API_KEY")
                    continue
                result = _transcribe_dashscope(audio_path, model=model, context=context)
                return _post_process_result(result, hints=hints, domain=domain)
            if name == "faster-whisper":
                result = _transcribe_faster_whisper(audio_path, model=model)
                return _post_process_result(result, hints=hints, domain=domain)
        except Exception as exc:
            errors.append(f"{name}: {exc}")

    return _result_base(
        provider=provider,
        success=False,
        error="; ".join(errors) if errors else "没有可用的 ASR 提供方",
        source="无",
    )


def _post_process_result(
    result: dict[str, Any],
    *,
    hints: str | None = None,
    domain: str | None = None,
) -> dict[str, Any]:
    if not result.get("success") or not result.get("text"):
        return result

    raw_text = str(result["text"])
    corrected_text, selected_domain, applied = apply_domain_corrections(
        raw_text,
        hints=hints,
        domain=domain,
    )

    output = dict(result)
    output["raw_text"] = raw_text
    output["text"] = corrected_text
    output["domain"] = selected_domain
    output["corrections_applied"] = applied

    segments = output.get("segments")
    if isinstance(segments, list):
        corrected_segments = []
        raw_segments = []
        for item in segments:
            raw_item = dict(item)
            raw_segments.append(raw_item)
            segment_text = str(item.get("text", ""))
            fixed_text, _, _ = apply_domain_corrections(
                segment_text,
                hints=hints,
                domain=selected_domain,
            )
            corrected_item = dict(item)
            corrected_item["text"] = fixed_text
            corrected_segments.append(corrected_item)
        output["raw_segments"] = raw_segments
        output["segments"] = corrected_segments

    if applied:
        output["source"] = "语音转写 + 术语纠错"
    return output


def main() -> None:
    import argparse

    parser = argparse.ArgumentParser(description="执行统一 ASR 转写")
    parser.add_argument("audio_path", help="本地音频路径")
    parser.add_argument("--provider", default="auto", choices=["auto", "dashscope", "faster-whisper"])
    parser.add_argument("--model", default=None)
    parser.add_argument("--context", default=None)
    parser.add_argument("--hints", default=None)
    parser.add_argument("--domain", default=None)
    args = parser.parse_args()

    result = transcribe_audio(
        audio_path=Path(args.audio_path),
        provider=args.provider,
        model=args.model,
        context=args.context,
        hints=args.hints,
        domain=args.domain,
    )
    print(json.dumps(result, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
