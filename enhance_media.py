# -*- coding: utf-8 -*-
"""用 iptv-org/database + fanmingming/live 增强台标、tvg-id/tvg-name 与分类。

在 build_iptv.py 生成基础 m3u8 后运行；会原地重写 FINAL 并输出增强清单。
"""
import os
import re
import csv
import json
import gzip
import time
import urllib.parse
import urllib.request
from collections import defaultdict
from concurrent.futures import ThreadPoolExecutor, as_completed

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
WORK = os.path.join(ROOT, "_整理工作")
DATA = os.path.join(WORK, "data")
FINAL = os.path.join(ROOT, "IPTV_华语英语_整理版.m3u8")
LOGO_BASE = ("https://raw.githubusercontent.com/wangyue0215-source/"
             "iptv-clean-cn-en/main/logos/")

CJK = re.compile(r"[\u4e00-\u9fff]")
ICON = {
    "央视": "🏮", "省级卫视": "⭐", "港澳台": "🌉", "华语新闻": "📰",
    "华语影视娱乐": "🎬", "华语地方频道": "🏙️", "英语新闻": "🌐",
    "英语影视娱乐": "🎞️", "英语生活纪实": "🧭", "英语音乐儿童": "🎵",
    "英语综合": "🌍", "国际频道": "🛰️",
}
LOGO_FILE = {
    "央视": "cctv.png", "省级卫视": "satellite.png", "港澳台": "greaterchina.png",
    "华语新闻": "news_zh.png", "华语影视娱乐": "movie_zh.png",
    "华语地方频道": "local_zh.png", "英语新闻": "news_en.png",
    "英语影视娱乐": "movie_en.png", "英语生活纪实": "lifestyle_en.png",
    "英语音乐儿童": "music_en.png", "英语综合": "general_en.png",
    "国际频道": "international.png",
}
ORDER = list(ICON.keys())
ALLOWED_COUNTRY = {"CN", "HK", "MO", "TW", "SG", "MY", "US", "GB", "CA",
                   "AU", "NZ", "IE"}
CACHE_PATH = os.path.join(WORK, "logo_test_cache.json")


def nkey(s):
    s = urllib.parse.unquote(s or "").lower()
    s = re.sub(r"[（(].*?[)）]|\[.*?\]", "", s)
    return re.sub(r"[^a-z0-9\u4e00-\u9fff]+", "", s)


def load_iptvorg():
    channels = list(csv.DictReader(open(os.path.join(DATA, "channels.csv"), encoding="utf-8-sig")))
    rows = list(csv.DictReader(open(os.path.join(DATA, "logos.csv"), encoding="utf-8-sig")))
    logos = defaultdict(list)
    for r in rows:
        if r.get("in_use", "").upper() == "TRUE" and r.get("url"):
            try:
                w = int(r.get("width") or 0)
            except Exception:
                w = 0
            logos[r["channel"]].append((w, r["url"]))
    best_logo = {k: max(v)[1] for k, v in logos.items()}
    idx = defaultdict(list)
    for r in channels:
        for raw in [r.get("name", "")] + (r.get("alt_names") or "").split("|"):
            if raw:
                idx[nkey(raw)].append(r)
    return idx, best_logo


def fanmingming_variants(name):
    out = []
    m = re.search(r"CCTV\s*-?\s*(\d+[A-Za-z+]*)", name, re.I)
    if m:
        out.append("CCTV" + m.group(1).upper())
    flat = re.sub(r"\s+", "", name)
    flat = re.sub(r"^[^\u4e00-\u9fffA-Za-z0-9]+", "", flat)
    if flat:
        out.append(flat)
    if flat.endswith("频道"):
        out.append(flat[:-2])
    seen = set()
    return [u for u in out if not (u in seen or seen.add(u))]


def probe_logo(url):
    try:
        req = urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0"})
        with urllib.request.urlopen(req, timeout=6) as r:
            if getattr(r, "status", 200) != 200:
                return False
            ctype = r.headers.get("Content-Type", "")
            data = r.read(32)
            return bool(data) and ("image" in ctype or data[:1] in (b"\x89", b"P", b"G"))
    except Exception:
        return False


def parse_final():
    lines = open(FINAL, encoding="utf-8").read().splitlines()
    entries = []
    for i, line in enumerate(lines):
        if not line.startswith("#EXTINF:"):
            continue
        m = re.match(r'#EXTINF:(-?\d+)\s*(.*?),(.*)$', line)
        if not m:
            continue
        attrs = dict(re.findall(r'([\w-]+)="([^"]*)"', m.group(2)))
        # URL 在若干注释行之后
        j = i + 1
        while j < len(lines) and lines[j].startswith("#"):
            j += 1
        if j < len(lines):
            grp = i + 1 if i + 1 < len(lines) and lines[i + 1].startswith("#EXTGRP:") else None
            entries.append({"i": i, "j": j, "grp": grp, "attrs": attrs, "name": m.group(3)})
    return lines, entries


