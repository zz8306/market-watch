---
name: market-watch
description: "盯任意股票/期货/指数，10秒轮询异动推送到微信/钉钉/飞书"
version: 1.2.0
author: xiaomi
license: MIT
platforms: [linux, macos]
metadata:
  hermes:
    tags: [monitor, quote, futures, stocks, alert, cron]
    priority: high
---

# 通用行情盯盘（股票 / 期货 / 指数）

给个代码就能盯：K 线级关键位、急拉急跌、放量、期货持仓异动，10 秒一轮，**零 token**（纯脚本，不调模型），触发才推送，不触发完全静默。

## When to Use（何时用）

主人说“盯一下 XX 股票/期货”“跌破多少提醒我”“这个票异动告诉我”，或者要把某个品种纳入日常监控。

## 零、跨 Agent 使用（重要）

**不绑定 Hermes**。代码是纯 Python 标准库 + bash，Hermes / Claude Code / Cursor / Codex / OpenCode / Gemini CLI / OpenClaw 都能用，甚至不用 Agent、纯人跑也行。

| 框架 | 怎么接 |
|---|---|
| Hermes | 本技能直接被识别 |
| Claude Code | `cp templates/AGENTS.md ./CLAUDE.md` |
| Cursor | `cp templates/cursor-rule.mdc .cursor/rules/market-watch.mdc` |
| Codex / OpenCode / Gemini CLI / OpenClaw | `cp templates/AGENTS.md ./AGENTS.md` |
| 纯人用 | 看 `templates/README.md`，三条命令跑起来 |

推送也不绑：`webhook`（钉钉/飞书/企微/Server酱）、`telegram`、`command`（接任何 CLI，如 `notify-send '{msg}'`）、`none`（只记日志）。`hermes` 只是可选通道之一。

安装路径默认 `~/.market-watch`（不再依赖 `~/.hermes`）；已装在 `~/.hermes` 的会自动沿用旧路径。

## 一、依赖（装之前先看）

| 依赖 | 要求 | 装法 |
|---|---|---|
| Python | **>= 3.8，只用标准库**，不需要 pip | 系统自带 |
| curl | 任意版本 | `apt install curl` / 自带 |
| systemd --user | 用来常驻 | WSL 需 `/etc/wsl.conf` 里 `[boot] systemd=true` 后 `wsl --shutdown` 重启 |
| 推送通道 | 四选一：webhook / telegram / command / 不推 | 见下 |

没有 systemd 也能跑：把 `python3 mkt_ticker.py` 放进 `crontab`（`* * * * *` 每分钟拉起，脚本自己判重）或 `nohup` 常驻。

## 二、安装（先体检，再装）

**第一步永远是体检，不改任何东西**：

```bash
bash install.sh --check
```

输出会逐项告诉你：Python 版本、curl、systemd --user、hermes CLI、**新浪行情源是否可达**、脚本是否已装、服务是否已注册/在跑、配置里已有几个标的、推送通道配没配。退出码：`0` 环境完整、`1` 缺依赖。

**第二步才装**：

```bash
# webhook（钉钉/飞书/企微/Server酱）
bash install.sh --notify webhook --webhook "https://oapi.dingtalk.com/robot/send?access_token=xxx"
# Telegram
bash install.sh --notify telegram --bot-token "123:ABC" --chat-id "456"
# 任意 CLI（{msg} 会被替换成消息内容）
bash install.sh --notify command --command "notify-send '{msg}'"
# Hermes（可选）
bash install.sh --notify hermes --target "weixin:xxxx@im.wechat" --profile xiaomi
# 先只记日志
bash install.sh --notify none
```

**防重复安装**：已装过（服务已注册 + 脚本已就位）时，直接跑 `install.sh` 会打印“已经装过了”并 **以退出码 2 结束，不做任何改动**；确实要覆盖才加 `--force`。

**同机跑多套盯盘**（期货一套、股票一套互不干扰）：

```bash
MKT_UNIT=mkt-stock MKT_DIR=~/mon/stock MKT_CONFIG=~/mon/stock/cfg.json \
  bash install.sh --notify webhook --webhook "..."
```

**第三步加标的**：

```bash
python3 mkt_watch.py --add nf_MA2701 甲醇MA2701
python3 mkt_watch.py --add sh600519 贵州茅台
```

## 三、常用命令

```bash
python3 mkt_watch.py --add CODE NAME   # 加标的（期货自动按近5日高低/昨收建关键位）
python3 mkt_watch.py --list            # 清单
python3 mkt_watch.py --del CODE        # 移除
python3 mkt_watch.py --brief           # 手动看行情（含触发说明）
python3 mkt_watch.py --alert           # 只输出触发项（ticker/cron 调用）
python3 mkt_ticker.py --test           # 推一条测试消息，验证通道
systemctl --user status mkt-ticker     # 服务状态
tail -f ~/.hermes/cache/mkt_ticker.log  # 告警日志
bash install.sh --uninstall            # 卸载
```

## 四、代码格式（新浪接口，必须带前缀）

| 前缀 | 含义 | 例子 |
|---|---|---|
| `nf_` | 期货（含持仓/均价/结算） | `nf_MA2701`、`nf_RB0`（连续）、`nf_SC0` |
| `sh` / `sz` | 个股 | `sh600519`、`sz300750` |
| `s_` | 指数 | `s_sh000001` |

