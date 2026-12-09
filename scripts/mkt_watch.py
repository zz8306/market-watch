#!/usr/bin/env python3
"""通用行情盯盘（股票/期货/指数）—— 配置驱动，加代码就能盯。

用法：
  python3 mkt_watch.py --list                    # 看当前盯哪些
  python3 mkt_watch.py --add nf_MA2701 甲醇MA2701 # 加一个（自动按日K算关键位）
  python3 mkt_watch.py --add sh600519 贵州茅台
  python3 mkt_watch.py --del sh600519
  python3 mkt_watch.py --brief                    # 每个标的打一行快报
  python3 mkt_watch.py --alert                    # 只在触发异动时输出（ticker/cron 用）

配置：~/.hermes/cache/mkt_watch.json
状态：~/.hermes/cache/mkt_watch_state.json（触发去重，按自然日重置）

支持的代码前缀：
  nf_XXXX   期货（新浪期货接口，含持仓/均价/结算）
  sh/sz+代码 个股
  s_sh000001 指数
"""
import argparse
import json
import os
import subprocess
import sys
from datetime import datetime

HOME_DIR = os.path.expanduser(os.environ.get("MKT_HOME", "~/.market-watch"))
_LEGACY = os.path.expanduser("~/.hermes/cache/mkt_watch.json")
CFG = os.path.expanduser(os.environ.get("MKT_CONFIG") or (_LEGACY if os.path.exists(_LEGACY)
                                                        else os.path.join(HOME_DIR, "config.json")))
STATE = os.path.expanduser(os.environ.get("MKT_STATE") or os.path.join(os.path.dirname(CFG), "state.json"))
URL = os.environ.get("MKT_URL", "http://hq.sinajs.cn/list=")
CACHE_MAX_AGE = 300      # 缓存回退最多用 5 分钟前的快照
OUTAGE_NOTICE_GAP = 1800 # 接口异常提示最短间隔 30 分钟

# 异动阈值（可按标的分组覆盖）
DEF = {
    "surge_pct": 0.8,      # 单窗口涨跌 % 触发"急拉/急跌"
    "vol_mult": 2.0,       # 本窗口量 > 近几窗口均量 × 倍数 = 放量
    "oi_surge": 8000.0,    # 期货持仓单窗口变化（手）
    "min_vol_ratio": 0.0,
}


def load_cfg():
    if not os.path.exists(CFG):
        return {"symbols": []}
    return json.load(open(CFG, encoding="utf-8"))


def save_cfg(cfg):
    os.makedirs(os.path.dirname(CFG), exist_ok=True)
    json.dump(cfg, open(CFG, "w", encoding="utf-8"), ensure_ascii=False, indent=2)


def load_state():
    today = datetime.now().strftime("%Y-%m-%d")
    st = {}
    if os.path.exists(STATE):
        try:
            st = json.load(open(STATE, encoding="utf-8"))
        except Exception:
            st = {}
    if st.get("day") != today:
        st = {"day": today, "fired": {}, "hist": {}}
    return st


def save_state(st):
    os.makedirs(os.path.dirname(STATE), exist_ok=True)
    json.dump(st, open(STATE, "w", encoding="utf-8"), ensure_ascii=False)


def _fetch_once(codes):
    """单次抓取，返回 (quotes, err)。空响应/异常都归一成错误串，不抛 IndexError。"""
    try:
        raw = subprocess.run(
            ["curl", "-s", "-m", "10", "-H", "Referer: https://finance.sina.com.cn",
             URL + ",".join(codes)],
            capture_output=True, timeout=20).stdout.decode("gbk", "ignore")
    except Exception as e:
        return {}, f"curl 异常({type(e).__name__})"
    if not raw.strip():
        return {}, "响应为空"
    out = {}
    for line in raw.split(";"):
        if "hq_str_" not in line:
            continue
        parts = line.split('"')
        if len(parts) < 2:
            continue
        try:
            code = line.split("hq_str_")[1].split("=")[0].strip()
            body = parts[1]
            if not body:
                continue
            out[code] = parse(code, body.split(","))
        except Exception:
            continue
    if not out:
        return {}, "响应里没有有效行情"
    return out, None


