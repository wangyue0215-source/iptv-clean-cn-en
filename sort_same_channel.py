# -*- coding: utf-8 -*-
"""同频道多条源按实测速度与清晰度降序排列。"""
import os
import re
import csv
import json
import unicodedata
from collections import defaultdict

BASE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
WORK = os.path.join(BASE, "_整理工作")
FINAL = os.path.join(BASE, "IPTV_华语英语_整理版.m3u8")
OUT_CSV = os.path.join(WORK, "同频道速度清晰度排序.csv")
REPORT = os.path.join(WORK, "同频道排序报告.json")

EXTINF_RE = re.compile(r"^#EXTINF:(-?\d+)\s*(.*?),(.*)$")
ATTR_RE = re.compile(r'([\w-]+)="([^"]*)"')


def base_key(name):
    trimmed = re.sub(r"\s+[\w\u00c0-\u024f]$", "", (name or "").strip())
    normalized = unicodedata.normalize("NFKD", trimmed)
    normalized = "".join(c for c in normalized if not unicodedata.combining(c))
    return re.sub(r"[^0-9a-z\u4e00-\u9fff]+", "", normalized.lower())


def channel_key(name, tvg_id=""):
    m = re.search(r"CCTV-?(\d+)", name or "", re.I)
    if m:
        return "cctv" + m.group(1)
    m = re.match(r"CCTV(\d+)$", tvg_id or "", re.I)
    if m:
        return "cctv" + m.group(1)
    return base_key(name)


def clarity(u):
    s = (u or "").lower()
    if re.search(r"2160|4k|uhd", s):
        return 4
    if re.search(r"1080|fullhd|fhd", s):
        return 3
    if re.search(r"720", s):
        return 2
    if re.search(r"576|480", s):
        return 1
    return 0


def norm_url(u):
    return re.sub(r"#.*$", "", (u or "").strip()).lower().rstrip("/")


def parse():
    lines = open(FINAL, encoding="utf-8").read().splitlines()
    blocks = []
    for i, line in enumerate(lines):
        if not line.startswith("#EXTINF:"):
            continue
        m = EXTINF_RE.match(line)
        if not m:
            continue
        attrs = dict(ATTR_RE.findall(m.group(2)))
        j = i + 1
        while j < len(lines) and lines[j].startswith("#"):
            j += 1
        if j < len(lines):
            blocks.append({"start": i, "end": j, "lines": lines[i:j + 1],
                           "name": m.group(3).strip(), "attrs": attrs, "url": lines[j]})
    return lines, blocks


def load_cache():
    out = {}
    for fn in ("smooth_test_cache_20261219.json", "smooth_rank_cache.json"):
        p = os.path.join(WORK, fn)
        if os.path.exists(p):
            out.update(json.load(open(p, encoding="utf-8")))
    return out


def main():
    lines, blocks = parse()
    cache = load_cache()
    groups = defaultdict(list)
    for b in blocks:
        groups[channel_key(b["name"], b["attrs"].get("tvg-id", ""))].append(b)
    multi = {k: v for k, v in groups.items() if k and len(v) > 1}

    def bkey(b):
        r = cache.get(norm_url(b["url"]), {})
        return (-float(r.get("速率Mbps") or 0), -clarity(b["url"]),
                0 if b["url"].lower().startswith("https://") else 1, b["name"])

    out = []
    consumed = set()
    rows = []
    for b in blocks:
        k = channel_key(b["name"], b["attrs"].get("tvg-id", ""))
        if b["start"] in consumed:
            continue
        if k not in multi:
            out.extend(b["lines"])
            continue
        ordered = sorted(multi[k], key=bkey)
        for item in ordered:
            consumed.add(item["start"])
            out.extend(item["lines"])
            r = cache.get(norm_url(item["url"]), {})
            rows.append([k, item["name"], item["url"], r.get("速率Mbps", ""),
                         clarity(item["url"]), r.get("判定", "")])
        del multi[k]
    open(FINAL, "w", encoding="utf-8", newline="\n").write("\n".join(out) + "\n")
    with open(OUT_CSV, "w", newline="", encoding="utf-8-sig") as f:
        w = csv.writer(f)
        w.writerow(["同频道键", "频道名", "播放地址", "速率Mbps", "清晰度等级", "判定"])
        w.writerows(rows)
    report = {"频道数": len(blocks), "同频道组": sum(1 for _, v in groups.items() if v and len(v) > 1),
              "排序条目": len(rows)}
    json.dump(report, open(REPORT, "w", encoding="utf-8"), ensure_ascii=False, indent=2)
    print(json.dumps(report, ensure_ascii=False, indent=2), flush=True)


if __name__ == "__main__":
    main()
