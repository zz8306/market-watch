#!/usr/bin/env bash
# 通用行情盯盘 —— 检测 / 安装 / 卸载（股票·期货·指数，10 秒轮询，零 token）
#
# 用法：
#   bash install.sh --check                           # 只体检，不改任何东西（先跑这个）
#   bash install.sh --notify webhook --webhook "https://oapi.dingtalk.com/robot/send?access_token=xxx"
#   bash install.sh --notify hermes --target "weixin:xxxx@im.wechat" --profile xiaomi
#   bash install.sh --notify telegram --bot-token "123:ABC" --chat-id "456"
#   bash install.sh --notify command --command "notify-send \"{msg}\""
#   bash install.sh --notify none
#   bash install.sh --force                           # 已装过时强制覆盖重装
#   bash install.sh --uninstall                       # 停止并移除服务
#
# 退出码：0 环境完整/安装成功   1 缺依赖   2 已安装（本次跳过，未做改动）
# 依赖：python3 >= 3.8（仅标准库）、curl、systemd --user（WSL 需 systemd=true）
set -uo pipefail

SRC_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
# 默认装到 ~/.market-watch（与任何 Agent 框架无关）；已装在 Hermes 路径的沿用旧路径
if [ -n "${MKT_DIR:-}" ]; then DIR="$MKT_DIR"
elif [ -f "$HOME/.hermes/scripts/mkt_watch.py" ]; then DIR="$HOME/.hermes/scripts"
else DIR="$HOME/.market-watch"; fi
if [ -n "${MKT_CONFIG:-}" ]; then CONFIG="$MKT_CONFIG"
elif [ -f "$HOME/.hermes/cache/mkt_watch.json" ]; then CONFIG="$HOME/.hermes/cache/mkt_watch.json"
else CONFIG="$DIR/config.json"; fi
UNIT_DIR="$HOME/.config/systemd/user"
UNIT_NAME="${MKT_UNIT:-mkt-ticker}"
UNIT="$UNIT_DIR/$UNIT_NAME.service"
LOG="$(dirname "$CONFIG")/ticker.log"
NOTIFY=""; WEBHOOK=""; TARGET=""; PROFILE=""; BOT_TOKEN=""; CHAT_ID=""; CMD=""; FORCE=0; CHECK_ONLY=0

while [ $# -gt 0 ]; do
  case "$1" in
    --check|--check-only) CHECK_ONLY=1; shift ;;
    --force) FORCE=1; shift ;;
    --notify) NOTIFY="$2"; shift 2 ;;
    --webhook) WEBHOOK="$2"; shift 2 ;;
    --target) TARGET="$2"; shift 2 ;;
    --profile) PROFILE="$2"; shift 2 ;;
    --bot-token) BOT_TOKEN="$2"; shift 2 ;;
    --chat-id) CHAT_ID="$2"; shift 2 ;;
    --command) CMD="$2"; shift 2 ;;
    --dir) DIR="$2"; shift 2 ;;
    --uninstall)
      systemctl --user disable --now "$UNIT_NAME.service" 2>/dev/null
      rm -f "$UNIT"; systemctl --user daemon-reload
      echo "已卸载 $UNIT_NAME.service（配置与日志保留：$CONFIG / $LOG）"; exit 0 ;;
    -h|--help) sed -n '2,14p' "$0"; exit 0 ;;
    *) echo "未知参数: $1"; exit 2 ;;
  esac
done

PY_OK=0; CURL_OK=0; SYSTEMD_OK=0; HERMES_OK=0
SERVICE_INSTALLED=0; SERVICE_ACTIVE=0; SCRIPTS_INSTALLED=0; CONFIG_EXISTS=0
PUSH_READY=0; NSYM=0; NET_OK=0

