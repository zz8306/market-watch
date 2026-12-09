# 各 Agent 框架接入方式

工具本体与框架无关，差别只在「怎么让 Agent 知道有这个东西」。把 `templates/` 里的文件放到对应位置即可。

## 1. Claude Code

```bash
cp templates/AGENTS.md ./CLAUDE.md          # 或追加到已有 CLAUDE.md
# 也可做成原生 skill：
mkdir -p .claude/skills/market-watch && cp SKILL.md .claude/skills/market-watch/SKILL.md
```

## 2. Cursor

```bash
mkdir -p .cursor/rules && cp templates/cursor-rule.mdc .cursor/rules/market-watch.mdc
```

## 3. Codex / OpenCode / Gemini CLI / OpenClaw 等读 AGENTS.md 的

```bash
cp templates/AGENTS.md ./AGENTS.md          # 放在项目根或 ~/.config/<工具>/ 对应位置
```

## 4. 不是 Agent，纯人用

直接看 `templates/README.md`，三条命令就能跑起来，不需要任何模型。

## 5. 用 cron 代替 systemd（macOS / 无 systemd 的容器）

```bash
( crontab -l 2>/dev/null; echo "* * * * * $(command -v python3) $PWD/mkt_ticker.py >/dev/null 2>&1" ) | crontab -
```

macOS 用 `launchd` 或 `brew services` 起同一个 `mkt_ticker.py` 也行，脚本本身是跨平台的（除了 install.sh 的服务安装部分）。

## 推送通道对照

| 目标 | 配置 |
|---|---|
| 钉钉 / 飞书 / 企微 / Server酱 | `--notify webhook --webhook <地址>` |
| Telegram | `--notify telegram --bot-token <token> --chat-id <id>` |
| 任意 CLI / 邮件 / 自建 | `--notify command --command "your-cli '{msg}'"` |
| Hermes（可选） | `--notify hermes --target <会话> --profile <profile>` |
| 只记日志 | `--notify none` |
