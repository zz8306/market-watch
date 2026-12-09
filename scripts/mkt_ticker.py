#!/usr/bin/env python3
"""通用行情 10 秒盯盘守护进程（配置驱动，零 token，可独立发布使用）。

推送方式（配置文件 push.mode），与任何 Agent 框架无关：
  webhook  —— POST JSON 到 push.url（钉钉/飞书/企微/Server酱/Bark/自建）
  telegram —— push.bot_token + push.chat_id
  command  —— 执行 push.command，{msg} 会被替换成消息文本（可接任何 CLI）
  hermes   —— 调 hermes CLI（可选，仅 Hermes 用户）
  none     —— 只写日志，不推送
  auto     —— 有 url→webhook，有 bot_token→telegram，有 command→command，有 target→hermes

每 POLL_SECONDS 抓一次；无触发完全静默。推送失败自动入积压队列，下次连通补发。

启动：systemctl --user start mkt-ticker.service（用 install.sh 装）
日志：~/.hermes/cache/mkt_ticker.log（MKT_LOG 可覆盖）
"""
import json
import os
import subprocess
import sys
import time
import urllib.parse
import urllib.request
from datetime import datetime

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import mkt_watch as mw

POLL_SECONDS = int(os.environ.get("MKT_POLL", "10"))
MKT_HOME = os.path.expanduser(os.environ.get("MKT_HOME", "~/.market-watch"))
LOG = os.path.expanduser(os.environ.get("MKT_LOG", os.path.join(MKT_HOME, "ticker.log")))
PENDING = os.path.expanduser(os.environ.get("MKT_PENDING", os.path.join(MKT_HOME, "pending.txt")))

# 默认交易时段（北京时间）；可在配置 "sessions" 覆盖
DEFAULT_SESSIONS = [
    [[9, 0], [11, 30]],
    [[13, 0], [15, 0]],
    [[21, 0], [23, 0]],
]


def log(msg):
    try:
        os.makedirs(os.path.dirname(LOG), exist_ok=True)
        with open(LOG, "a") as fh:
            fh.write(f"{datetime.now():%F %T} {msg}\n")
    except Exception:
        pass


def sessions():
    raw = mw.load_cfg().get("sessions") or DEFAULT_SESSIONS
    return [((a[0], a[1]), (b[0], b[1])) for a, b in raw]


def in_session(now=None):
    now = now or datetime.now()
    if now.weekday() >= 5 and not mw.load_cfg().get("trade_weekend"):
        return False
    hm = (now.hour, now.minute)
    return any(s <= hm < e for s, e in sessions())


def queue_pending(msg):
    """推送失败 → 落积压队列，连接恢复后由 flush_pending 补发。"""
    try:
        os.makedirs(os.path.dirname(PENDING), exist_ok=True)
        old = open(PENDING, encoding="utf-8").read() if os.path.exists(PENDING) else ""
        sep = "\x1e" if old.strip() else ""
        open(PENDING, "w", encoding="utf-8").write(old + sep + msg)
        log(f"QUEUED len={len(msg)}")
    except Exception as e:
        log(f"QUEUE_FAIL {e}")


def _post_webhook(url, msg):
    payload = json.dumps({"msgtype": "text", "text": {"content": msg}, "content": msg},
                         ensure_ascii=False).encode()
    req = urllib.request.Request(url, data=payload, headers={"Content-Type": "application/json"})
    with urllib.request.urlopen(req, timeout=15) as r:
        return 200 <= r.status < 400


def _hermes_send(msg, push):
    target = push.get("target", "")
    if not target:
        return False
    hermes = push.get("hermes_bin") or os.path.expanduser("~/.local/bin/hermes")
    if not os.path.exists(hermes):
        hermes = "hermes"
    profile = push.get("profile", "")
    cmd = [hermes] + (["-p", profile] if profile else []) + ["send", "-t", target, msg]
    r = subprocess.run(cmd, capture_output=True, timeout=60, text=True,
                       env={**os.environ,
                            "PATH": os.path.expanduser("~/.local/bin") + ":" + os.environ.get("PATH", "/usr/bin:/bin")})
    return r.returncode == 0 and "sent" in (r.stdout or "")


def _telegram_send(msg, push):
    token, chat = push.get("bot_token", ""), push.get("chat_id", "")
    if not token or not chat:
        return False
    url = f"https://api.telegram.org/bot{token}/sendMessage"
    body = urllib.parse.urlencode({"chat_id": chat, "text": msg}).encode()
    req = urllib.request.Request(url, data=body)
    with urllib.request.urlopen(req, timeout=15) as r:
        return 200 <= r.status < 400


