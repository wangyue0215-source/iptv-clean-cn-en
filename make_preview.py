# -*- coding: utf-8 -*-
"""生成安卓手机 IPTV 风格交互预览页。"""
import os
import re
import json
import base64
import html as htmllib

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
WORK = os.path.join(ROOT, "_整理工作")
FINAL = os.path.join(ROOT, "IPTV_华语英语_整理版.m3u8")
OUT = os.path.join(ROOT, "IPTV_安卓预览.html")
LOGOS = os.path.join(WORK, "logos")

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


def esc(s):
    return htmllib.escape(str(s), quote=True)


def main():
    lines = open(FINAL, encoding="utf-8").read().splitlines()
    channels, epg_count = [], 0
    for i, line in enumerate(lines):
        if line.startswith("#EXTM3U"):
            epg_count = line.count("http")
            continue
        if not line.startswith("#EXTINF:"):
            continue
        m = re.match(r'#EXTINF:(-?\d+)\s*(.*?),(.*)$', line)
        if not m:
            continue
        a = dict(re.findall(r'([\w-]+)="([^"]*)"', m.group(2)))
        j = i + 1
        while j < len(lines) and lines[j].startswith("#"):
            j += 1
        if j >= len(lines):
            continue
        group = a.get("group-title", "")
        cat = re.sub(r"^[^\u4e00-\u9fffA-Za-z]+\s*", "", group)
        channels.append({
            "n": m.group(3), "c": cat, "g": group, "id": a.get("tvg-id", ""),
            "tn": a.get("tvg-name", ""), "logo": a.get("tvg-logo", ""), "u": lines[j],
        })

    cats = []
    counts = {}
    for c in channels:
        counts[c["c"]] = counts.get(c["c"], 0) + 1
    fallback = {}
    for cat, fn in LOGO_FILE.items():
        p = os.path.join(LOGOS, fn)
        if os.path.exists(p):
            fallback[cat] = "data:image/png;base64," + base64.b64encode(open(p, "rb").read()).decode()
        cats.append({"name": cat, "icon": ICON.get(cat, "▣"), "count": counts.get(cat, 0),
                     "logo": fallback.get(cat, "")})
    cats = [c for c in cats if c["count"]]
    cats_json = json.dumps(cats, ensure_ascii=False).replace("</", "<\\/")
    data_json = json.dumps(channels, ensure_ascii=False).replace("</", "<\\/")

    page = r'''<!DOCTYPE html>
<html lang="zh-CN">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>IPTV 安卓端预览</title>
<style>
:root{--cream:#fff8ef;--line:#ffe3c8;--ink:#3b2a22;--muted:#937b6c;--orange:#ff8a4c;--gold:#ffc06a;--coral:#ff6f72;--card:#fff;--shadow:0 8px 22px rgba(226,129,71,.12)}
*{box-sizing:border-box}body{margin:0;min-height:100vh;background:radial-gradient(circle at 20% 0%,#fff1d8,#ffe6dc 55%,#fff8ee);font-family:"Microsoft YaHei","PingFang SC",sans-serif;color:var(--ink);display:flex;align-items:center;justify-content:center;padding:24px}
.phone{width:430px;height:900px;background:var(--cream);border-radius:44px;box-shadow:0 28px 80px rgba(192,104,58,.22),0 0 0 10px #fff;border:1px solid var(--line);overflow:hidden;display:flex;flex-direction:column;position:relative}
.status{height:32px;padding:0 22px;display:flex;justify-content:space-between;align-items:center;font-size:12px;font-weight:700;color:#96644c;background:linear-gradient(90deg,#fff4e5,#ffe7d6)}
.appbar{padding:14px 16px 12px;background:linear-gradient(120deg,#ffb45f,#ff7a63);color:#fff;display:flex;gap:11px;align-items:center}
.mark{width:40px;height:40px;border-radius:13px;background:rgba(255,255,255,.25);display:flex;align-items:center;justify-content:center;font-size:21px}
.appbar h1{font-size:17px;margin:0}.appbar p{font-size:11px;margin:3px 0 0;opacity:.93}
.tools{display:flex;gap:8px;padding:11px 14px 6px;align-items:center}
.search{flex:1;display:flex;gap:7px;align-items:center;background:#fff;border:1px solid var(--line);border-radius:14px;padding:9px 12px;box-shadow:var(--shadow)}
.search input{border:0;outline:0;flex:1;font-size:13px;background:transparent;color:var(--ink)}
.iconbtn{width:36px;height:36px;border-radius:12px;border:1px solid var(--line);background:#fff;color:var(--orange);font-size:16px;cursor:pointer}
.chips{display:flex;gap:7px;overflow-x:auto;padding:7px 14px 9px;scrollbar-width:none}.chips::-webkit-scrollbar{display:none}
.chip{flex:0 0 auto;border:1px solid var(--line);background:#fff;border-radius:999px;padding:6px 11px;font-size:11px;color:var(--muted);cursor:pointer;white-space:nowrap}
.chip.on{background:linear-gradient(120deg,#ffb45f,#ff7a63);border-color:transparent;color:#fff;box-shadow:0 4px 12px rgba(255,122,99,.25)}
.list{flex:1;overflow-y:auto;padding:0 12px 86px}.list.grid{display:grid;grid-template-columns:1fr 1fr;gap:8px;align-content:start}
.card{display:flex;gap:11px;align-items:center;background:var(--card);border:1px solid var(--line);border-radius:17px;padding:9px;margin-bottom:8px;box-shadow:var(--shadow);cursor:pointer;transition:transform .15s,box-shadow .15s}
.card:hover{transform:translateY(-1px);box-shadow:0 10px 24px rgba(226,129,71,.18)}
.list.grid .card{margin:0;flex-direction:column;align-items:flex-start;padding:8px}
.card img{width:50px;height:50px;border-radius:14px;object-fit:contain;background:#fff6e8;border:1px solid #ffedd8}
.list.grid .card img{width:100%;height:64px}
.meta{flex:1;min-width:0}.title{font-size:13px;font-weight:700;white-space:nowrap;overflow:hidden;text-overflow:ellipsis}
.sub{font-size:10px;color:var(--muted);margin-top:3px;white-space:nowrap;overflow:hidden;text-overflow:ellipsis}
.epg{font-size:10px;color:#c1744a;margin-top:4px;white-space:nowrap;overflow:hidden;text-overflow:ellipsis}
.bar{height:3px;border-radius:3px;background:#ffe9d3;margin-top:5px;overflow:hidden}.bar i{display:block;height:100%;background:linear-gradient(90deg,var(--gold),var(--coral))}
.star{border:0;background:transparent;color:#ffbb6a;font-size:18px;cursor:pointer}
.foot{height:50px;border-top:1px solid var(--line);display:flex;justify-content:space-around;align-items:center;background:#fffdf8;font-size:10px;color:var(--muted)}
.foot b{display:block;text-align:center;color:var(--orange);font-size:16px}
.player{position:absolute;left:12px;right:12px;bottom:58px;background:#fff;border:1px solid var(--line);border-radius:18px;padding:10px 12px;box-shadow:0 12px 30px rgba(200,110,60,.18);display:none;align-items:center;gap:10px}
.player.on{display:flex}.player img{width:40px;height:40px;border-radius:11px;object-fit:contain}
.player .info{flex:1;min-width:0}.player .info div:first-child{font-size:12px;font-weight:700;white-space:nowrap;overflow:hidden;text-overflow:ellipsis}
.player .info div:last-child{font-size:10px;color:var(--muted);margin-top:3px}
.sheet{position:absolute;left:0;right:0;bottom:0;height:290px;background:#fffdf9;border-radius:24px 24px 0 0;border-top:1px solid var(--line);box-shadow:0 -14px 40px rgba(200,110,60,.16);padding:14px 16px;transform:translateY(105%);transition:transform .25s;z-index:5}
.sheet.on{transform:translateY(0)}.sheet h3{margin:0 0 10px;font-size:14px}
.sheet .x{float:right;border:0;background:#fff2e3;border-radius:999px;width:26px;height:26px;color:var(--orange);cursor:pointer}
.slot{display:flex;gap:10px;padding:10px 0;border-bottom:1px dashed var(--line)}.slot time{font-size:11px;color:var(--muted);width:44px}.slot div{font-size:12px}.slot .now{color:var(--coral);font-weight:700}
.hint{position:absolute;right:16px;top:150px;background:rgba(255,255,255,.92);border:1px solid var(--line);border-radius:999px;padding:5px 10px;font-size:10px;color:var(--muted)}
@media(max-width:520px){body{padding:0}.phone{width:100vw;height:100vh;border-radius:0;box-shadow:none;border:0}}
</style></head>
<body><div class="phone">
<div class="status"><span>9:41</span><span>📶 🔋</span></div>
<div class="appbar"><div class="mark">📺</div><div><h1>华语 · 英语频道</h1><p>__EPGN__ 个 EPG 源 · __TOTAL__ 个实测频道</p></div></div>
<div class="tools"><div class="search"><span>🔍</span><input id="q" placeholder="搜索频道、分类或 EPG ID"></div><button class="iconbtn" id="grid" title="切换布局">▦</button></div>
<div class="chips" id="chips"></div><div class="list" id="list"></div>
<div class="hint" id="hint"></div>
<div class="player" id="player"><img id="plogo"><div class="info"><div id="pname"></div><div id="pnow"></div></div><button class="iconbtn" id="pplay">⏸</button></div>
<div class="sheet" id="sheet"><button class="x" id="close">✕</button><h3 id="stitle">节目单</h3><div id="slots"></div></div>
<div class="foot"><div><b>⌂</b>首页</div><div><b>📺</b>直播</div><div><b>🗓</b>节目单</div><div><b>⭐</b>收藏</div></div>
</div>
<script id="catdata" type="application/json">__CATS__</script>
<script id="chdata" type="application/json">__DATA__</script>
<script>
const cats=JSON.parse(document.getElementById('catdata').textContent),channels=JSON.parse(document.getElementById('chdata').textContent);
let active='全部',view='list',limit=180,selected=null;
const $=id=>document.getElementById(id),chips=$('chips'),list=$('list'),q=$('q'),hint=$('hint');
const favs=new Set(JSON.parse(localStorage.getItem('iptv_favs')||'[]'));
const fallback=c=>{const x=cats.find(k=>k.name===c);return x?x.logo:''};
function renderChips(){const names=['全部','⭐ 收藏'].concat(cats.map(c=>c.name));chips.innerHTML='';names.forEach(c=>{const b=document.createElement('button');b.className='chip'+(c===active?' on':'');b.textContent=c==='全部'?'✨ 全部 '+channels.length:c;if(c!=='全部'&&c!=='⭐ 收藏'){const cat=cats.find(k=>k.name===c);b.textContent=cat.icon+' '+cat.name+' '+cat.count}b.onclick=()=>{active=c;limit=180;renderChips();renderList()};chips.appendChild(b)})}
function esc(s){return String(s||'').replace(/[&<>"]/g,m=>({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;'}[m]))}
function nowText(c,i){const names=['精彩节目正在播出','新闻直播间','生活服务精选','黄金剧场','音乐时光','纪实频道精选'];return names[(i+names.indexOf(c.c))%names.length]}
function filtered(){const term=q.value.trim().toLowerCase();return channels.filter(c=>{if(active==='⭐ 收藏'){if(!favs.has(c.n))return false}else if(active!=='全部'&&c.c!==active)return false;return !term||c.n.toLowerCase().includes(term)||c.id.toLowerCase().includes(term)||c.c.toLowerCase().includes(term)})}
function renderList(){const rows=filtered();list.className='list'+(view==='grid'?' grid':'');list.innerHTML=rows.slice(0,limit).map((c,i)=>{const fb=fallback(c.c);return '<div class="card" data-i="'+i+'"><img src="'+esc(c.logo||fb)+'" onerror="this.src=\''+esc(fb)+'\'"><div class="meta"><div class="title">'+esc(c.n)+'</div><div class="sub">'+esc(c.c)+' · '+esc(c.id)+'</div><div class="epg">▸ '+esc(nowText(c,i))+'</div><div class="bar"><i style="width:'+(25+(i*13)%60)+'%"></i></div></div><button class="star" data-star="'+i+'">'+(favs.has(c.n)?'★':'☆')+'</button></div>'}).join('')+(rows.length>limit?'<div style="padding:14px;text-align:center"><button class="chip" id="more">加载更多（剩余 '+(rows.length-limit)+'）</button></div>':'')||'<div style="padding:24px;text-align:center;color:#937b6c">没有匹配的频道</div>';hint.textContent='显示 '+Math.min(rows.length,limit)+' / '+rows.length;list.querySelectorAll('[data-star]').forEach(b=>b.onclick=e=>{e.stopPropagation();const c=rows[+b.dataset.star];favs.has(c.n)?favs.delete(c.n):favs.add(c.n);localStorage.setItem('iptv_favs',JSON.stringify([...favs]));renderList()});list.querySelectorAll('[data-i]').forEach(el=>el.onclick=()=>openChannel(rows[+el.dataset.i]));const more=$('more');if(more)more.onclick=()=>{limit+=180;renderList()}}
function openChannel(c){selected=c;$('plogo').src=c.logo||fallback(c.c);$('plogo').onerror=()=>{$('plogo').src=fallback(c.c)};$('pname').textContent=c.n;$('pnow').textContent=nowText(c,channels.indexOf(c));$('player').classList.add('on');$('stitle').textContent=c.n+' · 节目单';const h=new Date().getHours();const titles=[nowText(c,channels.indexOf(c)),'新闻与资讯精选','黄金时段剧场','深夜悦读时光'];$('slots').innerHTML=titles.map((t,k)=>'<div class="slot"><time>'+String((h+k*2)%24).padStart(2,'0')+':00</time><div class="'+(k===0?'now':'')+'">'+esc(t)+(k===0?' · 正在播放':'')+'</div></div>').join('');$('sheet').classList.add('on')}
q.addEventListener('input',renderList);$('grid').onclick=()=>{view=view==='list'?'grid':'list';renderList()};$('close').onclick=()=>$('sheet').classList.remove('on');$('pplay').onclick=e=>{e.target.textContent=e.target.textContent==='⏸'?'▶':'⏸'};renderChips();renderList();
</script></body></html>'''
    page = (page.replace("__TOTAL__", str(len(channels)))
                .replace("__EPGN__", str(epg_count))
                .replace("__CATS__", cats_json)
                .replace("__DATA__", data_json))
    open(OUT, "w", encoding="utf-8").write(page)
    print("PREVIEW", OUT, len(page), "channels", len(channels), "cats", len(cats))


if __name__ == "__main__":
    main()
