# -*- coding: utf-8 -*-
"""删除穆斯林国家频道，并生成本地永久过滤名单。"""
import os
import re
import csv
import json

BASE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
WORK = os.path.join(BASE, "_整理工作")
FINAL = os.path.join(BASE, "IPTV_华语英语_整理版.m3u8")
MEDIA_CSV = os.path.join(WORK, "媒体增强清单.csv")
BLOCK_OUT = os.path.join(WORK, "data", "muslim_country_blocklist.txt")
OUT_CSV = os.path.join(WORK, "穆斯林国家频道删除清单.csv")
REPORT = os.path.join(WORK, "穆斯林国家频道删除报告.json")

COUNTRIES = {"AE", "SA", "QA", "IR", "IQ", "TR", "PK", "BD", "EG", "MA", "DZ",
             "TN", "LY", "JO", "KW", "BH", "OM", "YE", "LB", "SY", "AF", "KZ",
             "UZ", "TM", "ID"}
NAME_RE = re.compile(
    r"\b(?:Al[- ]?Jazeera|Al[- ]?Arabiya|Qatar|Dubai|Emirates|Saudi|Arab(?:ia|ian)?|"
    r"Iran(?:ian)?|Turk(?:ish)?|Turkey|Anadolu|TRT|Pakistan|Bangladesh|Egypt|"
    r"Morocco|Algeria|Tunisia|Libya|Jordan|Kuwait|Bahrain|Oman|Yemen|Lebanon|"
    r"Syria|Afghanistan|Kazakhstan|Turkmen|Türkmen|Indonesia|Nusantara|Madani|"
    r"Muslim|Islam|Quran|Koran|Halal)\b", re.I)
US_HINT_RE = re.compile(
    r"\b(?:TX|CA|NY|FL|US|USA|San Antonio|New York|Los Angeles|Chicago|Houston|Dallas)\b", re.I)
EXTINF_RE = re.compile(r"^#EXTINF:(-?\d+)\s*(.*?),(.*)$")
ATTR_RE = re.compile(r'([\w-]+)="([^"]*)"')


def parse_final():
    lines = open(FINAL, encoding="utf-8").read().splitlines()
    entries = []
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
            entries.append({"i": i, "j": j, "name": m.group(3).strip(),
                            "attrs": attrs, "url": lines[j].strip()})
    return lines, entries


def country_map():
    out = {}
    for r in csv.DictReader(open(MEDIA_CSV, encoding="utf-8-sig")):
        c = (r.get("匹配国家") or "").strip().upper()
        if not c:
            continue
        out[(r.get("频道名", "").strip(), r.get("tvg-id", "").strip())] = c
        out[r.get("频道名", "").strip()] = c
    return out


def norm_name(s):
    return re.sub(r"[^a-z0-9\u4e00-\u9fff]+", "", (s or "").lower())


def reason(e, cmap):
    name, tid, url = e["name"], e["attrs"].get("tvg-id", ""), e["url"]
    country = cmap.get((name, tid)) or cmap.get(name) or ""
    if country in COUNTRIES and not (US_HINT_RE.search(name)
                                     or re.search(r"\.(us|ca|uk|au|nz)$", tid, re.I)):
        return "穆斯林国家频道(%s)" % country
    if (re.search(r"\.(" + "|".join(c.lower() for c in COUNTRIES) + r")$", tid, re.I)
            and not US_HINT_RE.search(name)):
        return "穆斯林国家频道(tvg-id)"
    if NAME_RE.search(name) or NAME_RE.search(tid) or NAME_RE.search(url):
        return "穆斯林国家频道(名称/地址)"
    return ""


def main():
    lines, entries = parse_final()
    cmap = country_map()
    removed, drop = [], set()
    for e in entries:
        r = reason(e, cmap)
        if r:
            drop.update(range(e["i"], e["j"] + 1))
            removed.append([e["name"], tid_or(e), r, e["url"],
                            e["attrs"].get("group-title", "")])
    out_lines = [line for i, line in enumerate(lines) if i not in drop]
    open(FINAL, "w", encoding="utf-8", newline="\n").write("\n".join(out_lines) + "\n")
    with open(BLOCK_OUT, "w", encoding="utf-8", newline="\n") as f:
        names = sorted({norm_name(r[0]) for r in removed if norm_name(r[0])})
        tids = sorted({r[1].lower() for r in removed if r[1]})
        f.write("\n".join(["name:" + x for x in names] + ["id:" + x for x in tids]) + "\n")
    with open(OUT_CSV, "w", newline="", encoding="utf-8-sig") as f:
        w = csv.writer(f)
        w.writerow(["频道名", "tvg-id", "删除原因", "播放地址", "分组"])
        w.writerows(removed)
    report = {"删除前频道数": len(entries), "删除频道数": len(removed),
              "删除后频道数": len(entries) - len(removed)}
    json.dump(report, open(REPORT, "w", encoding="utf-8"), ensure_ascii=False, indent=2)
    print(json.dumps(report, ensure_ascii=False, indent=2), flush=True)


def tid_or(e):
    return e["attrs"].get("tvg-id", "")


if __name__ == "__main__":
    main()
