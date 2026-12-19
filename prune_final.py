# -*- coding: utf-8 -*-
"""删除指定宗教频道、印度频道，并按本机实测清除不流畅频道。

用法：python prune_final.py
产物：原地更新 FINAL，输出流畅测试明细、不流畅地址黑名单与删除报告。
"""
import os
import re
import csv
import json
import time
import socket
import urllib.parse
import urllib.request
from concurrent.futures import ThreadPoolExecutor, as_completed

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
WORK = os.path.join(ROOT, "_整理工作")
FINAL = os.path.join(ROOT, "IPTV_华语英语_整理版.m3u8")
BACKUP = os.path.join(WORK, "backup_before_prune_20261219.m3u8")
BLOCK_OUT = os.path.join(WORK, "data", "unsmooth_urls.txt")
CACHE_PATH = os.path.join(WORK, "smooth_test_cache_20261219.json")
DETAIL_PATH = os.path.join(WORK, "流畅测试明细.csv")
DELETE_PATH = os.path.join(WORK, "本次删除清单.csv")
REPORT_PATH = os.path.join(WORK, "本次删除报告.json")
MEDIA_CSV = os.path.join(WORK, "媒体增强清单.csv")

EXTINF_RE = re.compile(r"^#EXTINF:(-?\d+)\s*(.*?),(.*)$")
ATTR_RE = re.compile(r'([\w-]+)="([^"]*)"')
CJK = re.compile(r"[\u4e00-\u9fff]")
BEAUTIFUL_RE = re.compile(r"^\s*Beautiful\s+Life\s+TV\s*$", re.I)
INDIA_NAME_RE = re.compile(
    r"\b(?:Aaryaa|Aastha|ABP|Amrita|Anand|Arputhar|B4U|Bangla|Bhojpuri|Bharat|"
    r"Chardikla|CTVN|Dheeran|Enterr\s*10|Fateh|Global\s+Punjab|Janam|Kalaignar|"
    r"Kalika|Kannur|Kolkata|Madhimugam|Mazhavil|Nandighosha|Republic\s+Bangla|"
    r"Sada\s+TV|Sana\s+TV|Sansad|Sanskar|Satsang|Shalom|Shubh|Sonic|Subin|Suriya|"
    r"Taaza|Tabbar|UTV|Village\s+TV|WION|ZB\s+Bhakti|Zee)\b", re.I)
RELIGION_ADD_RE = re.compile(
    r"\b(?:LLBN|Blessing\s+Nations|His\s+Light|His\s+Word|Yesu|Bhakti|Satsang)\b", re.I)
HEADERS = {
    "User-Agent": "Mozilla/5.0 (Linux; Android 11; K) AppleWebKit/537.36 Chrome/120.0 Mobile Safari/537.36",
    "Accept": "*/*",
}
TEST_SECONDS = 8.0
MAX_BYTES = 12 * 1024 * 1024
MIN_KBYTES = 16 * 1024
MIN_MBPS = 0.4
MAX_TTFB = 4.5
MAX_GAP = 2.5
WORKERS = 48


def norm_url(u):
    return re.sub(r"#.*$", "", (u or "").strip()).lower().rstrip("/")


def parse_final(path):
    lines = open(path, encoding="utf-8").read().splitlines()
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
        if j >= len(lines):
            continue
        entries.append({"i": i, "j": j, "attrs": attrs,
                        "name": m.group(3).strip(), "url": lines[j].strip()})
    return lines, entries


def load_country_map():
    result = {}
    if not os.path.exists(MEDIA_CSV):
        return result
    for row in csv.DictReader(open(MEDIA_CSV, encoding="utf-8-sig")):
        country = (row.get("匹配国家") or "").strip().upper()
        if country:
            result[(row.get("频道名", "").strip(), row.get("tvg-id", "").strip())] = country
            result[row.get("频道名", "").strip()] = country
    return result


def named_reason(e, country_map):
    name = e["name"]
    tid = e["attrs"].get("tvg-id", "")
    tname = e["attrs"].get("tvg-name", "")
    url = e["url"]
    host = urllib.parse.urlparse(url).hostname or ""
    if BEAUTIFUL_RE.search(name) or tid.lower() == "beautifullifetv.tw":
        return "指定删除：宗教频道"
    country = country_map.get((name, tid)) or country_map.get(name) or ""
    if country == "IN" or re.search(r"\.in$", tid, re.I):
        return "印度频道"
    if INDIA_NAME_RE.search(name) or INDIA_NAME_RE.search(tname):
        return "印度频道"
    if (not CJK.search(name) and re.search(r"(^|\.)in$|\.co\.in$", host, re.I)
            and not re.search(r"\.[a-z]{2,3}$", tid, re.I)):
        return "印度频道"
    if RELIGION_ADD_RE.search(name) or RELIGION_ADD_RE.search(tname):
        return "宗教频道"
    return ""


