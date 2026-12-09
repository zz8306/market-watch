# market-watch — 按代码盯行情并推送异动

纯 Python 标准库 + bash，**不绑定任何 Agent 框架**，也能完全手动用。

## 这是什么

给一个股票/期货/指数代码，它每 10 秒拉一次行情，只在下面四类事发生时推你一条消息，其余时间完全安静：

- 关键位被上破 / 跌破
- 急拉急跌（默认单窗口 ≥0.8%）
- 放量（> 近 4 窗口均量 2 倍）
- 期货持仓异动（≥8000 手，并判断多进/空进/多撤/空回补）

## 快速开始（3 步，每步都可单独验证）

```bash
# ① 体检：不改任何东西，只告诉你环境缺什么、是不是已经装过
bash install.sh --check

# ② 安装（推送通道任选一种）
bash install.sh --notify webhook  --webhook "https://oapi.dingtalk.com/robot/send?access_token=xxx"
bash install.sh --notify telegram --bot-token "123:ABC" --chat-id "456"
bash install.sh --notify command  --command "notify-send '{msg}'"   # 接任何 CLI
bash install.sh --notify none                                        # 只写日志

# ③ 加标的
python3 mkt_watch.py --add nf_MA2701 甲醇MA2701
python3 mkt_watch.py --add sh600519 贵州茅台
```

已装过时重复执行安装会直接跳过（退出码 2），要覆盖加 `--force`。

## 代码格式

| 前缀 | 类型 | 例子 |
|---|---|---|
| `nf_` | 国内期货 | `nf_MA2701`、`nf_RB0` |
| `sh` / `sz` | A 股个股 | `sh600519`、`sz300750` |
| `s_` | 指数 | `s_sh000001` |

## 依赖

- Python >= 3.8（**不需要 pip 安装任何包**）
- curl
- 常驻方式二选一：`systemd --user`（install.sh 自动装）或 cron（每分钟拉起）
- 能访问 `hq.sinajs.cn`

## 配置

`config.json`（位置见 `bash install.sh --check` 输出的路径）：

```json
{
  "symbols": [
    {"code": "nf_MA2701", "name": "甲醇MA2701",
     "levels": [["3458", 3458, "up"], ["3295", 3295, "down"]],
     "surge_pct": 0.8, "vol_mult": 2.0, "oi_surge": 8000}
  ],
  "push": {"mode": "webhook", "url": "https://..."},
  "sessions": [[[9,0],[11,30]], [[13,0],[15,0]], [[21,0],[23,0]]]
}
```

`sessions` 是北京时间交易时段，非交易时段自动静默；外盘/加密品种自行改时段。

## 命令

```bash
python3 mkt_watch.py --list           # 当前盯什么
python3 mkt_watch.py --brief          # 手动看一次行情
python3 mkt_watch.py --del CODE       # 移除
python3 mkt_ticker.py --test          # 推一条测试消息，验证通道
bash install.sh --uninstall           # 卸载
```

## 许可

MIT。自用、改、二次分发都行。
