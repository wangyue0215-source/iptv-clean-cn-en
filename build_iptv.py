# -*- coding: utf-8 -*-
"""IPTV 源盘点 / 去重 / 过滤 / 分类 / 连通性测试 / 生成电视端 m3u8。

用法：python build_iptv.py
产物写在本脚本所在目录及上级工作区根目录。
"""
import os
import re
import csv
import json
import time
import unicodedata
import urllib.parse
import urllib.request
from collections import defaultdict, Counter
from concurrent.futures import ThreadPoolExecutor, as_completed

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
WORK = os.path.join(ROOT, "_整理工作")
FINAL = os.path.join(ROOT, "IPTV_华语英语_整理版.m3u8")
EXTS = (".m3u8", ".m3u", ".txt")

CJK = re.compile(r"[\u4e00-\u9fff]")
EXTINF_RE = re.compile(r"^#EXTINF:(-?\d+)\s*(.*?),(.*)$")
ATTR_RE = re.compile(r'([\w-]+)="([^"]*)"')

ADULT_RE = re.compile(
    r"成人|色情|艳|熟女|偷拍|成人台|porn|xxx|18\+|adult|erotic|sex|swinger|fetish", re.I)
SPORT_RE = re.compile(
    r"体育|足球|篮球|排球|网球|高尔夫|赛车|台球|斯诺克|乒乓|羽球|棋牌|钓鱼|赛马|奥运|健身|"
    r"中超|英超|西甲|意甲|德甲|欧冠|世界杯|\bSports?\b|"
    r"NBA|NFL|MLB|F1|ESPN|Eurosport|beIN\s*Sports|Fox\s*Sports|Sky\s*Sports|Star\s*Sports|"
    r"Gol\s*TV|CCTV-?5|体育竞技|体育直播", re.I)
RELIGION_RE = re.compile(
    r"宗教|佛教|佛学|佛陀|佛法|佛经|佛寺|佛堂|佛光|念佛|拜佛|佛像|禅宗|禅修|坐禅|禅寺|"
    r"菩萨|罗汉|僧伽|尼姑|慈济|证严|法鼓|寺院|寺庙|"
    r"道教|道家|道观|道士|"
    r"基督|天主|福音|圣经|耶稣|耶和华|教会|教堂|牧师|神父|修女|布道|讲道|讲经|诵经|"
    r"祷告|祈祷|弥撒|礼拜|敬拜|灵修|宣教|传道|圣母|圣灵|圣餐|圣诗|圣歌|圣殿|"
    r"清真|伊斯兰|穆斯林|回教|古兰经|真主|穆罕默德|锡安|"
    r"\bChristian\w*\b|\bGospel\w*\b|\bCatholic\b|\bChurch(?:es)?\b|\bBible\b|"
    r"Jesus|\bChrist\b|\bBuddh\w*\b|\bIslam\w*\b|\bMuslim\w*\b|"
    r"\bQuran\b|\bKoran\b|\bFaith\b|\bGod\b|\bLord\b|\bHoly\b|"
    r"\bBaptist\w*\b|\bMethodist\w*\b|\bPresbyterian\w*\b|\bAdventist\w*\b|"
    r"\bJehovah\b|\bOrthodox\w*\b|\bHindu\w*\b|\bKrishna\b|\bJewish\b|\bJudaism\b|"
    r"\bRabbi\b|\bTemple\b|\bMosque\b|\bHalal\b|\bSharia\b|\bSermon\b|"
    r"\bWorship\b|\bEvangelical\b|\bVatican\b|\bPope\b|\bParish\b|"
    r"\bMissionary\b|\bSalvation\b|\bMessiah\b|\bTrinity\b|"
    r"\bLLBN\b|\bBlessing\s+Nations\b|\bHis\s+Light\b|\bHis\s+Word\b|"
    r"\bYesu\b|\bBhakti\b|\bSatsang\b", re.I)
BEAUTIFUL_RE = re.compile(r"^\s*Beautiful\s+Life\s+TV\s*$", re.I)
INDIA_NAME_RE = re.compile(
    r"\b(?:Aaryaa|Aastha|ABP|Amrita|Anand|Arputhar|B4U|Bangla|Bhojpuri|Bharat|"
    r"Chardikla|CTVN|Dheeran|Enterr\s*10|Fateh|Global\s+Punjab|Janam|Kalaignar|"
    r"Kalika|Kannur|Kolkata|Madhimugam|Mazhavil|Nandighosha|Republic\s+Bangla|"
    r"Sada\s+TV|Sana\s+TV|Sansad|Sanskar|Satsang|Shalom|Shubh|Sonic|Subin|Suriya|"
    r"Taaza|Tabbar|UTV|Village\s+TV|WION|ZB\s+Bhakti|Zee)\b", re.I)