def fetch_text(url, timeout=6):
    req = urllib.request.Request(url, headers=HEADERS)
    with urllib.request.urlopen(req, timeout=timeout) as r:
        status = getattr(r, "status", 200)
        if status not in (200, 206):
            raise ValueError("HTTP %s" % status)
        return r.read(1024 * 1024).decode("utf-8", "ignore")


def clean_uri(s):
    return re.sub(r"[\x00-\x1f\x7f\u200b\ufeff]", "", (s or "").strip())


def resolve_one(url):
    text = fetch_text(url)
    lines = [clean_uri(x) for x in text.splitlines() if clean_uri(x)]
    variants = []
    for idx, line in enumerate(lines):
        if not line.startswith("#EXT-X-STREAM-INF"):
            continue
        m = re.search(r"BANDWIDTH=(\d+)", line, re.I)
        bw = int(m.group(1)) if m else 0
        for nxt in lines[idx + 1:]:
            if nxt and not nxt.startswith("#"):
                variants.append((bw, nxt))
                break
    if variants:
        variants.sort(key=lambda x: x[0], reverse=True)
        preferred = [v for v in variants if 1_000_000 <= v[0] <= 6_000_000]
        ordered = preferred + [v for v in variants if v not in preferred]
        return [urllib.parse.urljoin(url, u) for _, u in ordered[:3]]
    segments = [x for x in lines if x and not x.startswith("#")]
    if segments:
        return [urllib.parse.urljoin(url, u) for u in segments[-3:][::-1]]
    raise ValueError("HLS无媒体地址")


def resolve_stream(url):
    """递归解析 HLS 主清单/媒体清单，返回真实媒体分片候选。"""
    current = [url]
    seen = set()
    for _ in range(4):
        nxt, has_playlist = [], False
        for u in current:
            if re.search(r"\.m3u8(?:[?#]|$)", u, re.I):
                has_playlist = True
                if u in seen:
                    continue
                seen.add(u)
                try:
                    nxt.extend(resolve_one(u))
                except Exception:
                    continue
            else:
                nxt.append(u)
        if not has_playlist:
            break
        deduped = []
        for u in nxt:
            if u not in deduped:
                deduped.append(u)
        current = deduped[:6]
        if not current:
            break
    if not current:
        raise ValueError("HLS无媒体地址")
    return current[:3]


def probe_stream(url):
    """8 秒连续读取，返回首包、平均码率、最大读间隔。"""
    result = {"媒体地址": "", "首包秒": 0, "速率Mbps": 0, "字节": 0,
              "最大间隔秒": 0, "判定": "不流畅", "原因": ""}
    try:
        candidates = resolve_stream(url)
    except Exception as exc:
        result["原因"] = "清单解析失败: %s" % type(exc).__name__
        return result
    for media in candidates:
        req = urllib.request.Request(media, headers=dict(HEADERS, Referer=url))
        start = time.monotonic()
        try:
            with urllib.request.urlopen(req, timeout=6) as r:
                status = getattr(r, "status", 200)
                if status not in (200, 206):
                    result["原因"] = "HTTP %s" % status
                    continue
                first = r.read(16384)
                result["首包秒"] = round(time.monotonic() - start, 2)
                total = len(first)
                last = time.monotonic()
                max_gap = 0.0
                while time.monotonic() - start < TEST_SECONDS and total < MAX_BYTES:
                    chunk = r.read(8192)
                    now = time.monotonic()
                    max_gap = max(max_gap, now - last)
                    last = now
                    if not chunk:
                        break
                    total += len(chunk)
                elapsed = max(time.monotonic() - start, 0.01)
                mbps = total * 8 / elapsed / 1_000_000
                result.update({"媒体地址": media, "字节": total,
                               "速率Mbps": round(mbps, 3),
                               "最大间隔秒": round(max_gap, 2)})
                if result["首包秒"] > MAX_TTFB:
                    result["原因"] = "首帧慢"
                elif total < MIN_KBYTES:
                    result["原因"] = "无有效数据"
                elif mbps < MIN_MBPS:
                    result["原因"] = "码率不足"
                elif max_gap > MAX_GAP:
                    result["原因"] = "传输中断"
                else:
                    result["判定"] = "流畅"
                    result["原因"] = ""
                    return result
        except Exception as exc:
            result["原因"] = "%s: %s" % (type(exc).__name__, str(exc)[:70])
    return result


def write_lines(path, lines):
    with open(path, "w", encoding="utf-8", newline="\n") as f:
        f.write("\n".join(lines) + "\n")