detect() {
  command -v python3 >/dev/null 2>&1 && python3 -c 'import sys;sys.exit(0 if sys.version_info>=(3,8) else 1)' 2>/dev/null && PY_OK=1
  command -v curl >/dev/null 2>&1 && CURL_OK=1
  systemctl --user is-system-running >/dev/null 2>&1 && SYSTEMD_OK=1
  if [ -x "$HOME/.local/bin/hermes" ] || command -v hermes >/dev/null 2>&1; then HERMES_OK=1; fi
  [ -f "$UNIT" ] && SERVICE_INSTALLED=1
  systemctl --user is-active --quiet "$UNIT_NAME.service" 2>/dev/null && SERVICE_ACTIVE=1
  [ -f "$DIR/mkt_watch.py" ] && [ -f "$DIR/mkt_ticker.py" ] && SCRIPTS_INSTALLED=1
  [ -f "$CONFIG" ] && CONFIG_EXISTS=1
  if [ "$CONFIG_EXISTS" -eq 1 ]; then
    # 用命令替换读取（不要 read 到 stdio，否则吞掉 heredoc 输入）
    NSYM="$(python3 - "$CONFIG" <<'PY'
import json,sys
try: c=json.load(open(sys.argv[1],encoding='utf-8'))
except Exception: print(0); raise SystemExit
print(len(c.get('symbols') or []))
PY
)"
    PUSH_READY="$(python3 - "$CONFIG" <<'PY'
import json,sys
try: c=json.load(open(sys.argv[1],encoding='utf-8'))
except Exception: print(0); raise SystemExit
p=c.get('push') or {}
m=p.get('mode','auto')
if m=='none': print(1)
elif m=='webhook': print(1 if p.get('url') else 0)
elif m=='hermes': print(1 if p.get('target') else 0)
else: print(1 if (p.get('url') or p.get('target')) else 0)
PY
)"
  fi
  if [ "$CURL_OK" -eq 1 ]; then
    curl -s -m 6 -H 'Referer: https://finance.sina.com.cn' "http://hq.sinajs.cn/list=nf_MA2701" \
      | grep -q 'hq_str' && NET_OK=1
  fi
}

report() {
  echo "== 环境 =="
  if [ "$PY_OK" -eq 1 ]; then echo "  ✓ Python $(python3 -V 2>&1 | awk '{print $2}')（>=3.8，纯标准库）"; else echo "  ✗ Python 缺失或 <3.8"; fi
  if [ "$CURL_OK" -eq 1 ]; then echo "  ✓ curl"; else echo "  ✗ 缺少 curl（apt install curl）"; fi
  if [ "$SYSTEMD_OK" -eq 1 ]; then echo "  ✓ systemd --user"; else echo "  ! systemd --user 不可用（WSL 需 /etc/wsl.conf 设 systemd=true；否则用 cron）"; fi
  if [ "$HERMES_OK" -eq 1 ]; then echo "  ✓ hermes CLI 可用"; else echo "  · 无 hermes CLI（用 webhook 模式即可）"; fi
  if [ "$NET_OK" -eq 1 ]; then echo "  ✓ 新浪行情源可达"; else echo "  ✗ 新浪行情源不可达（查网络/代理）"; fi

  echo "== 已装状态 =="
  if [ "$SCRIPTS_INSTALLED" -eq 1 ]; then echo "  ✓ 脚本已在 $DIR"; else echo "  · 脚本未安装"; fi
  if [ "$SERVICE_INSTALLED" -eq 1 ]; then echo "  ✓ 服务 mkt-ticker.service 已注册"; else echo "  · 服务未注册"; fi
  if [ "$SERVICE_ACTIVE" -eq 1 ]; then echo "  ✓ 服务正在运行"; else echo "  · 服务未运行"; fi
  if [ "$CONFIG_EXISTS" -eq 1 ]; then
    echo "  ✓ 配置文件存在（已配 $NSYM 个标的）"
    if [ "$PUSH_READY" -eq 1 ]; then echo "  ✓ 推送通道已配置"; else echo "  ! 推送未配置（当前只记日志）"; fi
  else
    echo "  · 还没有配置文件"
  fi
}

detect
report

if [ "$CHECK_ONLY" -eq 1 ]; then
  echo
  echo "体检完成，未做任何改动。确认无误后去掉 --check 再执行安装。"
  if [ "$PY_OK" -eq 1 ] && [ "$CURL_OK" -eq 1 ] && [ "$NET_OK" -eq 1 ]; then exit 0; else exit 1; fi
fi

if [ "$PY_OK" -ne 1 ] || [ "$CURL_OK" -ne 1 ]; then
  echo; echo "✗ 关键依赖缺失（Python>=3.8 与 curl 必须有），先补齐再装。"; exit 1
fi