UNSMOOTH_BLOCK_PATH = os.path.join(WORK, "data", "unsmooth_urls.txt")
SMOOTH_RANK_CACHE = os.path.join(WORK, "smooth_rank_cache.json")
MUSLIM_BLOCK_PATH = os.path.join(WORK, "data", "muslim_country_blocklist.txt")
MUSLIM_NAME_RE = re.compile(
    r"\b(?:Al[- ]?Jazeera|Al[- ]?Arabiya|Qatar|Dubai|Emirates|Saudi|Arab(?:ia|ian)?|"
    r"Iran(?:ian)?|Turk(?:ish)?|Turkey|Anadolu|TRT|Pakistan|Bangladesh|Egypt|"
    r"Morocco|Algeria|Tunisia|Libya|Jordan|Kuwait|Bahrain|Oman|Yemen|Lebanon|"
    r"Syria|Afghanistan|Kazakhstan|Turkmen|Türkmen|Indonesia|Nusantara|Madani|"
    r"Muslim|Islam|Quran|Koran|Halal)\b", re.I)
MUSLIM_NAME_BLOCK = set()
MUSLIM_ID_BLOCK = set()
TARGET_RE = re.compile(r"CCTV\s*第一剧场", re.I)
RADIO_RE = re.compile(
    r"FM\b|\bAM\b|收音机|收音|电台|网络广播|广播频率|"
    r"Radio(?!\s*(?:Television|TV|Broadcast))", re.I)
UA_JUNK_RE = re.compile(
    r"like\s+Gecko|Chrome/\d|Safari/\d|Mozilla/\d|CrKey/|User-Agent", re.I)
LOW_RE = re.compile(
    r"480p|576p|360p|240p|144p|标清|流畅|普清|低清|\bSD\b|\blow\b|lowlow|"
    r"/400/|/800/|/1200/|400\.m3u8|800\.m3u8|1200\.m3u8|576\.m3u8", re.I)
NOT24_RE = re.compile(r"Not\s*24/7|可能停播|测试频道", re.I)
JUNK_RE = re.compile(
    r"^(?:akamaized|akamaihd|amagi|cloudfront|streamlock|streamingfast|mediadesk|my ?stream|"
    r"unknown|undefined|null|none|com|net|org|live\d*|mono|legacyhls|ram|like gecko|chrome|"
    r"\d+|\W+|[a-z]\b)(?:\s+[a-z0-9\[\]]{1,3})*$", re.I)
FOREIGN_RE = re.compile(
    r"Arabic|French|Deutsch|German|Spanish|Latino|Hispano|Portuguese|Brazil|Russia|Mir|"
    r"Cyprus|Balkan|Kerala|India|Indian|NDTV|Mathrubhumi|Pratidin|Turkey|Turkish|Thai|"
    r"Vietnam|Indonesia|Japan|Korea|Persian|Iran|Hebrew|Greek|Romanian|Hungarian|Polish|"
    r"Ukraine|Serbia|Croatia|Czech|Slovak|Sweden|Norway|Finland|Denmark|Netherlands|"
    r"Italian|France 24 (Arabic|French)|DW (Arabic|Deutsch)|Al Araby|"
    r"Pashto|Arabiya|Arabia|Bulgaria|Turkmenistan|Urdu|Bengali|Tamil|Telugu|Kannada|"
    r"Marathi|Punjabi|Sinhala|Nepali|Burmese|Khmer|Lao|Farsi|Greek|Hungarian|Russian|"
    r"Swedish|Norwegian|Finnish|Danish|Dutch|Polish|Romanian|Serbian|Croatian|Czech|"
    r"Slovak|Turkish|Mundial|Deportes|Frecuencia|Bulgary|Adria|\bSub\b", re.I)
ZH_FOREIGN_RE = re.compile(
    r"土库曼斯坦|俄罗斯|乌克兰|印度|阿拉伯|韩国|日本|泰国|越南|德国|法国|西班牙|葡萄牙|"
    r"土耳其|伊朗|伊拉克|叙利亚|哈萨克斯坦|白俄罗斯|塞尔维亚|克罗地亚|罗马尼亚|匈牙利|"
    r"波兰|希腊|意大利|荷兰|瑞典|挪威|芬兰|丹麦|捷克|斯洛伐克|缅甸|柬埔寨")
ZH_OK_RE = re.compile(r"卫视|电视台|新闻|资讯|综合|频道|剧场|综艺|电影|少儿|音乐|央视|CCTV|"
                      r"华语|中文|国语|粤语|香港|澳门|台湾|戏曲|纪录|生活|经济|财经|科技")

