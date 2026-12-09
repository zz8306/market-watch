# AGENTS.md — 行情盯盘

本目录是一个**独立的行情监控工具**（纯 Python 标准库 + bash），不依赖任何 Agent 框架。

## 你要做的事

当用户说「盯一下 XXX」「跌破 YYY 提醒我」「这个票异动告诉我」时：

1. 先跑 `bash install.sh --check` 看环境与是否已装，**不要盲目安装**。
2. 未安装时再跑 `bash install.sh --notify <mode> ...`（mode 见 README）。
3. 用 `python3 mkt_watch.py --add <代码> <名称>` 加标的，代码前缀：`nf_` 期货、`sh`/`sz` 个股、`s_` 指数。
4. 用 `python3 mkt_watch.py --brief` 确认能拿到行情再结束任务。

## 硬规矩

- 关键位必须写进 `config.json` 的 `levels`，每次行情变化后重设；过期点位比没有点位更害人。
- 不要用大模型 prompt 生成定时汇报：阈值和持仓数据要由脚本算，模型只负责解释。
- 推送失败会自动入 `pending.txt` 并在连通后补发；不要自己重写重试逻辑。
- 这个工具不需要联网搜索，也不需要读取用户其他文件。
