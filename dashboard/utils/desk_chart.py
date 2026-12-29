# utils/desk_chart.py
# Unstructured Alpha — the desk's candlestick chart
#
# TradingView's open-source Lightweight Charts (Apache-2.0), served from our own
# static folder, drawing OUR bars, so the reader's cost, exit line, stop and past
# earnings days can sit on the same chart. (utils/tradingview.py's hosted widget
# cannot draw any of those.) Its attribution logo stays on, as the licence asks.

from __future__ import annotations

import json
from typing import Dict, Iterable, List, Optional

import pandas as pd

LIB = "/app/static/lightweight-charts-5.4.0.js"
PERIODS = {"3M": 63, "6M": 126, "1Y": 252, "3Y": 0}
LINE_COLOURS = {"cost": "#8aa0bd", "exit": "#e07a5f", "stop": "#e07a5f", "entry": "#5a8fd4", "target": "#2fa58e"}


def payload(frame: pd.DataFrame, *, earnings_days: Iterable = (), next_report: Optional[str] = None,
            lines: Iterable[dict] = ()) -> dict:
    """What the chart draws. lines: {"kind", "label", "price"}."""
    f = frame.dropna(subset=["Open", "High", "Low", "Close"]).sort_index()
    f = f[~f.index.duplicated(keep="last")]
    day = [str(d)[:10] for d in f.index]
    r = f["Close"].pct_change() * 100
    ma = {n: f["Close"].rolling(n).mean() for n in (50, 200)}
    ed = {str(pd.Timestamp(d))[:10] for d in earnings_days}
    return {
        "bars": [{"time": t, "open": round(o, 4), "high": round(h, 4), "low": round(l, 4), "close": round(c, 4)}
                 for t, o, h, l, c in zip(day, f["Open"], f["High"], f["Low"], f["Close"])],
        "volume": [{"time": t, "value": float(v) if v == v else 0, "up": bool(c >= o)}
                   for t, v, c, o in zip(day, f["Volume"], f["Close"], f["Open"])],
        "ma": {str(n): [{"time": t, "value": round(v, 4)} for t, v in zip(day, s) if v == v] for n, s in ma.items()},
        "earnings": [{"time": t, "move": round(float(x), 1)} for t, x in zip(day, r) if t in ed and x == x],
        "next": next_report,
        "lines": [{**l, "price": round(float(l["price"]), 2), "color": LINE_COLOURS.get(l["kind"], "#8aa0bd")}
                  for l in lines if l.get("price")],
    }


PALETTES = {
    "light": {"bg": "#ffffff", "ink": "#3d4a5f", "faint": "#526176", "grid": "#eef2f7", "line": "#dce3ec", "up": "#0b7d6d",
              "down": "#c2553a", "on": "#0b6f64", "onink": "#ffffff"},
    "dark": {"bg": "#101824", "ink": "#c3cddb", "faint": "#a8b5c7", "grid": "#182232", "line": "#263448", "up": "#4cc9b4",
             "down": "#e8806a", "on": "#6ce5d2", "onink": "#04201c"},
}


def html(ticker: str, data: Dict[str, List], *, height: int = 460) -> str:
    """The theme is chosen in the browser (localStorage, scripts/inject_boot_splash.py),
    which Python cannot see, so the frame reads it off the page around it, and again
    whenever it changes."""
    out = _HTML
    for k, v in {"@@DATA@@": json.dumps(data, separators=(",", ":")).replace("</", "<\\/"), "@@PAL@@": json.dumps(PALETTES),
                 "@@LIB@@": LIB, "@@H@@": str(int(height)), "@@T@@": json.dumps(str(ticker)).replace("</", "<\\/"),
                 "@@P@@": json.dumps(PERIODS)}.items():
        out = out.replace(k, v)
    return out


def render(ticker: str, data: dict, *, height: int = 460) -> None:
    import streamlit.components.v1 as components
    components.html(html(ticker, data, height=height), height=height + 74)


