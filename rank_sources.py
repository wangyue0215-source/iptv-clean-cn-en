# -*- coding: utf-8 -*-
"""同名频道多源按速度、清晰度排序：保留最快且最清晰的地址作为首选。

用法：python rank_sources.py
"""
import os
import re
import csv
import json
import time
import urllib.parse
from collections import defaultdict
from concurrent.futures import ThreadPoolExecutor, as_completed

import build_iptv
import prune_final

ROOT = build_iptv.ROOT
WORK = build_iptv.WORK
FINAL = build_iptv.FINAL
SOURCE_CACHE = os.path.join(WORK, "smooth_rank_cache.json")
BLOCK_PATH = os.path.join(WORK, "data", "unsmooth_urls.txt")
OUT_CSV = os.path.join(WORK, "速度清晰度重排清单.csv")
REPORT = os.path.join(WORK, "速度清晰度重排报告.json")

EXTINF_RE = re.compile(r"^#EXTINF:(-?\d+)\s*(.*?),(.*)$")
ATTR_RE = re.compile(r'([\w-]+)="([^"]*)"')
WORKERS = 48


def parse_final(path):
    lines = open(path, encoding="utf-8").read().splitlines()
    items = []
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
            items.append({"i": i, "j": j, "name": m.group(3).strip(),
                          "attrs": attrs, "url": lines[j].strip()})
    return lines, items


def clarity_score(u, name=""):
    blob = (u + " " + name).lower()
    if re.search(r"2160|4k|uhd", blob):
        return 4
    if re.search(r"1080|fullhd|fhd", blob):
        return 3
    if re.search(r"720", blob):
        return 2
    if re.search(r"576|480", blob):
        return 1
    return 0


def rank_key(u, name, cache):
    r = cache.get(prune_final.norm_url(u), {})
    ok = 1 if r.get("判定") == "流畅" else 0
    speed = float(r.get("速率Mbps") or 0)
    return (ok, round(speed, 3), clarity_score(u, name),
            1 if u.lower().startswith("https://") else 0,
            build_iptv.url_score(u))


def collect_sources():
    by_url, by_key = defaultdict(list), defaultdict(list)
    for dp, dns, fns in os.walk(ROOT):
        dns[:] = [d for d in dns if d not in ("_整理工作", ".workbuddy-ai")]
        for fn in sorted(fns):
            if not fn.lower().endswith(build_iptv.EXTS):
                continue
            p = os.path.join(dp, fn)
            if os.path.abspath(p) == os.path.abspath(FINAL):
                continue
            head = open(p, "rb").read(256).decode("utf-8-sig", "ignore").upper()
            if not (fn.lower().endswith((".m3u8", ".m3u")) or "#EXTM3U" in head):
                continue
            _, entries = build_iptv.parse_file(p)
            for e in entries:
                u = (e.get("url") or "").strip()
                if not u:
                    continue
                key = build_iptv.norm_name(build_iptv.effective_name(e["name"])[0])
                e["url"] = u
                e["key"] = key
                by_url[prune_final.norm_url(u)].append(e)
                by_key[key].append(e)
    return by_url, by_key


def main():
    t0 = time.time()
    lines, entries = parse_final(FINAL)
    by_url, by_key = collect_sources()
    blocked = set()
    if os.path.exists(BLOCK_PATH):
        blocked = {x.strip().lower() for x in open(BLOCK_PATH, encoding="utf-8") if x.strip()}
    cache = {}
    if os.path.exists(SOURCE_CACHE):
        try:
            cache = json.load(open(SOURCE_CACHE, encoding="utf-8"))
        except Exception:
            cache = {}
    # 已有实测结果直接继承
    smooth_path = os.path.join(WORK, "smooth_test_cache_20261219.json")
    if os.path.exists(smooth_path):
        cache.update(json.load(open(smooth_path, encoding="utf-8")))

    plans = []
    todo = set()
    for e in entries:
        key = ""
        seeds = by_url.get(prune_final.norm_url(e["url"]), [])
        if seeds:
            key = seeds[0]["key"]
        else:
            key = build_iptv.norm_name(e["name"])
        candidates = []
        for src in seeds + by_key.get(key, []):
            u = (src.get("url") or "").strip()
            if not u or prune_final.norm_url(u) in blocked:
                continue
            if u not in candidates:
                candidates.append(u)
        if prune_final.norm_url(e["url"]) not in {prune_final.norm_url(u) for u in candidates}:
            candidates.insert(0, e["url"])
        if not candidates:
            candidates = [e["url"]]
        candidates = candidates[:3]
        for u in candidates:
            if re.match(r"^https?://", u, re.I) and prune_final.norm_url(u) not in cache:
                todo.add(u)
        plans.append((e, candidates))

    print("候选地址 %d 条，待复测 %d 条" % (sum(len(c) for _, c in plans), len(todo)), flush=True)
    if todo:
        with ThreadPoolExecutor(max_workers=WORKERS) as pool:
            futures = {pool.submit(prune_final.probe_stream, u): u for u in todo}
            done = 0
            for fut in as_completed(futures):
                u = futures[fut]
                try:
                    cache[u] = fut.result()
                except Exception as exc:
                    cache[u] = {"判定": "不流畅", "原因": type(exc).__name__, "速率Mbps": 0}
                done += 1
                if done % 200 == 0:
                    print("已复测 %d/%d" % (done, len(todo)), flush=True)
        json.dump(cache, open(SOURCE_CACHE, "w", encoding="utf-8"), ensure_ascii=False, indent=1)

    rows, changed = [], 0
    for e, candidates in plans:
        best = max(candidates, key=lambda u: rank_key(u, e["name"], cache))
        if prune_final.norm_url(best) != prune_final.norm_url(e["url"]):
            lines[e["j"]] = best
            changed += 1
            r = cache.get(prune_final.norm_url(best), {})
            rows.append([e["name"], e["url"], best, r.get("速率Mbps", ""),
                         clarity_score(best, e["name"]), r.get("判定", "")])
    open(FINAL, "w", encoding="utf-8", newline="\n").write("\n".join(lines) + "\n")
    with open(OUT_CSV, "w", newline="", encoding="utf-8-sig") as f:
        w = csv.writer(f)
        w.writerow(["频道名", "原地址", "新地址", "速率Mbps", "清晰度等级", "判定"])
        w.writerows(rows)
    report = {"频道数": len(entries), "换用更快更清晰源": changed,
              "耗时秒": round(time.time() - t0, 1)}
    json.dump(report, open(REPORT, "w", encoding="utf-8"), ensure_ascii=False, indent=2)
    print(json.dumps(report, ensure_ascii=False, indent=2), flush=True)


if __name__ == "__main__":
    main()