期货字段：`2开 3高 4低 6买一 7卖一 8最新 10昨结 11买一量 12卖一量 13持仓 14成交 27均价`；个股：`1开 2昨收 3最新 4高 5低 8量 9额`；指数：`1最新 2涨跌 3涨跌%`。

## 五、触发规则（默认值都可在配置里按标的覆盖）

| 信号 | 判据 |
|---|---|
| ⚠️ 关键位 | 上破 `levels[].up` / 跌破 `levels[].down`，每个位每天报一次 |
| 🚀 急拉 / 🔻 急跌 | 单窗口涨跌 ≥ `surge_pct`（默认 **0.8%**） |
| 📊 放量 | 本窗口量 > 近 4 窗口均量 × `vol_mult`（默认 2 倍） |
| 💰 持仓异动 | 期货单窗口持仓变化 ≥ `oi_surge`（默认 8000 手），并判定多进/空进/多撤/空回补 |

**只推有动作价值的**：没触发就一句不发，别拿“行情平稳”刷屏——主人对每条推送都在拿真钱对账。

## 六、配置文件

路径 `~/.hermes/cache/mkt_watch.json`（`MKT_CONFIG` 可改）：

```json
{
  "symbols": [
    {"code": "nf_MA2701", "name": "甲醇MA2701",
     "levels": [["3458", 3458, "up"], ["3295", 3295, "down"]],
     "surge_pct": 0.8, "vol_mult": 2.0, "oi_surge": 8000}
  ],
  "push": {"mode": "webhook", "url": "https://...", "profile": "xiaomi", "target": "weixin:..."},
  "sessions": [[[9,0],[11,30]], [[13,0],[15,0]], [[21,0],[23,0]]],
  "trade_weekend": false
}
```

- `push.mode`：`webhook` / `hermes` / `none` / `auto`
- `webhook` 请求体同时带 `text`、`content`、`msgtype+text.content`，钉钉、飞书、企业微信、Server酱、自建服务都能收
- `sessions` 是**北京时间**交易时段，跨境品种自己改

## 七、坑（踩过的）

0. **接口空返回必须当故障，不能当“没行情”**：新浪偶发返回空串，旧写法会 `IndexError` 或直接跳过标的，结果 ticker 一声不响地死了几十分钟——静默失明比报错危险。现行写法：单次抓取包 3 次重试（间隔 0.8s）→ 仍失败回退 5 分钟内缓存并在输出里标「⚠️接口异常，用 N 秒前缓存」→ 连缓存都没有才报一句人话，且同一条故障提示 30 分钟内只推一次，不刷屏。故障路径用 `MKT_URL=http://127.0.0.1:9/dead` 实测过。
1. **必须带 Referer 抓新浪**：`curl -H 'Referer: https://finance.sina.com.cn'`，否则返回空。返回是 **GBK**，要 `decode('gbk','ignore')`。
2. **指数没有 high/low 字段**，个股没有持仓/均价——按 `kind` 分支取，别统一字段名。
3. **买卖一挂单量是秒级噪音**：同一分钟内买/卖挂单比能从 8.0 跳到 0.3，不能当趋势依据；真要判买卖意愿得看主动买/卖（内外盘），免费源拿不到。
4. **推送失败必须入积压队列**：微信/钉钉会话过期时推送会静默丢；本技能会写 `mkt_pending.txt`，连通后自动补发（实测丢过两次信号才加的）。
5. **关键位别写死在代码里**：写进配置的 `levels`，行情走一段就 `--add` 重设或手改配置；过期点位比没有点位更害人（曾把强平线 3402 挂了两周，实际早已 3659）。
6. **收盘后别让它空转**：`sessions` 只覆盖交易时段，休市段脚本自动静默；但要盘后汇报，另配小结脚本，不要让 ticker 硬跑。
7. **不要用 agent 写定时汇报**：prompt 里的“手数/成本/强平线”会过期且没人改；要产出内容就用脚本算好再直发。

## 九、发布给别人用

把整个技能目录打包即可，里面已包含全部代码与安装脚本：

```bash
cd ~/.hermes/profiles/<profile>/skills/finance && tar czf market-watch.tar.gz market-watch/
```

对方解包后：

```bash
bash scripts/install.sh --check                                    # ① 先体检
bash scripts/install.sh --notify webhook --webhook "<机器人地址>"  # ② 确认无坑再装
python3 ~/.hermes/scripts/mkt_watch.py --add nf_MA2701 甲醇MA2701   # ③ 加标的
```

**对方环境需要**：Python 3.8+（无第三方包）、curl、能访问 `hq.sinajs.cn`；要常驻再加 systemd --user 或 cron。

**不要帮别人绑我的推送**：`push.target` 是每人自己的，`install.sh` 默认不填就不推，避免把别人的行情发到我这。

**给别人写文档时把 `--check` 放在第一步**：对方机器可能早装过、可能新浪源被代理挡住，盲装会重复装服务或白装一套推不出去的。

## 八、扩展：加一层“反手/异动”判据

单标的专用判据（例如期货“跌到均价-X + 持仓由减转增”）建议**写在独立脚本**里，只在本类品种用，不要塞进通用配置——回测过的阈值和品种强相关，套到别的品种上就是噪音。本例见 `methanol-multi-factor-watch` 技能。