def fetch(codes, st=None, retries=3):
    """带重试与缓存回退的抓取。

    返回 (quotes, err, stale)——stale 为 True 表示用的是缓存快照。
    接口连续失败时不再静默失明：调用方据 err 决定是否提示一次。
    """
    if not codes:
        return {}, None, False
    import time as _t
    err = None
    for i in range(retries):
        out, err = _fetch_once(codes)
        if out:
            if st is not None:
                st["lastq"] = {"ts": _t.time(), "q": out}
            return out, None, False
        if i < retries - 1:
            _t.sleep(0.8)
    # 全失败 → 回退缓存
    if st is not None:
        last = st.get("lastq") or {}
        age = _t.time() - (last.get("ts") or 0)
        if 0 <= age <= CACHE_MAX_AGE and last.get("q"):
            cached = {k: dict(v) for k, v in last["q"].items()}
            for v in cached.values():
                v["stale_age"] = int(age)
            missing = [c for c in codes if c not in cached]
            if missing:
                err = f"{err}；{len(missing)} 个标的无缓存"
            return cached, None, True
    return {}, err or "未知错误", False


def parse(code, f):
    def num(i):
        try:
            return float(f[i])
        except Exception:
            return 0.0
    if code.startswith("nf_"):
        last, prev = num(8), num(10)
        return {"kind": "futures", "name": f[0], "time": f[1], "open": num(2), "high": num(3),
                "low": num(4), "last": last, "prev": prev, "bid": num(6), "ask": num(7),
                "bid_vol": num(11), "ask_vol": num(12), "oi": num(13), "vol": num(14),
                "avg": num(27) if len(f) > 27 else 0.0, "date": f[17] if len(f) > 17 else ""}
    if code.startswith("s_"):
        return {"kind": "index", "name": f[0], "last": num(1), "chg": num(2), "chg_pct": num(3),
                "vol": num(4), "amount": num(5), "prev": num(1) - num(2)}
    # 个股
    last, prev = num(3), num(2)
    return {"kind": "stock", "name": f[0], "open": num(1), "prev": prev, "last": last,
            "high": num(4), "low": num(5), "bid": num(6), "ask": num(7),
            "vol": num(8), "amount": num(9), "bid_vol": num(10), "ask_vol": num(20) if len(f) > 20 else 0,
            "date": f[30] if len(f) > 30 else "", "time": f[31] if len(f) > 31 else ""}


def chg_of(d):
    if d["kind"] == "index":
        return d["chg"], d["chg_pct"]
    prev = d.get("prev") or 0
    return (d["last"] - prev), ((d["last"] / prev - 1) * 100 if prev else 0)


def auto_levels(code):
    """按最近日 K 的高/低/收盘给三档参考位，期货和个股都适用。"""
    sym = code.replace("nf_", "").replace("sh", "").replace("sz", "")
    try:
        u = ("https://stock2.finance.sina.com.cn/futures/api/jsonp.php/var%20_x=/"
             f"InnerFuturesNewService.getDailyKLine?symbol={sym}")
        raw = subprocess.run(["curl", "-s", "-m", "10", "-H", "Referer: https://finance.sina.com.cn", u],
                             capture_output=True, timeout=20).stdout.decode("gbk", "ignore")
        k = json.loads(raw[raw.index("(") + 1:raw.rindex(")")])
        if not k:
            return []
        hi = max(float(r["h"]) for r in k[-5:])
        lo = min(float(r["l"]) for r in k[-5:])
        cl = float(k[-1]["c"])
        return [["近5日高", round(hi, 1), "up"], ["近5日低", round(lo, 1), "down"],
                ["昨收", round(cl, 1), "down"]]
    except Exception:
        return []


def add(code, name=""):
    cfg = load_cfg()
    if any(s["code"] == code for s in cfg["symbols"]):
        print(f"已存在: {code}")
        return
    assert code.startswith(("nf_", "sh", "sz", "s_")), "代码需带前缀：nf_ / sh / sz / s_"
    lv = auto_levels(code) if code.startswith("nf_") else []
    cfg["symbols"].append({"code": code, "name": name or code, "levels": lv, **DEF})
    save_cfg(cfg)
    print(f"已加入: {code} {name}｜自动关键位 {lv if lv else '无（可手工加）'}")


def delete(code):
    cfg = load_cfg()
    cfg["symbols"] = [s for s in cfg["symbols"] if s["code"] != code]
    save_cfg(cfg)
    print(f"已移除: {code}")


def brief_line(s, d, hist):
    chg, pct = chg_of(d)
    extra = ""
    if d["kind"] == "futures":
        extra = f" 持仓{d['oi']/10000:.2f}万 均价{d.get('avg', 0):.0f}"
        prev_oi = hist[-1].get("oi") if hist else None
        if prev_oi:
            extra += f" 持仓变动{d['oi']-prev_oi:+.0f}"
    name = s.get("name") or d["name"]
    stale = f" ⚠️接口异常，用{d['stale_age']}秒前缓存" if d.get("stale_age") is not None else ""
    if d["kind"] == "index":
        return f"[{name}] {d['last']:.2f} ({chg:+.2f}/{pct:+.2f}%){stale}"
    return (f"[{name}] {d['last']:.2f} ({chg:+.2f}/{pct:+.2f}%) "
            f"高{d.get('high',0):.2f} 低{d.get('low',0):.2f}{extra}{stale}")


