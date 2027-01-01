"""Fake ``mdcx.cmd.crawl`` used by tests (no network, deterministic output)."""

from __future__ import annotations

import argparse
import json
import sys
import time


def app() -> None:
    parser = argparse.ArgumentParser(prog="crawl", add_help=False)
    parser.add_argument("--site", "-s", action="append", default=[])
    parser.add_argument("--number", "-n", default="")
    parser.add_argument("--output", "-o", default="")
    parser.add_argument("--timeout", "-t", type=int, default=5)
    parser.add_argument("--retry", "-r", type=int, default=1)
    parser.add_argument("--proxy", "-p", default="")
    args, _unknown = parser.parse_known_args()

    site = (args.site or ["airav_cc"])[0]
    number = args.number or ""
    if site == "slow":
        time.sleep(60)
    if site == "broken" or number.upper().startswith("FAIL"):
        print(f"错误: 站点 {site} 未找到番号 {number}", flush=True)
        return

    data = {
        "number": number,
        "mosaic": "有码",
        "image_download": True,
        "actors": ["示例演员甲", "示例演员乙"] if site == "airav_cc" else [],
        "all_actors": ["示例演员甲", "示例演员乙"],
        "directors": ["示例导演"],
        "extrafanart": [],
        "originalplot": "示例原始简介。",
        "originaltitle": f"{number} 示例原标题（{site}）",
        "outline": f"{number} 的示例简介，来源 {site}。",
        "poster": f"https://example.invalid/{site}/{number}/poster.jpg",
        "publisher": "示例发行",
        "release": "2026-01-15",
        "runtime": "120",
        "score": "4.5",
        "series": "示例系列",
        "studio": "示例制作",
        "tags": ["剧情", f"标签-{site}"],
        "thumb": f"https://example.invalid/{site}/{number}/thumb.jpg",
        "title": f"{number} 示例标题（{site}）",
        "trailer": "",
        "wanted": "",
        "year": "2026",
        "image_cut": "right",
        "source": site,
        "external_id": f"{site}-{number}",
    }
    if args.output:
        with open(args.output, "w", encoding="utf-8") as handle:
            json.dump(data, handle, ensure_ascii=False, indent=2)
    print(f"成功: {site} {number}", flush=True)


if __name__ == "__main__":
    app()
