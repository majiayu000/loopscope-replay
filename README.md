# LoopScope

**Replay a Codex or Claude Code session in a single offline HTML file.**

[Try the interactive demo](https://majiayu000.github.io/loopscope-replay/) · [Watch the video](https://majiayu000.github.io/loopscope-replay/LoopScope-en.mp4) · [Download the skill](https://majiayu000.github.io/loopscope-replay/LoopScope.zip) · [中文说明](#中文说明)

A CSV importer passes its test. The delivery note still loses a newline. [Open step 9](https://majiayu000.github.io/loopscope-replay/replay.html#step=9) to see exactly what the first check missed.

[![LoopScope showing the failed assertion, the parser edit and a successful rerun](docs/preview.png)](https://majiayu000.github.io/loopscope-replay/)

## Try it in 30 seconds

1. Open the [full replay](https://majiayu000.github.io/loopscope-replay/replay.html) and click **Play highlights**. The four selected steps show an initial pass, a stricter assertion, a code edit and the same command running again.
2. Click **All steps** to inspect everything around the fix. Pick a bar to see the corresponding call, elapsed time, input tokens and cache reads.
3. Choose **Export stats** to save a PNG with counts, duration and token volumes. No prompts, paths or code appear on the card.

Both bundled examples use fictional data. They run in your browser without an account or a log upload.

## Install

Use Python 3.9+ on macOS or Linux. The runtime uses the Python standard library.

```sh
git clone --single-branch https://github.com/majiayu000/loopscope-replay.git
cd loopscope-replay
python3 install.py --dry-run
python3 install.py
```

You can also extract the [smaller ZIP](https://majiayu000.github.io/loopscope-replay/LoopScope.zip) and run the two Python commands inside the LoopScope folder.

The installer creates symlinks in `~/.codex/skills`, `~/.claude/skills` and `~/.agents/skills`. Existing installations elsewhere are skipped. Keep the installation folder in place. Run `python3 install.py --uninstall` from that folder to remove the links it created.

## Ask your agent

> Use LoopScope to replay my last session. Show the failed test, what changed after it and which checks ran again.

Select the session you want to explain. The skill extracts a structured run, asks the agent to annotate it, checks the article and produces one HTML file. Open it locally or jump to a step with a fragment such as `#step=9`.

- **Evidence.** The player detects common test commands, links recorded edits and marks missing results. When Codex records a working directory, matching reruns must also agree on that directory. Commands with hidden arguments cannot establish an exact rerun. A matching command does not establish identical coverage. Wrappers may be missed.
- **Usage.** Input, output and cache details come from available log fields. Cost estimates use a dated price snapshot and may differ from your bill. Cache miss explanations can be inferences.
- **Privacy.** Local scripts extract, validate and render data. Your agent may send redacted input to its model provider. Automatic checks cannot detect every sensitive detail. Review your files before sharing them. Complete replays embed prompts, command output and code changes.

## Develop

```sh
python3 -m unittest discover -s tests
python3 site/build.py
```

The [site guide](site/README.md) covers the browser tests, synthetic fixtures and static build. See the [skill instructions](plugins/loopscope/skills/loopscope/SKILL.md) for the replay format.

## 中文说明

LoopScope 把一次 Codex 或 Claude Code 会话做成可逐步查看的离线网页。打开[中文回放](https://majiayu000.github.io/loopscope-replay/replay-zh.html)，点击「只看关键步骤」，就能从一次测试失败追到代码修改和复测。也可以[观看中文演示视频](https://majiayu000.github.io/loopscope-replay/LoopScope-zh.mp4)。

解压安装包，在固定目录执行 `python3 install.py`。然后对 Agent 说「用 LoopScope 复盘我最近一次会话」。完整回放里有日志片段，撰写解说的 Agent 可能将脱敏材料发给模型服务。分享前请检查内容，或仅导出统计图。

[MIT License](LICENSE)
