# optivibe-mcp（中文简介）

[English](README.md) | 中文

[![PyPI](https://img.shields.io/pypi/v/optivibe-mcp)](https://pypi.org/project/optivibe-mcp/)
[![Python](https://img.shields.io/badge/python-%E2%89%A53.11-blue)](https://pypi.org/project/optivibe-mcp/)
[![License](https://img.shields.io/badge/license-Apache--2.0-blue)](LICENSE)
[![tests](https://github.com/chuang44-tiff/optivibe-mcp/actions/workflows/tests.yml/badge.svg?branch=main)](https://github.com/chuang44-tiff/optivibe-mcp/actions/workflows/tests.yml)
[![Downloads](https://static.pepy.tech/badge/optivibe-mcp/month)](https://pepy.tech/project/optivibe-mcp)
[![MCP Registry](https://img.shields.io/badge/MCP%20Registry-listed-blue)](https://registry.modelcontextprotocol.io/v0/servers?search=io.github.chuang44-tiff/optivibe-mcp)
[![optivibe-mcp MCP server](https://glama.ai/mcp/servers/chuang44-tiff/optivibe-mcp/badges/score.svg)](https://glama.ai/mcp/servers/chuang44-tiff/optivibe-mcp)

**用 AI 智能体做光学设计。** optivibe-mcp 为 Claude Code 等编程智能体提供一套调用 Zemax OpticStudio 的类型化工具，
以及一组技能（skills），引导一个镜头从初始结构出发，经过选玻璃，完成基于实际加工（as-built）的公差分析。本项目仍处于实验阶段。

![在运行查看器中回放的一次设计：设计要求、优化过程、子代理审查已保存的镜头、保留的最佳结果，然后是玻璃与公差阶段](doc/run-viewer/run-viewer.gif)

*在运行查看器中回放：智能体把一个 60× 物镜改成 10× / NA 0.45 物镜，子代理审查它保存的每个镜头，最后完成选玻璃并做公差分析。
更新的演示：[无人值守的智能体端到端设计五个镜头，再评判其实际加工良率](demos/demo-0-2-8/README.md)（英文）。*

![智能体根据一份书面设计要求、没有初始镜头，设计出一个 16 mm f/2.8 机器视觉镜头，在运行查看器中回放](doc/run-viewer/one-shot-mv16.gif)

*一份设计要求，没有初始镜头：用于 500 mm 处 PCB 检测、1.1 英寸传感器的 16 mm f/2.8 机器视觉镜头，一次无人值守运行，用时 93 分钟。
保留的最佳结果（7 片透镜，一个非球面）满足设计要求中的全部名义指标。按实际加工评判（目标 80 %）：在设计要求指定的高精度相机级公差表上为 97.2 %，
在智能体从未见过、且评判规则不同的较宽松相机级公差表上为 60.1 %。详见 [0.2.8 演示](demos/demo-0-2-8/README.md)（英文）。*

| | |
|---|---|
| **类型化工具** | 96 个 OpticStudio 操作，以 MCP 工具形式提供，每个都返回回读值而不是抛出异常 |
| **审查子代理** | 查看已保存镜头的布局图和像差图，并向智能体提出建议 |
| **选玻璃** | 找出承担色差的元件，并以对照组为基准试换玻璃 |
| **公差** | 模拟实际加工良率（as-built yield），并有一个技能可降低成品镜头的公差灵敏度 |
| **运行查看器** | 一个本地网页，跟随智能体的工作实时显示运行过程 |
| **演示** | “演示”表中的每个演示都附带设计要求和镜头文件，以及一个可重新测量结果的脚本 |

**欢迎试用：** 用你自己的镜头试一试，并[告诉我们](#欢迎参与)哪些好用、哪些不好用。

## 安装：Claude Code 插件（推荐）

一个插件就包含服务器、技能、子代理和 Hooks，无需克隆仓库，也无需建虚拟环境。需要 Windows、PATH 中的
[uv](https://docs.astral.sh/uv/)，以及一个拥有 ZOS-API 授权的 OpticStudio。

```powershell
claude plugin marketplace add https://github.com/chuang44-tiff/optivibe-mcp
claude plugin install optivibe@optivibe
uvx --python 3.11 --from optivibe-mcp==0.2.9 python -m optivibe_reference.build_data --probe
```

第一次启动会下载 Python 3.11 和软件包（约 20 秒，需要联网）；之后启动约一秒。最后一行从你自己的 OpticStudio
安装中一次性生成参考数据（会短暂打开 OpticStudio）。用 pip 安装、其他 MCP 客户端以及更多细节，请见英文
[README](README.md#quick-start) 和 [doc/INSTALL.md](doc/INSTALL.md)。

**本项目只发布代码。** 不包含任何厂商数据（材料库/玻璃库、手册文本、优化操作数说明）；这些数据需由你在自己的机器上，从正版
OpticStudio 安装生成。

## 试一试

注册好服务器后，可以这样问你的智能体（中文提问也可以）：

- *"为一个复消色差双胶合透镜选几组玻璃配对，并说明各自的取舍。"*（只用参考数据，不需要 OpticStudio）
- 在克隆的仓库中：*"加载 demos/seeds/seed_BEST_apo60x.zmx，报告它的一阶光学性能并绘制布局图。"*

## 自建你的技能

自带的技能是模板，而不是固定流程。同一个技能在不同的 Claude 模型上（例如 Opus 4.8、5 和 5.5）会让智能体表现得不一样，
所以在一个模型上调好的技能，未必适合你用的模型。建议分两步：

1. **先试用自带的技能**，在你自己的镜头上看看智能体的用法。
2. **再针对你的任务微调**：复制最接近的那个技能，按你的设计和你使用的模型调整其中的规则、目标和检查。

## 欢迎参与

现在项目最需要的是用户，而不是新功能。每一份反馈都会让下一个版本更好：

- **用你自己的镜头试一试**，然后[提一个 issue](https://github.com/chuang44-tiff/optivibe-mcp/issues/new/choose)：
  智能体哪里做对了、哪里出了错、哪个工具结果让你意外。用中文写也没问题。
- **用的是其他 OpticStudio 版本或授权级别？** 无论能否运行，`python -m optivibe_doctor --engine` 的输出都很有用。
- **分享你为自己任务调好的技能。** 欢迎提交 pull request，或在
  [Discussions](https://github.com/chuang44-tiff/optivibe-mcp/discussions) 里说说你改了什么。

请不要在 issue 或 pull request 中粘贴厂商数据（材料库/玻璃库条目、手册文本、优化操作数说明）。详见
[CONTRIBUTING.md](CONTRIBUTING.md)（英文）。

## 状态与许可

实验性、早期阶段，按原样提供。目前只在 Windows 上的 OpticStudio 2025 R1 上开发和测试过，其他版本未经验证。
许可证为 Apache License 2.0（[LICENSE](LICENSE)、[NOTICE](NOTICE)）。optivibe-mcp 只驱动你自己的正版 OpticStudio，
与 Ansys/Zemax 无从属关系，也未获得其认可。

两者不一致时，以英文 [README](README.md) 为准。