# 仅保留可确认的英语频道，并给出中文译名
ENGLISH_MAP = [
    (r"^BBC(?:\s|$)", "英国广播公司"),
    (r"^CNN(?:\s|$)", "有线电视新闻网"),
    (r"^CNBC(?:\s|$)", "消费者新闻与商业频道"),
    (r"^Bloomberg(?:\s|$)", "彭博社"),
    (r"^Reuters(?:\s|$)", "路透社"),
    (r"^Sky\s+News", "天空新闻"),
    (r"^Newsmax\s+TV", "新闻极限电视台"),
    (r"^Euronews", "欧洲新闻台"),
    (r"^Al\s+Jazeera\s+English", "半岛电视台英语频道"),
    (r"^DW(?:\s+English|\s*$)", "德国之声英语频道"),
    (r"^France\s+24(?:\s+English|\s*$)", "法国24英语频道"),
    (r"^NHK\s+World(?:\s+Japan|\s*$)", "日本放送协会世界频道"),
    (r"^CNA(?:\s|$)|Channel\s+NewsAsia", "亚洲新闻台"),
    (r"^TVB\s+News", "电视广播有限公司新闻台"),
    (r"^ABC(?:\s|\()", "美国广播公司"),
    (r"^NBC(?:\s|\()", "全国广播公司"),
    (r"^CBS(?:\s|\()", "哥伦比亚广播公司"),
    (r"^PBS(?:\s|\()", "公共广播公司"),
    (r"^Fox(?:\s|\()", "福克斯"),
    (r"^MTV(?:\s|\()", "音乐电视网"),
    (r"^VH1(?:\s|\()", "VH1音乐频道"),
    (r"^HBO(?:\s|\()", "家庭影院频道"),
    (r"^Showtime(?:\s|\()", "showtime影视台"),
    (r"^Starz(?:\s|\()", "Starz影视台"),
    (r"^Cinemax(?:\s|\()", "电影频道"),
    (r"^Discovery(?:\s|\()", "探索频道"),
    (r"^NATGEO|^National\s+Geographic", "国家地理频道"),
    (r"^History(?:\s|\()", "历史频道"),
    (r"^A&E(?:\s|\()", "美国娱乐与艺术频道"),
    (r"^Bravo(?:\s|\()", "Bravo娱乐频道"),
    (r"^USA\s+Network", "美国电视网"),
    (r"^TNT(?:\s|\()", "特纳电视网"),
    (r"^TBS(?:\s|\()", "特纳广播系统频道"),
    (r"^AMC(?:\s|\()", "AMC影视频道"),
    (r"^FX(?:X)?(?:\s|\()", "FX影视频道"),
    (r"^SYFY|^Sci\s*Fi", "科幻频道"),
    (r"^Freeform(?:\s|\()", "自由形态频道"),
    (r"^Hallmark(?:\s|\()", "霍尔马克频道"),
    (r"^Lifetime(?:\s|\()", "人生频道"),
    (r"^E!(?:\s|\()", "E!娱乐频道"),
    (r"^Nickelodeon|^Nick\s+Jr\.", "尼克频道"),
    (r"^Cartoon\s+Network", "卡通频道"),
    (r"^Disney(?:\s|\()", "迪士尼频道"),
    (r"^Baby\s*TV|BABYTV", "婴幼儿电视台"),
    (r"^Boomerang", "回旋镖卡通频道"),
    (r"^CBBC|^CBeebies", "英国广播公司儿童频道"),
    (r"^Travel\s+Adventure", "旅行探险频道"),
    (r"^Food\s+Network", "美食频道"),
    (r"^TLC(?:\s|\()", "TLC生活频道"),
    (r"^HGTV", "家居与庭院频道"),
    (r"^Animal\s+Planet", "动物星球频道"),
    (r"^Science\s+Channel", "科学频道"),
    (r"^AXN(?:\s|\()", "AXN动作频道"),
    (r"^Retro\s+Music\s+Television", "复古音乐电视"),
    (r"^30A\s+Music", "30A音乐频道"),
    (r"^Music\s+Top", "巅峰音乐频道"),
    (r"^Qmusic", "Q音乐频道"),
    (r"^AXS\s*TV", "AXS电视网"),
    (r"^BRAVO", "Bravo娱乐频道"),
    (r"^FREEFORM", "自由形态频道"),
    (r"^RMC\s*D[ée]couverte", "RMC探索频道"),
    (r"^SONY\s+SCI\s*FI", "索尼科幻频道"),
    (r"^TVB", "电视广播有限公司频道"),
    (r"^Eagle\s+News", "鹰新闻频道"),
    (r"^Crypto\s*TV|Bloomberg\s*TV", "财经电视"),
]
ENGLISH_MAP = [(re.compile(p, re.I), t) for p, t in ENGLISH_MAP]

CATEGORY_ORDER = ["央视", "省级卫视", "港澳台", "华语新闻", "华语影视娱乐",
                  "华语地方及其他", "英语新闻", "英语影视娱乐", "英语综合"]
CATEGORY_ICON = {
    "央视": "🏮", "省级卫视": "⭐", "港澳台": "🌉", "华语新闻": "📰",
    "华语影视娱乐": "🎬", "华语地方及其他": "🏙️", "英语新闻": "🌐",
    "英语影视娱乐": "🎞️", "英语综合": "🌍",
}
CATEGORY_LOGO_FILE = {
    "央视": "cctv.png", "省级卫视": "satellite.png", "港澳台": "greaterchina.png",
    "华语新闻": "news_zh.png", "华语影视娱乐": "movie_zh.png", "华语地方及其他": "local_zh.png",
    "英语新闻": "news_en.png", "英语影视娱乐": "movie_en.png", "英语综合": "general_en.png",
}
CATEGORY_LOGO_BASE = ("https://raw.githubusercontent.com/wangyue0215-source/"
                      "iptv-clean-cn-en/main/logos/")