if [ "$FORCE" -ne 1 ] && [ "$SERVICE_INSTALLED" -eq 1 ] && [ "$SCRIPTS_INSTALLED" -eq 1 ]; then
  echo
  echo "✓ 已经装过了，本次跳过，不做任何改动。"
  [ "$SERVICE_ACTIVE" -eq 0 ] && echo "  提示：服务没在跑 → systemctl --user start $UNIT_NAME.service"
  [ "$PUSH_READY" -eq 0 ] && echo "  提示：推送没配 → bash install.sh --notify webhook --webhook \"<地址>\""
  echo "  要覆盖重装，加 --force。"
  exit 2
fi

echo
echo "== 1/4 安装脚本 -> $DIR =="
mkdir -p "$DIR" "$(dirname "$CONFIG")" "$UNIT_DIR"
for f in mkt_watch.py mkt_ticker.py; do
  if [ -f "$SRC_DIR/$f" ]; then cp "$SRC_DIR/$f" "$DIR/$f"
  elif [ ! -f "$DIR/$f" ]; then echo "  ✗ 找不到 $f"; exit 1; fi
  chmod +x "$DIR/$f"
done
echo "  ✓ 脚本就位"

echo "== 2/4 写配置 =="
if [ ! -f "$CONFIG" ]; then
  cat > "$CONFIG" <<JSON
{
  "symbols": [],
  "push": {"mode": "${NOTIFY:-auto}", "url": "$WEBHOOK", "profile": "$PROFILE", "target": "$TARGET",
            "bot_token": "$BOT_TOKEN", "chat_id": "$CHAT_ID", "command": "$CMD"},
  "sessions": [[[9,0],[11,30]], [[13,0],[15,0]], [[21,0],[23,0]]]
}
JSON
  echo "  ✓ 生成 $CONFIG"
else
  python3 - "$CONFIG" "$NOTIFY" "$WEBHOOK" "$TARGET" "$PROFILE" "$BOT_TOKEN" "$CHAT_ID" "$CMD" <<'PY'
import json,sys
p,notify,url,target,profile,token,chat,cmd=sys.argv[1:9]
c=json.load(open(p,encoding='utf-8')); push=c.setdefault('push',{})
if notify: push['mode']=notify
if url: push['url']=url
if target: push['target']=target
if profile: push['profile']=profile
if token: push['bot_token']=token
if chat: push['chat_id']=chat
if cmd: push['command']=cmd
push.setdefault('mode','auto')
json.dump(c,open(p,'w',encoding='utf-8'),ensure_ascii=False,indent=2)
print('  ✓ 已更新推送设置（保留原有标的与关键位）')
PY
fi

echo "== 3/4 安装 systemd 服务 =="
if [ "$SYSTEMD_OK" -ne 1 ]; then
  echo "  ! systemd --user 不可用，跳过。改用 cron："
  echo "    * * * * * $(command -v python3) $DIR/mkt_ticker.py >/dev/null 2>&1"
else
  PY_BIN="$(command -v python3)"
  cat > "$UNIT" <<UNITEOF
[Unit]
Description=Market ticker (10s poll, stocks/futures/index)
After=network-online.target

[Service]
Type=simple
Environment=MKT_HOME=$(dirname "$CONFIG")
Environment=MKT_CONFIG=$CONFIG
Environment=MKT_LOG=$LOG
ExecStart=$PY_BIN $DIR/mkt_ticker.py
Restart=always
RestartSec=5
WorkingDirectory=$DIR

[Install]
WantedBy=default.target
UNITEOF
  systemctl --user daemon-reload
  systemctl --user enable --now "$UNIT_NAME.service"
  sleep 2
  echo "  ✓ 服务已启用并启动"
fi

echo "== 4/4 自检 =="
systemctl --user is-active "$UNIT_NAME.service" 2>/dev/null || echo "（未由 systemd 托管）"
python3 "$DIR/mkt_ticker.py" --test || true
echo
echo "常用命令："
echo "  python3 $DIR/mkt_watch.py --add nf_MA2701 甲醇MA2701   # 加期货"
echo "  python3 $DIR/mkt_watch.py --add sh600519 贵州茅台       # 加股票"
echo "  python3 $DIR/mkt_watch.py --add s_sh000001 上证指数     # 加指数"
echo "  python3 $DIR/mkt_watch.py --list                       # 清单"
echo "  python3 $DIR/mkt_watch.py --brief                      # 看一眼行情"
echo "  tail -f $LOG                                           # 告警日志"
