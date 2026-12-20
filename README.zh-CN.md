# Blockrap

> **让 Claude 学会在 Minecraft 里建造。** Blockrap 提供 11 项技能，适用于 Claude Code 和任何能读取 `SKILL.md` 文件的智能体。你可以设计建筑，将设计编译成 Java 版数据包或基岩版行为包，直接在自己的服务器上建造，还能修复、合并或转换基岩版附加包和世界。具体操作由一个无需第三方依赖的小型 Python 工具包完成，每次建造都经过校验，结果可以复现。项目采用 MIT 许可证。

[![CI](https://github.com/jindox/blockrap/actions/workflows/ci.yml/badge.svg)](https://github.com/jindox/blockrap/actions/workflows/ci.yml)

**为什么值得一试**

- **统一入口。** `blockrap` 技能会先问清几个关键问题（Java 版还是基岩版、具体版本号、已有的内容），再选择合适的专项技能。各项技能都遵循同一套流程，依次完成设计、建造、检查、交付和备份。
- **先校验，再生成命令。** 建造从一份小巧的 JSON 建筑蓝图开始。程序会先校验蓝图，再将其编译成你能直接读懂的 `fill` 和 `setblock` 命令。这样既能避免手敲几百条命令时出现的拼写错误，也不会混用两个版本的方块名称。
- **两个版本都支持。** 同一份建筑蓝图可以生成 Java 版数据包和基岩版行为包。另有专门处理基岩版附加包、世界和命令方块的技能。
- **从设计上保障安全。** 建筑蓝图只包含数据，程序绝不会执行蓝图本身。实时建造仅限本机，且会先试运行。安装第三方技能前，可以用 `blockrap-audit` 技能进行检查。
- **纯 Python 实现。** 工具包只使用标准库，支持 Python 3.9 至 3.13，并通过 GitHub Actions 在 Linux、Windows 和 macOS 上测试。基岩版技能中的少数脚本需要 numpy 或 Pillow，相应的技能页面都有说明。
- **容易上手。** 项目提供适合新手的小任务。想在十分钟内完成第一次贡献，请参阅 [贡献指南](CONTRIBUTING.md)。

> **当前状态为 alpha 版（0.1.0）。** 工具包有完整的单元测试，在 Python 3.9 至 3.13 上均已通过。基岩版技能中的大多数脚本也有单元测试。生成的包**尚未在游戏中运行过**，脚本也尚未在实际工具生成的文件或真实世界存档上测试过。各项技能已通过结构检查，但尚未用多种实际请求进行广泛测试。[查看哪些内容已经验证、哪些尚未验证](docs/COMPATIBILITY.md)。
>
> **本项目并非 Minecraft 官方产品，未经 Mojang 或 Microsoft 认可，也与这两家公司无关。** 详见 [法律声明](docs/LEGAL.md)。
>
> 本项目在 AI 助手（Claude）的协助下编写。请先阅读代码，再判断是否可信。各部分内容的来源见 [来源说明](docs/PROVENANCE.md)。

[英文原文](README.md) · [العربية](README.ar.md)

## 安装技能

**通过 Claude Code 插件安装**（一次安装全部 11 项技能）

```bash
claude plugin marketplace add jindox/blockrap
claude plugin install blockrap@blockrap
```

在会话中也可以依次输入 `/plugin marketplace add jindox/blockrap` 和 `/plugin install blockrap@blockrap`。安装后，技能会以 `blockrap:blockrap`、`blockrap:blockrap-build` 等名称显示。和安装其他程序一样，安装技能前请先阅读其内容。

**手动安装。** 从 [skills/](skills/README.md) 中将需要的文件夹复制到 `~/.claude/skills/`（所有项目可用）或 `.claude/skills/`（仅当前项目可用）。其他智能体只要能读取包含 `SKILL.md` 的文件夹，也能使用这些技能。运行 `python3 scripts/package_skills.py` 可将每项技能分别打包成一个扩展名为 `.skill` 的 ZIP 压缩包。

建造类技能会调用 `blockrap` 命令。无需安装即可使用，入口技能说明了 Claude 如何从克隆到本地的仓库运行该命令。安装方法见下文的“技能背后的工具包”。

## 可以让 Claude 做什么

安装技能后，直接说出你的需求即可。例如：

| 你说 | Claude 会怎么做 |
|---|---|
| “帮我在 Java 版世界里建一座小型石制瞭望塔。” | 入口技能会把任务交给设计和建造技能。你会拿到一个数据包和运行它的命令。 |
| “把它建在我世界的 100 64 -200，先让我看看会执行哪些操作。” | `blockrap-live` 会先试运行，提醒你备份，然后在本机通过 RCON 发送建造命令。 |
| “照着这张图，给我的基岩版世界建一座大城堡。” | `blockrap-bedrock-architect` 会生成一个经过校验的 `.mcaddon` 文件，并附上预览图。 |
| “我的基岩版世界里有几百个命令方块，玩起来很卡。” | `blockrap-bedrock-commandblocks` 会给命令方块分类，把持续运行的命令转成函数。 |
| “安装这个技能安全吗？” | `blockrap-audit` 会扫描该技能，扫描时不会执行任何内容。 |

## 11 项技能

从名称就能看出技能的类型。所有技能的名称都以 `blockrap` 开头，后面的第一个词说明用途。以 `blockrap-bedrock-…` 命名的技能都适用于基岩版。

**入门、设计与建造**

| 技能 | 用途 | 适用版本 |
|---|---|---|
| [blockrap](skills/blockrap/SKILL.md) | 从这里开始，按统一的流程和安全规则将请求交给合适的技能 | 两者均可 |
| [blockrap-design](skills/blockrap-design/SKILL.md) | 利用比例、方块搭配和现成的步骤模板，让建筑在符合规范的基础上更美观 | 两者均可 |
| [blockrap-build](skills/blockrap-build/SKILL.md) | 将建造构想写成 JSON 建筑蓝图，校验后编译成 Java 版数据包或基岩版行为包 | 两者均可 |
| [blockrap-live](skills/blockrap-live/SKILL.md) | 通过 RCON 在自己的 Java 版世界中实时建造，仅限本机，先试运行 | Java 版 |

**基岩版专项技能**

| 技能 | 用途 | 适用版本 |
|---|---|---|
| [blockrap-bedrock-architect](skills/blockrap-bedrock-architect/SKILL.md) | 设计大型建筑或根据图片建造，生成经过校验的 `.mcaddon` 文件并附上预览图 | 基岩版 |
| [blockrap-bedrock-addon](skills/blockrap-bedrock-addon/SKILL.md) | 制作、修复、合并和优化基岩版附加包，包括优化 FPS 和 TPS | 基岩版 |
| [blockrap-bedrock-commandblocks](skills/blockrap-bedrock-commandblocks/SKILL.md) | 将命令方块中的命令转换成 `.mcfunction` 文件，并配备分时调度器 | 基岩版 |
| [blockrap-bedrock-city](skills/blockrap-bedrock-city/SKILL.md) | 规划并生成布局有序的大型城市，直接写入基岩版区块数据 | 基岩版 |
| [blockrap-bedrock-world](skills/blockrap-bedrock-world/SKILL.md) | 用纯 Python 离线读取、检查和编辑基岩版世界存档 | 基岩版 |
| [blockrap-bedrock-import](skills/blockrap-bedrock-import/SKILL.md) | 将 Java 版建筑文件（`.litematic`、`.bp`、`.schem`、`.nbt`）导入基岩版世界 | Java 版转基岩版 |

**安全**

| 技能 | 用途 | 适用版本 |
|---|---|---|
| [blockrap-audit](skills/blockrap-audit/SKILL.md) | 安装或发布前，检查技能、插件或 ZIP 压缩包是否存在安全和隐私问题 | 不限 |

各项技能可以协同工作。每项技能的末尾都有一份简短清单，列出适合在之前、同时和之后使用的其他技能。只要说“在我的基岩版世界里建一座城堡”，技能就会依次完成设计、建造并写入世界存档，无需你逐步指定。项目各部分的来源见 [来源说明](docs/PROVENANCE.md)。[路线图](docs/ROADMAP.md) 列出了后续技能的构想，你也可以在那里提出新技能需求。

## 技能背后的工具包

建造类技能使用一个小巧的命令行工具 `blockrap`。它由三部分组成，无需第三方依赖，只需要 Python 3.9 或更高版本。

| 组件 | 功能 | 命令 |
|---|---|---|
| 建筑蓝图编译器 | 校验 JSON 建筑蓝图，生成数据包（Java 版）、行为包（基岩版）或 Java 版结构文件（`.nbt`、`.schem`） | `blockrap validate`、`stats`、`compile`、`structure` |
| 实时建造 | 通过 RCON 将建造命令发送到你自己的 Java 版服务器，仅限本机 | `blockrap send` |
| 技能审计 | 扫描技能、插件和 ZIP 压缩包，过程中不会执行其中的内容 | `blockrap audit` |

### 安装命令行工具

```bash
git clone https://github.com/jindox/blockrap
cd blockrap
python3 -m pip install .
```

也可以免安装运行，在项目目录中执行 `python3 -m blockrap --help` 即可。

### 快速上手

```bash
blockrap example cottage > cottage.json
blockrap validate cottage.json
blockrap compile cottage.json -o out --target java --zip
```

1. **备份你的世界。**
2. 将 `out/cottage_datapack` 文件夹（或 `.zip` 压缩包）放入世界存档的 `datapacks` 文件夹，然后运行 `/reload`。
3. 确保已开启作弊，在平地上选好建造起点并站在那里。
4. 运行 `/function blockrap:cottage`。

如果使用基岩版，请指定 `--target bedrock --zip`，打开 `.mcpack` 文件，在你的世界中启用该行为包，再运行 `/function blockrap/cottage`。建筑的位置以你站立的地点为基准，x 向东增大，y 向上增大，z 向南增大。

数据包的内容都是纯文本。打开 `out/cottage_datapack/data/blockrap/function/cottage.mcfunction`，就能看到游戏执行的命令。开头两行是注释，接下来的几行如下：

```text blockrap-output cottage
fill ~ ~ ~ ~8 ~ ~6 minecraft:oak_planks
setblock ~4 ~ ~3 minecraft:glowstone
fill ~1 ~1 ~1 ~7 ~4 ~5 minecraft:air
```

`~` 表示“相对于你站立的位置”。除了这个文件，数据包里只有一份简短的 `README.txt` 和一个 `pack.mcmeta` 文件。

### 建筑蓝图示例

建筑蓝图只包含数据，其中的内容绝不会被当作代码执行。下面是一间小木屋的蓝图：

```json
{
  "schema": "blockrap/1",
  "name": "Hut",
  "description": "A tiny hut. Stand at its south-west corner.",
  "palette": { "wall": "minecraft:oak_planks", "roof": "minecraft:spruce_planks" },
  "steps": [
    { "op": "box", "from": [0, 0, 0], "to": [4, 3, 4], "block": "wall", "mode": "hollow", "inside": "air" },
    { "op": "clear", "from": [2, 1, 0], "to": [2, 2, 0] },
    { "op": "pyramid", "from": [-1, 4, -1], "to": [5, 4, 5], "block": "roof" }
  ]
}
```

可用的步骤有 `fill`、`box`、`set`、`clear`、`cylinder`、`sphere`、`pyramid` 和 `repeat`。如果蓝图有误，`blockrap validate` 会一次列出所有问题，并用 `$.steps[2].to` 这样的路径标明出错位置。完整格式见 [建筑蓝图参考文档](skills/blockrap-build/references/blueprint-format.md)，[`examples/`](examples/README.md) 中还有三个完整的建筑示例。

### 改用结构文件建造（仅限 Java 版）

```bash
blockrap structure cottage.json -o out
blockrap structure cottage.json -o out --format schem
```

第一条命令生成 `out/cottage.nbt`，这是原版结构文件，可用结构方块或 `/place template` 命令加载。第二条命令生成 `out/cottage.schem`，这是 WorldEdit 使用的建筑文件。工具会显示应将文件复制到哪里，以及用哪条命令加载文件，确保建筑的位置与使用数据包时一致。这些文件已通过单元测试，但**尚未在游戏中加载过**。详见 [建造技能](skills/blockrap-build/SKILL.md)。

### 在自己的服务器上实时建造（仅限 Java 版）

```bash
blockrap send cottage.json --origin 100 64 -200
```

这条命令只会**试运行**，显示计划执行的操作，不发送任何命令。加上 `--yes` 才会实际发送。工具遵循以下规则：

- 由于 RCON 不加密，只与本机（`127.0.0.1`）通信。
- 从环境变量 `BLOCKRAP_RCON_PASSWORD` 读取密码，或提示你输入密码并隐藏输入内容，绝不从命令行参数读取密码。
- 不提供直接发送任意命令的模式。只能发送由校验通过的建筑蓝图生成的 `fill` 和 `setblock` 命令（在下界或末地会在这些命令前加上 `execute in <dimension> run`）。

设置步骤和完整的安全机制见 [`skills/blockrap-live`](skills/blockrap-live/SKILL.md)。基岩版服务器不支持 RCON，请使用行为包建造。

### 安装前检查技能

```bash
blockrap audit path/to/skill-or-zip --min-severity medium
```

审计工具读取文件和压缩包时，**不会执行其中的内容，也不会将文件解压到磁盘**。它会查找密钥等敏感信息、通过管道将下载内容直接交给 Shell 执行的安装命令、隐藏的 Unicode 字符、提示注入语句、有风险的 GitHub 工作流设置、主目录路径等个人信息，以及你自己列出的词（例如真实姓名）。即使报告未发现问题，也**不能**证明安装是安全的。工具只能识别特定模式，你仍需阅读要安装的内容。本项目的审计过程见 [docs/AUDIT.md](docs/AUDIT.md)。

## 安全设计

| 风险 | Blockrap 的应对措施 |
|---|---|
| 建筑蓝图向包中夹带额外命令 | 方块 ID 必须符合严格的格式要求。禁止使用空格、分号、花括号、`..` 和不可见字符。 |
| 建筑蓝图过大或嵌套过深 | 严格限制文件大小、步骤数、重复操作的嵌套深度、坐标范围和方块放置总次数。 |
| 生成的包覆盖目录外的文件 | 写入前检查文件名。拒绝绝对路径、`..` 和指向目录外的符号链接。目标目录已有文件时，必须指定 `--force`。 |
| 压缩包攻击扫描器 | 在内存中读取压缩包，拒绝路径遍历、符号链接和 ZIP 炸弹。 |
| 实时建造出错 | 默认先试运行，限制命令数量，拒绝连接远程主机，每一步都提醒你备份。 |

表中每一项都有对应的测试。详见 [SECURITY.md](SECURITY.md)。

## 项目结构

```text
skills/          eleven skills for AI assistants (start with skills/blockrap)
.claude-plugin/  plugin and marketplace files, so Claude Code can install the skills
blockrap/        the Python toolkit (blueprint, geometry, emit, packs, rcon, cli, audit/)
examples/        three blueprints, and community/ for builds shared by other people
tests/           unit tests
tools/           developer checks (skill structure, copied-text finder)
docs/            roadmap, audit notes, provenance, compatibility, privacy, legal
```

## 开发

```bash
python3 -m unittest discover -s tests -t .
python3 tools/check_skills.py
blockrap audit . --exclude "tests/*"
```

请先阅读 [CONTRIBUTING.md](CONTRIBUTING.md)。开头介绍了几种无需编写代码的贡献方式，包括分享建筑、记录在游戏中观察到的情况，或翻译本页。发现安全问题时，请按 [SECURITY.md](SECURITY.md) 中的说明私下报告，请勿提交公开 Issue。

## 许可证

[MIT](LICENSE)。版权所有 (c) 2026 jindox。Minecraft 是 Mojang Synergies AB 的商标。本项目与该公司无关联。