_HTML = """<!doctype html><meta charset="utf-8">
<style>
*{box-sizing:border-box}body{margin:0;background:var(--bg);color:var(--ink);font:500 13px/1.4 Inter,system-ui,sans-serif}
#w{border:1px solid var(--line);border-radius:14px;overflow:hidden}
#top{display:flex;flex-wrap:wrap;gap:6px 14px;align-items:center;padding:10px 14px;border-bottom:1px solid var(--line);min-height:52px}
#top b{font-size:15px}#read{color:var(--faint);font-variant-numeric:tabular-nums;flex:1;min-width:180px}
button{font:inherit;font-weight:600;border:1px solid var(--line);background:transparent;color:var(--faint);border-radius:8px;padding:6px 10px;cursor:pointer;min-width:40px}
button[aria-pressed=true]{background:var(--on);color:var(--onink);border-color:var(--on)}button:focus-visible{outline:2px solid var(--on);outline-offset:2px}
#none{padding:40px;text-align:center;color:var(--faint)}
</style>
<div id="w"><div id="top"><b id="t"></b><span id="read" aria-live="off"></span><span id="ps" role="group" aria-label="Period"></span>
<button id="ma" aria-pressed="true" title="50 and 200 day averages">Averages</button></div><div id="c" style="height:@@H@@px"></div></div>
<script src="@@LIB@@"></script>
<script>
(function(){
var D=@@DATA@@,PAL=@@PAL@@,T=@@T@@,P=@@P@@,el=document.getElementById('c'),root=null;
try{root=window.parent.document.documentElement}catch(e){}
function pal(){var C=PAL[root&&root.getAttribute('data-ua-theme')==='light'?'light':'dark'];Object.keys(C).forEach(function(k){document.documentElement.style.setProperty('--'+k,C[k])});return C}
var C=pal();
document.getElementById('t').textContent=T;
if(!window.LightweightCharts||!D.bars.length){el.innerHTML='<div id="none">'+(D.bars.length?'The chart could not load. Refresh to try again.':'No price history for this one yet.')+'</div>';return;}
var L=LightweightCharts,ch=L.createChart(el,{autoSize:true,layout:{background:{color:C.bg},textColor:C.faint,fontFamily:'Inter,system-ui,sans-serif',attributionLogo:true},
 grid:{vertLines:{color:C.grid},horzLines:{color:C.grid}},rightPriceScale:{borderColor:C.line},timeScale:{borderColor:C.line,rightOffset:6},crosshair:{mode:0},
 handleScroll:{mouseWheel:false,vertTouchDrag:false},handleScale:{mouseWheel:false}});
var s=ch.addSeries(L.CandlestickSeries,{upColor:C.up,downColor:C.down,borderVisible:false,wickUpColor:C.up,wickDownColor:C.down});s.setData(D.bars);
var v=ch.addSeries(L.HistogramSeries,{priceFormat:{type:'volume'},priceScaleId:'v',lastValueVisible:false,priceLineVisible:false});
function vol(){v.setData(D.volume.map(function(x){return{time:x.time,value:x.value,color:(x.up?C.up:C.down)+'44'}}))}vol();ch.priceScale('v').applyOptions({scaleMargins:{top:.84,bottom:0}});
s.priceScale().applyOptions({scaleMargins:{top:.08,bottom:.2}});
var ms=[['50','#d99018'],['200','#7c5ce0']].map(function(m){var a=ch.addSeries(L.LineSeries,{color:m[1],lineWidth:1.5,priceLineVisible:false,lastValueVisible:false,crosshairMarkerVisible:false});a.setData(D.ma[m[0]]);return a});
D.lines.forEach(function(l){s.createPriceLine({price:l.price,color:l.color,lineWidth:2,lineStyle:l.kind==='cost'?1:2,axisLabelVisible:true,title:l.label})});
if(D.earnings.length)L.createSeriesMarkers(s,D.earnings.map(function(e){return{time:e.time,position:e.move>=0?'aboveBar':'belowBar',shape:'circle',color:C.faint,size:.6,text:'E '+(e.move>=0?'+':'\\u2212')+Math.abs(e.move)+'%'}}));
var read=document.getElementById('read'),last=D.bars[D.bars.length-1];
function f(n){return n.toLocaleString(undefined,{minimumFractionDigits:2,maximumFractionDigits:2})}
function say(b){read.textContent=b.time+'  O '+f(b.open)+'  H '+f(b.high)+'  L '+f(b.low)+'  C '+f(b.close)}
say(last);ch.subscribeCrosshairMove(function(p){var b=p.time&&p.seriesData.get(s);say(b?Object.assign({time:p.time},b):last)});
function go(k){var n=P[k],N=D.bars.length;if(n)ch.timeScale().setVisibleLogicalRange({from:Math.max(0,N-n),to:N+4});else ch.timeScale().fitContent();
 [].forEach.call(ps.children,function(b){b.setAttribute('aria-pressed',b.textContent===k)})}
var ps=document.getElementById('ps');Object.keys(P).forEach(function(k){var b=document.createElement('button');b.textContent=k;b.style.marginRight='4px';b.onclick=function(){go(k)};ps.appendChild(b)});go('6M');
var mb=document.getElementById('ma');mb.onclick=function(){var on=mb.getAttribute('aria-pressed')!=='true';mb.setAttribute('aria-pressed',on);ms.forEach(function(a){a.applyOptions({visible:on})})};
if(root&&window.MutationObserver)new MutationObserver(function(){C=pal();ch.applyOptions({layout:{background:{color:C.bg},textColor:C.faint},grid:{vertLines:{color:C.grid},horzLines:{color:C.grid}},rightPriceScale:{borderColor:C.line},timeScale:{borderColor:C.line}});
 s.applyOptions({upColor:C.up,downColor:C.down,wickUpColor:C.up,wickDownColor:C.down});vol()}).observe(root,{attributes:true,attributeFilter:['data-ua-theme']});
})();
</script>"""