# 实测可用（2026-12-02），按覆盖优先级排列；失效的 51zmt:1218 / epg.pw 已剔除
EPG_SOURCES = [
    "http://epg.51zmt.top:8000/e.xml",
    "https://epg.112114.xyz/pp.xml",
    "https://live.fanmingming.com/e.xml",
    "https://free-epg.de/api/epg/cn.xml.gz",
    "https://free-epg.de/api/epg/hk.xml.gz",
    "https://free-epg.de/api/epg/tw.xml.gz",
    "https://free-epg.de/api/epg/sg.xml.gz",
    "https://free-epg.de/api/epg/gb.xml.gz",
    "https://free-epg.de/api/epg/ca.xml.gz",
    "https://free-epg.de/api/epg/au.xml.gz",
    "https://epg.kanya.io/us/guide.xml.gz",
    "https://broadcastatlas.com/guide.xml.gz",
]
NAME_FREQ = Counter()
MOJI_SET = set()
SCRIPT_RE = re.compile(r"[\uac00-\ud7af\u3040-\u30ff\u0370-\u03ff\u0400-\u04ff\u0e00-\u0e7f\u0600-\u06ff]")
GARBLE_RE = re.compile(r"(?:CNR|CRI)\s+[\u4e00-\u9fff]{4,}", re.I)


def safe_name(name):
    name = unicodedata.normalize("NFKC", name).strip()
    name = re.sub(r"[（(](?:\d{3,4}p|Not\s*24/7|Geo-blocked)[)）]", "", name, flags=re.I)
    name = re.sub(r"\[(?:Not\s*24/7|Geo-blocked)\]", "", name, flags=re.I)
    name = re.sub(r"\|\s*Source\s*\d+", "", name, flags=re.I)
    return re.sub(r"\s+", " ", name).strip()


def score_cjk(s):
    chars = [c for c in s if "\u4e00" <= c <= "\u9fff"]
    if not chars:
        return 0.0
    return sum(__import__("math").log(NAME_FREQ.get(c, 0) + 1) for c in chars) / len(chars)


def fix_mojibake(s):
    """UTF-8 被按 GBK/GB18030 解读造成的乱码，按常用字评分择优还原。"""
    cur = s
    for _ in range(3):
        best = cur
        base = score_cjk(cur)
        for enc in ("gb18030", "gbk"):
            try:
                trial = cur.encode(enc).decode("utf-8")
            except Exception:
                continue
            if trial != cur and score_cjk(trial) > base + 0.25:
                base = score_cjk(trial)
                best = trial
        if best == cur:
            break
        cur = best
    return cur


def clean_display(name):
    """去掉待分类、独立 + 号，统一 CCTV 编号样式。"""
    name = re.sub(r"^[^\u4e00-\u9fffA-Za-z0-9]*待分类\s*", "", name.strip())
    name = re.sub(r"(^|\s)\+\s*", " ", name)
    name = re.sub(r"CCTV\s*-?\s*(\d+)", r"CCTV-\1", name, flags=re.I)
    name = re.sub(r"\s*-\s*(?=[A-Za-z\u4e00-\u9fff])", "-", name)
    return re.sub(r"\s+", " ", name).strip()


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


def natural_key(s):
    return tuple(int(p) if p.isdigit() else p.lower() for p in re.split(r"(\d+)", s))


def norm_name(name):
    n = safe_name(name).lower()
    n = re.sub(r"[（(].*?[)）]|\[.*?\]", "", n)
    n = re.sub(r"[\s_\-—+·]+", "", n)
    n = re.sub(r"\d+$", "", n)
    return n


def norm_url(url):
    return re.sub(r"#.*$", "", url.strip()).lower().rstrip("/")


def parse_file(path):
    try:
        raw = open(path, "rb").read()
    except Exception:
        return [], []
    text = raw.decode("utf-8-sig", "ignore")
    lines = text.splitlines()
    tvg_urls = []
    for line in lines[:3]:
        m = re.search(r'x-tvg-url="([^"]+)"', line, re.I)
        if m:
            tvg_urls.extend([x.strip() for x in m.group(1).split(",") if x.strip()])
    entries, cur = [], None
    for line in lines:
        s = line.strip()
        if s.lower().startswith("#extinf:"):
            m = EXTINF_RE.match(s)
            if m:
                attrs = dict(ATTR_RE.findall(m.group(2)))
                cur = {"name": safe_name(m.group(3)), "attrs": attrs,
                       "duration": m.group(1), "extra": []}
        elif cur is not None and (s.startswith("#") or not s):
            cur["extra"].append(s)
        elif cur is not None:
            cur["url"] = s
            entries.append(cur)
            cur = None
    return tvg_urls, entries


def english_translation(name):
    for pat, zh in ENGLISH_MAP:
        if pat.search(name):
            return zh
    return None


