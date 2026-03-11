#!/usr/bin/env python3
"""解析抖音链接并输出标准化元数据 JSON。"""

from __future__ import annotations

import argparse
import json

from douyin_common import resolve_video


def main() -> None:
    parser = argparse.ArgumentParser(description="解析抖音视频链接或 aweme_id")
    parser.add_argument("input_value", help="抖音链接、分享链接、jingxuan 链接或 aweme_id")
    args = parser.parse_args()

    metadata = resolve_video(args.input_value)
    print(json.dumps(metadata.to_dict(), ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