def _command_send(msg, push):
    cmd = push.get("command", "")
    if not cmd:
        return False
    cmd = cmd.replace("{msg}", msg)
    r = subprocess.run(cmd, shell=True, capture_output=True, timeout=60, text=True)
    return r.returncode == 0


def do_send(msg, cfg, retry=2):
    push = cfg.get("push", {}) or {}
    mode = push.get("mode", "auto")
    url = push.get("url", "")
    if mode == "none":
        log("PUSH_NONE 仅记录 | " + msg.replace("\n", " | ")[:200])
        return True
    ok = False
    if mode == "command" or (mode == "auto" and not url and not push.get("bot_token") and push.get("command")):
        for i in range(retry):
            try:
                if _command_send(msg, push):
                    ok = True
                    break
                log(f"COMMAND_FAIL {i+1}")
            except Exception as e:
                log(f"COMMAND_EXC {i+1} {e}")
            time.sleep(3)
        if ok or mode == "command":
            return ok
    if mode == "telegram" or (mode == "auto" and not url and push.get("bot_token")):
        for i in range(retry):
            try:
                if _telegram_send(msg, push):
                    return True
                log(f"TELEGRAM_FAIL {i+1}")
            except Exception as e:
                log(f"TELEGRAM_EXC {i+1} {e}")
            time.sleep(3)
        if mode == "telegram":
            return False
    if mode in ("auto", "webhook") and url:
        for i in range(retry):
            try:
                if _post_webhook(url, msg):
                    ok = True
                    break
                log(f"WEBHOOK_FAIL {i+1}")
            except Exception as e:
                log(f"WEBHOOK_EXC {i+1} {type(e).__name__}: {e}")
            time.sleep(3)
    if not ok and mode in ("auto", "hermes") and push.get("target"):
        for i in range(retry):
            try:
                if _hermes_send(msg, push):
                    ok = True
                    break
                log(f"HERMES_FAIL {i+1}")
            except Exception as e:
                log(f"HERMES_EXC {i+1} {e}")
            time.sleep(5)
    if not ok and mode == "auto" and not url and not push.get("target") and not push.get("command") and not push.get("bot_token"):
        log("PUSH_UNCONFIGURED 没配推送目标 | " + msg.replace("\n", " | ")[:200])
        return True
    return ok


def flush_pending(cfg):
    if not os.path.exists(PENDING):
        return
    items = [x for x in open(PENDING, encoding="utf-8").read().split("\x1e") if x.strip()]
    if not items:
        return
    left = []
    for m in items:
        if not do_send(m, cfg, retry=1):
            left.append(m)
    open(PENDING, "w", encoding="utf-8").write("\x1e".join(left))


def run_once():
    out = subprocess.run([sys.executable,
                          os.path.join(os.path.dirname(os.path.abspath(__file__)), "mkt_watch.py"),
                          "--alert"], capture_output=True, text=True, timeout=60)
    body = (out.stdout or "").strip()
    if not body:
        return None
    return f"【盯盘】{body}\n\n（自动告警 {datetime.now():%H:%M:%S}）"


def main():
    if "--test" in sys.argv:
        cfg = mw.load_cfg()
        mode = (cfg.get("push") or {}).get("mode", "auto")
        ok = do_send("【盯盘】这是一条测试消息，收到说明推送通了。", cfg, retry=1)
        if mode == "none":
            print("推送测试: 跳过（push.mode=none，只写日志）")
        else:
            print("推送测试:", "成功" if ok else "失败（看日志 " + LOG + "）")
        for s_ in mw.load_cfg().get("symbols", []):
            print("  已盯:", s_["code"], s_.get("name", ""))
        return
    log(f"ticker started pid={os.getpid()} poll={POLL_SECONDS}s")
    while True:
        try:
            if in_session():
                cfg = mw.load_cfg()
                flush_pending(cfg)
                msg = run_once()
                if msg:
                    log("ALERT " + msg.replace("\n", " | ")[:400])
                    if not do_send(msg, cfg):
                        queue_pending(msg)
                        log("ALERT_DELIVERY_FAILED 已入积压队列")
        except Exception as e:
            log(f"LOOP_EXC {type(e).__name__}: {e}")
        time.sleep(POLL_SECONDS)


if __name__ == "__main__":
    main()