def run(mode):
    cfg = load_cfg()
    syms = cfg.get("symbols", [])
    if not syms:
        print("还没配置标的。用法: python3 mkt_watch.py --add nf_MA2701 甲醇")
        return 0
    st = load_state()
    quotes, ferr, _stale = fetch([s["code"] for s in syms], st=st)
    outs = []
    if not quotes:
        import time as _t
        now_ts = _t.time()
        if now_ts - st.get("outage_at", 0) >= OUTAGE_NOTICE_GAP:
            st["outage_at"] = now_ts
            outs.append(f"⚠️【接口异常】行情接口连续3次无返回（{ferr}），下个周期自动重试")
        save_state(st)
        print("\n".join(outs))
        return 0
    for s in syms:
        code = s["code"]
        d = quotes.get(code)
        if not d:
            continue
        hist = st["hist"].setdefault(code, [])
        fired = st["fired"].setdefault(code, [])
        chg, pct = chg_of(d)
        alerts = []

        # 1. 关键位
        for tag, lv, direction in s.get("levels", []):
            key = f"lv:{tag}:{direction}"
            hit = d["last"] >= float(lv) if direction == "up" else d["last"] < float(lv)
            if hit and key not in fired:
                fired.append(key)
                alerts.append(f"⚠️ {tag} {'上破' if direction == 'up' else '跌破'}（现价{d['last']:.2f}）")

        # 2. 急拉/急跌 + 放量
        if hist:
            prev = hist[-1]
            dpct = (d["last"] / prev["last"] - 1) * 100 if prev["last"] else 0
            if abs(dpct) >= s.get("surge_pct", DEF["surge_pct"]):
                key = f"mv:{'up' if dpct > 0 else 'down'}:{int(abs(dpct) * 10)}"
                if key not in fired:
                    fired.append(key)
                    alerts.append(f"{'🚀 急拉' if dpct > 0 else '🔻 急跌'}！"
                                  f"{prev['last']:.2f}→{d['last']:.2f}（{dpct:+.2f}%）")
            dvol = d.get("vol", 0) - prev.get("vol", 0)
            vols = [h.get("vol", 0) for h in hist[-4:]]
            if len(vols) >= 2 and dvol > 0:
                avg = sum(vols) / len(vols)
                if avg > 0 and dvol > avg * s.get("vol_mult", DEF["vol_mult"]):
                    key = f"vol:{int(dvol // max(1, avg))}"
                    if key not in fired:
                        fired.append(key)
                        alerts.append(f"📊 放量 {dvol/avg:.1f} 倍均量")
            # 3. 期货持仓异动
            doi = d.get("oi", 0) - prev.get("oi", 0)
            if d["kind"] == "futures" and abs(doi) >= s.get("oi_surge", DEF["oi_surge"]):
                key = f"oi:{'in' if doi > 0 else 'out'}:{int(abs(doi) // 5000)}"
                if key not in fired:
                    fired.append(key)
                    who = ("多头进场" if doi > 0 and dpct > 0 else "空头进场" if doi > 0
                           else "多头撤退" if dpct < 0 else "空头回补")
                    alerts.append(f"💰 持仓异动 {doi:+.0f} → 疑似{who}")

        hist.append({"t": datetime.now().strftime("%H:%M:%S"),
                     "last": d["last"], "vol": d.get("vol", 0), "oi": d.get("oi", 0)})
        st["hist"][code] = hist[-8:]

        head = brief_line(s, d, hist[:-1])
        if mode == "alert":
            if alerts:
                outs.append(head + "\n" + "\n".join(alerts))
        else:
            outs.append(head + ("\n  " + "\n  ".join(alerts) if alerts else ""))
    save_state(st)
    if outs:
        print("\n".join(outs))
    return 0


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--list", action="store_true")
    ap.add_argument("--add", nargs="+", metavar=("CODE", "NAME"))
    ap.add_argument("--del", dest="delete", metavar="CODE")
    ap.add_argument("--brief", action="store_true")
    ap.add_argument("--alert", action="store_true")
    a = ap.parse_args()
    if a.list:
        cfg = load_cfg()
        for s in cfg.get("symbols", []):
            print(f"{s['code']:<14} {s.get('name',''):<12} 关键位 {[l[0] for l in s.get('levels',[])]}")
        return 0
    if a.add:
        add(a.add[0], a.add[1] if len(a.add) > 1 else "")
        return 0
    if a.delete:
        delete(a.delete)
        return 0
    if a.brief:
        return run("brief")
    return run("alert")


if __name__ == "__main__":
    sys.exit(main())