def main():
    t0 = time.time()
    os.makedirs(WORK, exist_ok=True)
    os.makedirs(os.path.dirname(BLOCK_OUT), exist_ok=True)
    if not os.path.exists(BACKUP):
        with open(FINAL, "rb") as src, open(BACKUP, "wb") as dst:
            dst.write(src.read())

    lines, entries = parse_final(FINAL)
    country_map = load_country_map()
    named_deleted = []
    for e in entries:
        reason = named_reason(e, country_map)
        if reason:
            named_deleted.append([e["name"], e["url"], reason,
                                  e["attrs"].get("group-title", "")])
    removed_idx = {e["i"] for e in entries if named_reason(e, country_map)}
    stage1_lines = [line for i, line in enumerate(lines)
                    if i not in {j for e in entries if named_reason(e, country_map) for j in range(e["i"], e["j"] + 1)}]
    write_lines(FINAL, stage1_lines)
    print("指定与印度频道删除 %d 条，开始流畅测试" % len(named_deleted), flush=True)

    _, remain = parse_final(FINAL)
    urls = sorted({norm_url(e["url"]) for e in remain if re.match(r"^https?://", e["url"], re.I)})
    cache = {}
    if os.path.exists(CACHE_PATH):
        try:
            cache = json.load(open(CACHE_PATH, encoding="utf-8"))
        except Exception:
            cache = {}
    todo = [u for u in urls if u not in cache]
    print("待测试地址 %d 条，并发 %d" % (len(todo), WORKERS), flush=True)
    done = 0
    if todo:
        with ThreadPoolExecutor(max_workers=WORKERS) as pool:
            futures = {pool.submit(probe_stream, u): u for u in todo}
            for fut in as_completed(futures):
                u = futures[fut]
                try:
                    cache[u] = fut.result()
                except Exception as exc:
                    cache[u] = {"媒体地址": "", "首包秒": 0, "速率Mbps": 0, "字节": 0,
                                "最大间隔秒": 0, "判定": "不流畅", "原因": type(exc).__name__}
                done += 1
                if done % 200 == 0:
                    print("已测试 %d/%d" % (done, len(todo)), flush=True)
        json.dump(cache, open(CACHE_PATH, "w", encoding="utf-8"), ensure_ascii=False, indent=1)

    bad_urls = {u for u, r in cache.items() if r.get("判定") != "流畅"}
    with open(BLOCK_OUT, "w", encoding="utf-8", newline="\n") as f:
        f.write("\n".join(sorted(bad_urls)) + ("\n" if bad_urls else ""))

    lines2, entries2 = parse_final(FINAL)
    unsmooth_deleted = []
    drop = set()
    for e in entries2:
        r = cache.get(norm_url(e["url"]))
        if r and r.get("判定") != "流畅":
            drop.update(range(e["i"], e["j"] + 1))
            unsmooth_deleted.append([e["name"], e["url"], "不流畅", r.get("原因", ""),
                                     e["attrs"].get("group-title", "")])
    final_lines = [line for i, line in enumerate(lines2) if i not in drop]
    write_lines(FINAL, final_lines)

    with open(DETAIL_PATH, "w", newline="", encoding="utf-8-sig") as f:
        w = csv.writer(f)
        w.writerow(["频道名", "播放地址", "媒体地址", "首包秒", "速率Mbps", "8秒字节",
                    "最大读间隔秒", "判定", "原因"])
        for e in remain:
            r = cache.get(norm_url(e["url"]), {})
            w.writerow([e["name"], e["url"], r.get("媒体地址", ""), r.get("首包秒", ""),
                        r.get("速率Mbps", ""), r.get("字节", ""), r.get("最大间隔秒", ""),
                        r.get("判定", "未测试"), r.get("原因", "")])
    with open(DELETE_PATH, "w", newline="", encoding="utf-8-sig") as f:
        w = csv.writer(f)
        w.writerow(["频道名", "播放地址", "删除原因", "详情", "分组"])
        for r in named_deleted:
            w.writerow(r + [""])
        for r in unsmooth_deleted:
            w.writerow(r)

    report = {
        "删除前频道数": len(entries),
        "指定与宗教删除": len(named_deleted),
        "印度频道删除": sum(1 for r in named_deleted if r[2] == "印度频道"),
        "不流畅删除": len(unsmooth_deleted),
        "删除合计": len(named_deleted) + len(unsmooth_deleted),
        "最终频道数": len(entries) - len(named_deleted) - len(unsmooth_deleted),
        "流畅地址": sum(1 for r in cache.values() if r.get("判定") == "流畅"),
        "不流畅地址": len(bad_urls),
        "耗时秒": round(time.time() - t0, 1),
    }
    json.dump(report, open(REPORT_PATH, "w", encoding="utf-8"), ensure_ascii=False, indent=2)
    print(json.dumps(report, ensure_ascii=False, indent=2), flush=True)


if __name__ == "__main__":
    main()