def effective_name(name):
    """“中文前缀 + 英文频道名”按英文频道处理，返回（原名，译名，是否英文）。"""
    parts = re.split(r"\s*\+\s*", name)
    if len(parts) > 1:
        suffix = parts[-1].strip()
        if not CJK.search(suffix) and re.fullmatch(r"[\x20-\x7e]+", suffix):
            trans = english_translation(suffix)
            if trans:
                return suffix, trans, True
    is_cjk = bool(CJK.search(name))
    return name, (None if is_cjk else english_translation(name)), not is_cjk


def classify(name, group, lang):
    g = group or ""
    if lang == "zh":
        if any(k in g for k in ("央视", "中央", "CCTV")) or re.search(r"CCTV|央视", name, re.I):
            return "央视"
        if "卫视" in name or "省级" in g:
            return "省级卫视"
        if any(k in g for k in ("港澳台", "香港", "澳门", "台湾")):
            return "港澳台"
        if "新闻" in name or "新闻" in g or re.search(r"News", g, re.I):
            return "华语新闻"
        if any(k in name + g for k in ("电影", "剧场", "综艺", "影视", "卡通", "少儿", "音乐", "春晚", "纪实")):
            return "华语影视娱乐"
        return "华语地方及其他"
    if any(k in name for k in ("Kids", "Cartoon", "Nickelodeon", "Music", "Movie", "Film",
                               "Food", "Comedy", "Home", "Garden", "Top Gear", "Discovery",
                               "History", "Geographic", "Disney", "J2", "TVBS")):
        return "英语影视娱乐"
    if any(k in name + g for k in ("News", "新闻", "资讯", "CNBC", "Bloomberg", "CNA", "DW")):
        return "英语新闻"
    return "英语综合"


def url_score(u):
    s = 0
    if u.lower().startswith("https://"):
        s += 4
    if re.search(r"1080|2160|4k", u, re.I):
        s += 3
    elif re.search(r"720", u, re.I):
        s += 2
    if "udp://" in u.lower() or "rtmp://" in u.lower():
        s -= 5
    return s


def clarity_score(u):
    blob = u.lower()
    if re.search(r"2160|4k|uhd", blob):
        return 4
    if re.search(r"1080|fullhd|fhd", blob):
        return 3
    if re.search(r"720", blob):
        return 2
    if re.search(r"576|480", blob):
        return 1
    return 0


def alias_rank(u, cache):
    r = cache.get(norm_url(u), {})
    ok = 1 if r.get("判定") == "流畅" else 0
    speed = float(r.get("速率Mbps") or 0)
    return (ok, round(speed, 3), clarity_score(u),
            1 if u.lower().startswith("https://") else 0, url_score(u))


def is_india_entry(entry):
    name = entry["name"]
    tid = entry["attrs"].get("tvg-id", "")
    tname = entry["attrs"].get("tvg-name", "")
    u = entry.get("url", "")
    host = urllib.parse.urlparse(u).hostname or ""
    if re.search(r"\.in$", tid, re.I):
        return True
    if INDIA_NAME_RE.search(name) or INDIA_NAME_RE.search(tname):
        return True
    if (not CJK.search(name) and re.search(r"(^|\.)in$|\.co\.in$", host, re.I)
            and not re.search(r"\.[a-z]{2,3}$", tid, re.I)):
        return True
    return False


def filter_reason(entry):
    name = entry["name"]
    g = entry["attrs"].get("group-title", "")
    u = entry.get("url", "")
    blob = name + " " + g + " " + u
    if BEAUTIFUL_RE.search(name):
        return "指定删除：宗教频道"
    if is_india_entry(entry):
        return "印度频道"
    tid = entry["attrs"].get("tvg-id", "").lower()
    if (norm_name(name) in MUSLIM_NAME_BLOCK or tid in MUSLIM_ID_BLOCK
            or MUSLIM_NAME_RE.search(name) or MUSLIM_NAME_RE.search(tid)):
        return "穆斯林国家频道"
    if TARGET_RE.search(name):
        return "指定删除频道"
    if RADIO_RE.search(name):
        return "电台/收音机频道"
    if UA_JUNK_RE.search(name):
        return "无效频道名"
    if ADULT_RE.search(blob):
        return "成人内容"
    if SPORT_RE.search(blob):
        return "体育频道"
    religion_blob = re.sub(r"Corpus\s+Christi", " ", name + " " + g, flags=re.I)
    if RELIGION_RE.search(religion_blob):
        return "宗教频道"
    if LOW_RE.search(blob):
        return "低清晰度"
    if SCRIPT_RE.search(name) or SCRIPT_RE.search(g):
        return "非华语/英语"
    if (re.match(r"^(?:\+\s*)?(?:CNR|CRI)\b", name)
            and len([c for c in name if "\u4e00" <= c <= "\u9fff"]) >= 4
            and not any(k in name for k in ("中央", "经济", "音乐", "广播", "之声", "新闻",
                                          "综合", "交通", "文艺", "都市", "生活", "华夏", "乡村"))):
        return "乱码频道名"
    if sum(1 for c in name if c in MOJI_SET) >= 3 and not ZH_OK_RE.search(name):
        return "乱码频道名"
    if len([c for c in name if "\u4e00" <= c <= "\u9fff"]) >= 6 and score_cjk(name) < 0.95:
        return "乱码频道名"
    try:
        decoded = name.encode("gb18030").decode("utf-8")
        if decoded != name and not CJK.search(decoded) and SCRIPT_RE.search(decoded):
            return "乱码频道名"
    except Exception:
        pass
    if FOREIGN_RE.search(name + " " + g):
        return "非华语/英语"
    if not CJK.search(name) and not re.fullmatch(r"[\x20-\x7e]+", name):
        return "非华语/英语"
    if CJK.search(name):
        if JUNK_RE.match(name):
            return "无效频道名"
        parts = re.split(r"\s*\+\s*", name)
        if len(parts) > 1 and re.fullmatch(r"[\x20-\x7e]+", parts[-1].strip()):
            suffix = parts[-1].strip()
            if FOREIGN_RE.search(suffix):
                return "非华语/英语"
            if english_translation(suffix) is None:
                return "非华语/英语或无法译名"
        if ZH_FOREIGN_RE.search(name) and not ZH_OK_RE.search(name):
            return "非华语/英语"
        return ""
    if JUNK_RE.match(name) or len(name) < 3 or re.search(r"m3u8|http|gecko|/|\b[a-z]\b", name, re.I):
        return "无效频道名"
    if FOREIGN_RE.search(name + " " + g):
        return "非华语/英语"
    if english_translation(name) is None:
        return "非华语/英语或无法译名"
    return ""