CATEGORY_CN = {
    "华语地方及其他": "华语地方频道",
    "General": "英语综合", "Entertainment": "英语影视娱乐", "Undefined": "英语综合",
    "Series": "英语影视娱乐", "Business": "英语新闻", "Cooking": "英语生活纪实",
    "Travel": "英语生活纪实", "News": "英语新闻", "Music": "英语音乐儿童",
    "Movie": "英语影视娱乐", "Kids": "英语音乐儿童", "Sports": "英语新闻",
}
ZH_COUNTRIES = {"CN", "HK", "MO", "TW", "SG", "MY"}
ZH_REGIONS = {"中国", "内地", "大陆", "香港", "澳门", "台湾", "新加坡", "马来西亚"}
FOREIGN_REGIONS = {"乔丹", "约旦", "吉尔吉斯斯坦", "巴西", "摩尔多瓦共和国", "俄罗斯",
                   "日本", "韩国", "印度", "泰国", "越南", "德国", "法国", "西班牙",
                   "葡萄牙", "土耳其", "伊朗", "伊拉克", "叙利亚", "哈萨克斯坦",
                   "白俄罗斯", "塞尔维亚", "克罗地亚", "罗马尼亚", "匈牙利", "波兰",
                   "希腊", "意大利", "荷兰", "瑞典", "挪威", "芬兰", "丹麦", "捷克",
                   "斯洛伐克", "缅甸", "柬埔寨", "菲律宾", "印尼", "巴基斯坦"}
GLOBAL_TOKENS = ("CGTN", "CNA", "VOA", "NHK World", "KBS World", "Arirang",
                 "France 24", "Al Jazeera", "BBC World", "CNN", "DW", "TVBS Asia",
                 "Aniplus", "meWATCH", "Channel 8", "OAN", "新唐人", "国际",
                 "世界", "全球", "亚洲")


def refine_category(name, old, match):
    country = (match or {}).get("country", "")
    low = name.lower()
    base = CATEGORY_CN.get(old, old)
    prefix = re.match(r"^\[([^\]]+)\]", name)
    foreign_prefix = bool(prefix and prefix.group(1) not in ZH_REGIONS)
    if base in ("央视", "省级卫视", "港澳台", "华语新闻", "华语影视娱乐"):
        return ("国际频道", True) if foreign_prefix else (base, False)
    if foreign_prefix:
        return "国际频道", True
    if base == "华语地方频道":
        if any(k in name for k in GLOBAL_TOKENS) or any(k.lower() in low for k in GLOBAL_TOKENS):
            return "国际频道", True
        if CJK.search(name):
            if any(k in name for k in ("新闻", "资讯", "报道")):
                return "华语新闻", True
            if any(k in name for k in ("电影", "剧场", "综艺", "卡通", "少儿", "音乐", "纪录", "影视", "春晚")):
                return "华语影视娱乐", True
            return "华语地方频道", False
        if any(k in low for k in ("news", "cna", "bloomberg", "cnbc", "cgtn")):
            return "英语新闻", True
        if any(k in low for k in ("kids", "cartoon", "nick", "music")):
            return "英语音乐儿童", True
        if any(k in low for k in ("movie", "film", "tv", "entertain", "show", "series")):
            return "英语影视娱乐", True
        if any(k in low for k in ("life", "doc", "food", "travel", "history", "science", "health", "home", "garden")):
            return "英语生活纪实", True
        return "英语综合", True
    return base, False


