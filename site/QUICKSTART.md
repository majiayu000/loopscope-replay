# LoopScope v0.1.0

Turn a Codex or Claude Code session into an annotated HTML replay. Each step links its explanation to recorded commands and edits. The timeline shows token volumes and the player can jump between a failed test and the next check.

[Website](https://majiayu000.github.io/loopscope-replay/) · [Source](https://github.com/majiayu000/loopscope-replay)

## Explore first

Open [the English demo](examples/csv-replay-en/index.html) or [中文演示](examples/csv-replay/index.html) in a browser. Both examples are fictional. No account or network connection is required.

Choose **Play highlights** to see a row count pass, a stricter check fail, a parser edit and the same command run again. An identical command does not prove identical coverage. The player labels different commands and missing results separately.

## Install the skill

Use Python 3.9 or later on macOS or Linux. Extract the ZIP to a permanent folder, open a terminal in the folder containing this README and run the following commands.

    python3 install.py --dry-run
    python3 install.py

The installer links this folder's skill into the Claude Code, Codex and .agents skill directories. It skips existing installations that point elsewhere. Keep this folder in place. To remove only these links, run `python3 install.py --uninstall` from this folder.

## Replay a session

Ask your agent to “Use LoopScope to replay my last session.” Choose a session you are comfortable processing. The local scripts extract the data, check the article and render the page. Your agent may send the redacted material to its model provider and use your account quota to write the explanation.

Open the resulting HTML locally. It contains prompts, outputs and code changes. Automated checks cannot catch every sensitive detail. Read the complete file before sharing it, or use **Export stats** to generate a PNG with counts, duration and token volumes only.

## 中文说明

打开 [中文模拟回放](examples/csv-replay/index.html) 即可离线体验。解压到固定目录后，在此目录运行上面的安装命令。然后在 Codex 或 Claude Code 中说「用 LoopScope 复盘最近一次会话」。完整 HTML 含日志片段，解说过程可能将脱敏后的内容发给你使用的模型服务。分享统计时可以只导出 PNG。

## License

MIT. See [LICENSE](LICENSE).