def probe(url):
    if not re.match(r"^https?://", url, re.I):
        return False, "非HTTP协议，本机无法验证"
    host = re.sub(r"^(https?://[^/]+).*$", r"\1", url)
    req = urllib.request.Request(url, headers={
        "User-Agent": "Mozilla/5.0 (Linux; Android 11; K) AppleWebKit/537.36 Chrome/120.0 Mobile Safari/537.36",
        "Referer": host + "/",
        "Accept": "*/*",
    })
    try:
        with urllib.request.urlopen(req, timeout=5) as r:
            code = getattr(r, "status", 200)
            if code not in (200, 206):
                return False, "HTTP %s" % code
            data = r.read(64)
            if not data:
                return False, "空响应"
            return True, "HTTP %s" % code
    except Exception as e:
        return False, type(e).__name__ + ": " + str(e)[:80]


def main():
    t0 = time.time()
    global MUSLIM_NAME_BLOCK, MUSLIM_ID_BLOCK
    os.makedirs(WORK, exist_ok=True)
    if os.path.exists(MUSLIM_BLOCK_PATH):
        for line in open(MUSLIM_BLOCK_PATH, encoding="utf-8"):
            line = line.strip()
            if line.startswith("name:"):
                MUSLIM_NAME_BLOCK.add(line[5:])
            elif line.startswith("id:"):
                MUSLIM_ID_BLOCK.add(line[3:])
    source_rows, all_entries, tvg_urls = [], [], []
    for dp, dns, fns in os.walk(ROOT):
        dns[:] = [d for d in dns if d not in ("_整理工作", ".workbuddy-ai")]
        for fn in sorted(fns):
            if not fn.lower().endswith(EXTS):
                continue
            if os.path.abspath(os.path.join(dp, fn)) == os.path.abspath(FINAL):
                continue
            p = os.path.join(dp, fn)
            head = open(p, "rb").read(256).decode("utf-8-sig", "ignore").upper()
            if not (fn.lower().endswith((".m3u8", ".m3u")) or "#EXTM3U" in head):
                continue
            tvg, entries = parse_file(p)
            tvg_urls.extend(tvg)
            source_rows.append([os.path.relpath(p, ROOT), len(entries), os.path.getsize(p)])
            for e in entries:
                e["source"] = os.path.relpath(p, ROOT)
                all_entries.append(e)

    global NAME_FREQ, MOJI_SET
    NAME_FREQ = Counter(ch for e in all_entries for ch in e["name"] if "\u4e00" <= ch <= "\u9fff")
    garble_counter = Counter(ch for e in all_entries if GARBLE_RE.search(e["name"])
                             for ch in e["name"] if "\u4e00" <= ch <= "\u9fff")
    MOJI_SET = {ch for ch, n in garble_counter.items() if n >= 2 and NAME_FREQ[ch] <= 4}
    for e in all_entries:
        e["name"] = fix_mojibake(e["name"])

    with open(os.path.join(WORK, "源文件盘点.csv"), "w", newline="", encoding="utf-8-sig") as f:
        w = csv.writer(f)
        w.writerow(["源文件", "频道条目数", "文件字节数"])
        w.writerows(source_rows)

    # 同一地址视为重复：每个地址只保留一条最优记录
    by_url = defaultdict(list)
    for e in all_entries:
        if e.get("url"):
            by_url[norm_url(e["url"])].append(e)
    url_canon = {}
    for k, group in by_url.items():
        group.sort(key=lambda e: (bool(CJK.search(e["name"])), bool(e["attrs"].get("tvg-logo")),
                                  len(e["name"]), url_score(e.get("url", ""))), reverse=True)
        url_canon[k] = group[0]

    # 同一频道名视为重复：合并所有备用地址，最终只输出一条
    by_name = defaultdict(list)
    for e in all_entries:
        if e.get("url"):
            by_name[norm_name(effective_name(e["name"])[0])].append(e)

    candidates, deleted = [], []
    used_urls = set()
    ranked = []
    for key, group in by_name.items():
        group.sort(key=lambda e: (bool(CJK.search(e["name"])), bool(e["attrs"].get("tvg-logo")),
                                  url_score(e.get("url", "")), len(e["name"])), reverse=True)
        best = group[0]
        ranked.append(((bool(CJK.search(best["name"])), bool(best["attrs"].get("tvg-logo")),
                        url_score(best.get("url", ""))), key, group))
    ranked.sort(key=lambda x: x[0], reverse=True)
    for _, key, group in ranked:
        canonical = group[0]
        reason = filter_reason(canonical)
        if reason:
            for e in group:
                deleted.append([e["name"], e.get("url", ""), reason, e["source"]])
            continue
        all_aliases = []
        for e in group:
            u = norm_url(e.get("url", ""))
            if u and u not in all_aliases:
                all_aliases.append(u)
        all_aliases.sort(key=lambda u: (u == norm_url(canonical.get("url", "")), url_score(u)),
                         reverse=True)
        aliases = [u for u in all_aliases if u not in used_urls]
        if not aliases:
            for e in group:
                deleted.append([e["name"], e.get("url", ""), "播放地址重复合并", e["source"]])
            continue
        for u in aliases[:3]:
            used_urls.add(u)
        eff_name, translation, is_en = effective_name(canonical["name"])
        zh = not is_en
        display = clean_display(canonical["name"] if zh else "%s-%s" % (eff_name, translation))
        category = classify(eff_name, canonical["attrs"].get("group-title", ""),
                            "en" if is_en else "zh")
        cctv = re.search(r"CCTV-?(\d+)", display, re.I)
        if cctv:
            tvg_id = "CCTV" + cctv.group(1)
        else:
            tvg_id = re.sub(r"\s+", "_", clean_display(
                canonical["attrs"].get("tvg-id", canonical["name"])))
        candidates.append({
            "key": key, "name": clean_display(canonical["name"]), "display": display,
            "translation": translation, "lang": "zh" if zh else "en",
            "category": category, "tvg_id": tvg_id,
            "logo": canonical["attrs"].get("tvg-logo", ""),
            "group": canonical["attrs"].get("group-title", ""),
            "aliases": aliases[:3], "source": canonical["source"],
        })

    with open(os.path.join(WORK, "候选频道.json"), "w", encoding="utf-8") as f:
        json.dump(candidates, f, ensure_ascii=False, indent=1)

    # 先测试首选地址，失败再测试备用地址（每个频道最多 2 条）
    cache_path = os.path.join(WORK, "url_test_cache.json")
    url_result = {}
    if os.path.exists(cache_path):
        try:
            url_result = json.load(open(cache_path, encoding="utf-8"))
            url_result = {k: tuple(v) for k, v in url_result.items()}
        except Exception:
            url_result = {}
    blocked_urls = set()
    if os.path.exists(UNSMOOTH_BLOCK_PATH):
        blocked_urls = {x.strip().lower() for x in
                        open(UNSMOOTH_BLOCK_PATH, encoding="utf-8") if x.strip()}
    rank_cache = {}
    if os.path.exists(SMOOTH_RANK_CACHE):
        try:
            rank_cache = json.load(open(SMOOTH_RANK_CACHE, encoding="utf-8"))
        except Exception:
            rank_cache = {}
    for c in candidates:
        c["aliases"].sort(key=lambda u: alias_rank(u, rank_cache), reverse=True)
    todo = []
    for c in candidates:
        for u in c["aliases"][:2]:
            if norm_url(u) in blocked_urls:
                url_result[u] = (False, "流畅实测不流畅")
                continue
            if u not in url_result:
                todo.append(u)
    print("待测试地址 %d 条（新增），候选频道 %d 个" % (len(todo), len(candidates)), flush=True)
    done = 0
    with ThreadPoolExecutor(max_workers=64) as pool:
        futures = {pool.submit(probe, u): u for u in todo}
        for fut in as_completed(futures):
            u = futures[fut]
            try:
                url_result[u] = fut.result()
            except Exception as e:
                url_result[u] = (False, type(e).__name__)
            done += 1
            if done % 500 == 0:
                print("已测试 %d/%d" % (done, len(todo)), flush=True)
    with open(cache_path, "w", encoding="utf-8") as f:
        json.dump(url_result, f, ensure_ascii=False)

    kept, test_rows, test_deleted = [], [], []
    for c in candidates:
        chosen, status = "", ""
        for u in c["aliases"][:2]:
            ok, msg = url_result.get(u, (False, "未测试"))
            test_rows.append([c["name"], u, "可用" if ok else "不可用", msg])
            if ok:
                chosen, status = u, msg
                break
        if not chosen:
            test_deleted.append([c["name"], c["aliases"][0], "网络测试不可用", status])
            continue
        c["url"] = chosen
        c["test_status"] = status
        kept.append(c)

    # 最终安全网：再清一次残留乱码，避免别名合并绕过过滤
    kept = [c for c in kept if not (
        re.match(r"^(?:\+\s*)?(?:CNR|CRI)\b", c["display"])
        and len([ch for ch in c["display"] if "\u4e00" <= ch <= "\u9fff"]) >= 4
        and not any(k in c["display"] for k in ("中央", "经济", "音乐", "广播", "之声", "新闻",
                                               "综合", "交通", "文艺", "都市", "生活", "华夏", "乡村")))]

    # 最终重名加数字后缀；英文频道统一“原名-中文译名”
    used_display = Counter()
    renames = []
    for c in kept:
        if c["lang"] == "en" and c["translation"]:
            renames.append([c["name"], c["name"], c["display"], c["url"]])
        base = c["display"]
        used_display[base] += 1
        n = used_display[base]
        if n > 1:
            c["display"] = "%s %d" % (base, n)
            renames.append([c["name"], base, c["display"], c["url"]])

    def kept_sort_key(c):
        r = rank_cache.get(norm_url(c["url"]), {})
        return (CATEGORY_ORDER.index(c["category"]),
                natural_key(channel_key(c["display"], c["tvg_id"])),
                -float(r.get("速率Mbps") or 0), -clarity_score(c["url"]))
    kept.sort(key=kept_sort_key)

    epg = list(EPG_SOURCES)
    lines = ["#EXTM3U x-tvg-url=\"%s\"" % ",".join(epg)]
    for c in kept:
        group_label = CATEGORY_ICON[c["category"]] + " " + c["category"]
        logo = c["logo"] or (CATEGORY_LOGO_BASE + CATEGORY_LOGO_FILE[c["category"]])
        attrs = 'tvg-id="%s" tvg-logo="%s" group-title="%s"' % (
            c["tvg_id"].replace('"', ""), logo.replace('"', ""), group_label)
        lines.append("#EXTINF:-1 %s,%s" % (attrs, c["display"]))
        lines.append("#EXTGRP:%s" % group_label)
        lines.append(c["url"])
    with open(FINAL, "w", encoding="utf-8", newline="\n") as f:
        f.write("\n".join(lines) + "\n")

    def write_csv(name, header, rows):
        with open(os.path.join(WORK, name), "w", newline="", encoding="utf-8-sig") as f:
            w = csv.writer(f)
            w.writerow(header)
            w.writerows(rows)

    kept_keys = {c["key"] for c in kept}
    failed_keys = {c["key"] for c in candidates} - kept_keys
    selected = Counter((c["key"], norm_url(c["url"])) for c in kept)
    kept_urls = {norm_url(c["url"]) for c in kept}
    deleted_all = []
    for e in all_entries:
        key = norm_name(effective_name(e["name"])[0])
        u = norm_url(e.get("url", ""))
        pair = (key, u)
        if selected[pair] > 0:
            selected[pair] -= 1
            continue
        r = filter_reason(e)
        if not r:
            if u in kept_urls:
                r = "同播放地址重复合并"
            elif key in kept_keys:
                r = "未采用备用地址"
            elif key in failed_keys:
                r = "网络测试不可用"
            else:
                r = "同频道名重复合并"
        deleted_all.append([e["name"], e.get("url", ""), r, e["source"]])

    write_csv("删除清单.csv", ["频道名", "播放地址", "删除原因", "来源文件"], deleted_all)
    write_csv("重命名清单.csv", ["原频道名", "原显示名", "最终显示名", "播放地址"], renames)
    write_csv("测试明细.csv", ["频道名", "播放地址", "结果", "详情"], test_rows)
    write_csv("保留清单.csv", ["分类", "分组标题", "频道名", "最终显示名", "语言", "播放地址", "Logo", "测试结果"],
              [[c["category"], CATEGORY_ICON[c["category"]] + " " + c["category"],
                c["name"], c["display"], c["lang"], c["url"],
                c["logo"] or (CATEGORY_LOGO_BASE + CATEGORY_LOGO_FILE[c["category"]]),
                c["test_status"]] for c in kept])

    reason_counts = Counter(r[2] for r in deleted_all)
    summary = {
        "源文件数": len(source_rows),
        "原始条目": len(all_entries),
        "去重后候选": len(candidates),
        "测试通过": len(kept),
        "删除合计": len(deleted_all),
        "删除原因": dict(reason_counts),
        "重命名数": len(renames),
        "EPG源数": len(epg),
        "耗时秒": round(time.time() - t0, 1),
    }
    with open(os.path.join(WORK, "汇总.json"), "w", encoding="utf-8") as f:
        json.dump(summary, f, ensure_ascii=False, indent=2)
    print(json.dumps(summary, ensure_ascii=False, indent=2), flush=True)

    try:
        import enhance_media
        enhance_media.main()
    except Exception as exc:
        print("ENHANCE FAILED:", repr(exc), flush=True)


if __name__ == "__main__":
    main()