def main():
    t0 = time.time()
    idx, best_logo = load_iptvorg()
    cache = {}
    if os.path.exists(CACHE_PATH):
        try:
            cache = json.load(open(CACHE_PATH, encoding="utf-8"))
        except Exception:
            cache = {}
    lines, entries = parse_final()
    all_urls = set()
    for e in entries:
        name = e["name"]
        cjk = bool(CJK.search(name))
        old_cat = re.sub(r"^[^\u4e00-\u9fffA-Za-z]+\s*", "", e["attrs"].get("group-title", ""))
        match = None
        candidate_logos = []
        if cjk:
            for v in fanmingming_variants(name)[:2]:
                candidate_logos.append(("fanmingming", "https://live.fanmingming.com/tv/"
                                        + urllib.parse.quote(v) + ".png"))
        else:
            key = nkey(name)
            cand = idx.get(key, [])
            if not cand:
                prefix = re.split(r"\s+", name)[0]
                cand = idx.get(nkey(prefix), [])
            if cand:
                cand.sort(key=lambda r: (r.get("country", "") in ALLOWED_COUNTRY,
                                         len(r.get("name", ""))), reverse=True)
                match = cand[0]
                cid = match.get("id", "")
                if cid in best_logo:
                    candidate_logos.append(("iptv-org", best_logo[cid]))
        e["candidates"] = candidate_logos
        e["match"] = match
        e["old_cat"] = old_cat
        all_urls.update(u for _, u in candidate_logos)

    todo = [u for u in all_urls if u not in cache]
    if todo:
        with ThreadPoolExecutor(max_workers=32) as pool:
            futures = {pool.submit(probe_logo, u): u for u in todo}
            for fut in as_completed(futures):
                u = futures[fut]
                try:
                    cache[u] = bool(fut.result())
                except Exception:
                    cache[u] = False
        print("台标候选检测 %d 条" % len(todo), flush=True)

    enriched = []
    for e in entries:
        name = e["name"]
        match = e["match"]
        old_logo = e["attrs"].get("tvg-logo", "")
        chosen_source, chosen_logo = "", old_logo
        for src, url in e["candidates"]:
            if cache.get(url):
                chosen_source, chosen_logo = src, url
                break
        new_cat, changed = refine_category(name, e["old_cat"], match)
        if not chosen_logo or chosen_logo.startswith(LOGO_BASE):
            chosen_logo = LOGO_BASE + LOGO_FILE.get(new_cat, "general_en.png")
            chosen_source = "category"
        cctv = re.search(r"CCTV-?(\d+)", name, re.I)
        if cctv:
            tvg_id = "CCTV" + cctv.group(1)
        elif match:
            tvg_id = match.get("id", "")
        else:
            tvg_id = re.sub(r"[^A-Za-z0-9\u4e00-\u9fff]+", "", name)
        e.update({"category": new_cat, "changed": changed, "logo": chosen_logo,
                  "logo_source": chosen_source, "tvg_id": tvg_id,
                  "tvg_name": match.get("name", name) if match else name,
                  "match_country": match.get("country", "") if match else "",
                  "match_id": match.get("id", "") if match else ""})
        enriched.append(e)

    json.dump(cache, open(CACHE_PATH, "w", encoding="utf-8"), ensure_ascii=False)
    # 重写文件行
    counts = defaultdict(int)
    for e in enriched:
        counts[e["category"]] += 1
    out = list(lines)
    for e in enriched:
        cat = e["category"]
        group = ICON[cat] + " " + cat
        out[e["i"]] = ('#EXTINF:-1 tvg-id="%s" tvg-name="%s" tvg-logo="%s" group-title="%s",%s'
                       % (e["tvg_id"], e["tvg_name"], e["logo"], group, e["name"]))
        if e.get("grp") is not None:
            out[e["grp"]] = "#EXTGRP:" + group
    open(FINAL, "w", encoding="utf-8", newline="\n").write("\n".join(out) + "\n")

    with open(os.path.join(WORK, "媒体增强清单.csv"), "w", newline="", encoding="utf-8-sig") as f:
        w = csv.writer(f)
        w.writerow(["频道名", "原分类", "新分类", "Logo来源", "Logo地址", "tvg-id", "tvg-name", "匹配国家"])
        for e in enriched:
            w.writerow([e["name"], "华语地方及其他" if e["changed"] else "", e["category"],
                        e["logo_source"], e["logo"], e["tvg_id"], e["tvg_name"], e["match_country"]])
    summary = {
        "频道数": len(enriched),
        "重分类数": sum(1 for e in enriched if e["changed"]),
        "fanmingming_logo": sum(1 for e in enriched if e["logo_source"] == "fanmingming"),
        "iptvorg_logo": sum(1 for e in enriched if e["logo_source"] == "iptv-org"),
        "category_logo": sum(1 for e in enriched if e["logo_source"] == "category"),
        "分类统计": dict(sorted(counts.items(), key=lambda x: ORDER.index(x[0]) if x[0] in ORDER else 99)),
        "耗时秒": round(time.time() - t0, 1),
    }
    json.dump(summary, open(os.path.join(WORK, "媒体增强汇总.json"), "w", encoding="utf-8"),
              ensure_ascii=False, indent=2)
    print(json.dumps(summary, ensure_ascii=False, indent=2), flush=True)


if __name__ == "__main__":
    main()
