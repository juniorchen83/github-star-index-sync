# github-star-index-sync

`github-star-index-sync` 是一个用于整理 GitHub Star 索引的 skill。

当你使用“GitHub Integration”这个 Obsidian 插件将星标项目同步到本地知识库后，`github-star-index-sync` 会读取星标项目资料，结合原仓库 README 和 GitHub 元数据，生成一份按需求与用途组织、便于搜索和比较的 GitHub Star 索引。

索引会展示项目定位、辨识度特点、适用场景、检索关键词、拥有者和 Star 数，并用“分类 → 用途组 → 项目”三级结构聚拢用途相近的项目。

这个仓库保存的是 skill 的源码、运行资产和测试，适合直接从 GitHub 安装、维护和发布。

## 主要功能

- 增量更新星标项目索引
- 重新生成整个索引
- 用一级分类和二级用途组聚拢同类项目
- 生成项目定位、核心特点、适用场景和中文检索关键词
- 展示项目拥有者和 GitHub Star 数，但保持项目名排序
- 用显式层级标签和专用 Obsidian CSS 区分分类、用途组与项目
- 拥有者或 Star 数单独变化时直接更新元数据，不触发 AI 摘要
- 通过用户确认后调整分类、用途组或既有项目归属
- 修正某个项目的定位或特点
- 配置默认的 Obsidian vault
- 检查 skill 是否安装正常

## 适用场景

- 你已经在 Obsidian 里维护 GitHub Star 笔记
- 你想把星标项目整理成可读索引
- 你需要按需求检索和比较用途相近的 Star 项目
- 你想用 Codex 或 Claude Code 自动化整理星标资料

## 运行原则

- `github-star/*.md` 视为只读输入，不要直接修改
- 定位、特点和适用场景优先根据 README 证据生成
- 证据不足时，不要硬猜，分别保留“项目定位无法确认”“核心特点无法确认”或“适用场景无法确认”
- 分类、用途组及既有项目归属发生变化前必须由用户确认
- 拥有者或 Star 数变化不触发 AI 重新总结
- 同一用途组内始终按项目名排序，拥有者和 Star 数不参与排序
- 专用 CSS 只作用于带有 `github-star-index` 页面类的索引，不改变其他笔记
- 涉及 GitHub token 时，不要把 token 写进仓库文件

## 仓库结构

```text
github-star-index-sync-repo/
├── README.md
├── LICENSE
└── skills/
    └── github-star-index-sync/
        ├── SKILL.md
        ├── assets/
        │   └── github-star-index.css
        ├── agents/
        │   └── openai.yaml
        ├── scripts/
        │   ├── build_index.py
        │   └── install.py
        └── tests/
            ├── test_build_index.py
            └── test_install.py
```

### 目录说明

- `skills/github-star-index-sync/SKILL.md`：skill 的入口说明
- `skills/github-star-index-sync/scripts/`：安装、准备、生成索引的脚本
- `skills/github-star-index-sync/assets/`：仅作用于索引页的 Obsidian CSS
- `skills/github-star-index-sync/tests/`：回归测试；不是运行 skill 的必需文件，但建议随源码仓库发布
- `skills/github-star-index-sync/agents/`：与 agent 行为相关的配置

## 前置条件

- Python 3
- 能访问本地 Obsidian vault
- 能访问 GitHub API
- 如果要自动安装到 Claude Code / Codex 的环境中，需要本机具备相应目录权限

## 安装说明

### 方式一：从仓库源码安装

如果你已经把仓库克隆到本地，可以直接运行安装脚本：

```bash
python3 skills/github-star-index-sync/scripts/install.py
```

安装脚本会：

- 把 skill 安装到共享目录 `~/.agents/skills/github-star-index-sync`
- 为 Codex 和 Claude Code 创建指向共享目录的入口
- 检查核心脚本和测试是否可用

如果你想先看安装计划，不真正修改文件，可以先试：

```bash
python3 skills/github-star-index-sync/scripts/install.py --dry-run
```

如果共享目录中已经安装过旧版本，确认来源无误后使用：

```bash
python3 skills/github-star-index-sync/scripts/install.py --replace
```

### 方式二：从打包文件安装

如果你后面把这个 skill 打包成 `.skill` 文件，也可以通过打包产物安装。这个仓库当前保留的是源码结构，便于后续继续维护和发布。

## 首次配置

### 1. 配置默认 vault

首次使用时，先配置你的 Obsidian vault。样式安装是显式操作，推荐首次配置时一起执行：

```bash
python3 skills/github-star-index-sync/scripts/build_index.py configure --vault "/path/to/obsidian-vault"
python3 skills/github-star-index-sync/scripts/build_index.py install-style
python3 skills/github-star-index-sync/scripts/build_index.py doctor
```

`install-style` 会把专用样式安装到 vault 的 `.obsidian/snippets/`，并在保留当前主题和其他 snippet 的前提下启用它。这个操作是显式且幂等的，普通 `prepare` 不会修改 Obsidian 外观配置。

### 2. 配置 GitHub 访问凭证

建议把 GitHub token 放在环境变量 `GITHUB_TOKEN` 中，或者放在 macOS Keychain 的 `github-star-index-token` 服务里。

不要把 token 写进仓库文件、README、skill 配置或提交记录里。

## 使用方法

在 Codex 中可以通过 `$github-star-index-sync` 调用，在 Claude Code 中可以通过 `/github-star-index-sync` 调用。下面的命令也可以直接运行脚本。

### 1. 更新索引

```bash
python3 skills/github-star-index-sync/scripts/build_index.py prepare
```

`prepare` 的主要结果：

- 返回码 `0`：没有 AI 摘要任务；元数据和索引已经更新，或内容没有变化。
- 返回码 `2`：生成了 `<vault>/.github-star-index/pending.json`，需要补充项目摘要或处理分类建议；旧索引此时不会被覆盖。

如果产生 pending，就根据 README 证据生成完整的更新 JSON，再执行 `finalize`：

```bash
python3 skills/github-star-index-sync/scripts/build_index.py finalize \
  --updates /tmp/github-star-index-updates.json
```

如果更新方案新增、改名、合并、拆分或重排分类/用途组，或者移动既有项目，skill 会先通过 Codex `request_user_input` 或 Claude Code `AskUserQuestion` 取得确认。确认后才可执行：

```bash
python3 skills/github-star-index-sync/scripts/build_index.py finalize \
  --updates /tmp/github-star-index-updates.json \
  --approve-taxonomy
```

### 2. 重新分组

如果你希望系统性重排分类和用途组，可以显式启用重新分组模式。该参数只允许生成方案，不代表用户已经批准：

```bash
python3 skills/github-star-index-sync/scripts/build_index.py prepare --regroup
```

### 3. 刷新单个项目

如果只想更新某一个仓库的简介：

```bash
python3 skills/github-star-index-sync/scripts/build_index.py prepare --refresh owner/repo
```

### 4. 安装或更新索引样式

当首次启用视觉层级，或 skill 中的 CSS 发生更新时运行：

```bash
python3 skills/github-star-index-sync/scripts/build_index.py install-style
python3 skills/github-star-index-sync/scripts/build_index.py doctor
```

如果 vault 没有 `.obsidian` 目录，命令会停止并提示错误，不会擅自创建 Obsidian 配置。

`doctor` 会分别报告样式文件是否已经安装，以及 CSS snippet 是否已经启用。

## 增量更新规则

- 新项目或 README 内容变化可能产生 AI 摘要任务。
- README 变化只刷新描述字段，不自动移动既有项目。
- 缺少拥有者信息的旧 schema v3 状态会自动补全 owner，不产生摘要任务。
- GitHub API 暂时失败时，Star 数依次回退到旧状态或本地笔记；拥有者至少保留从仓库地址解析出的账号和链接。
- `--refresh owner/repo` 只刷新指定项目的摘要，保留分类和用途组。
- `--regroup` 只生成全量重组建议，不能绕过用户确认。

## 生成结果包含什么

这个 skill 主要产出一份结构化的 GitHub Star 索引，通常会包含：

- 项目名称
- 项目拥有者账号、链接，以及 GitHub 可确认的账号类型
- GitHub 与本地笔记链接
- 项目定位
- 核心特点
- 适用场景
- 中文检索关键词
- Star 数
- 一级分类与二级用途组

## 示例输出

下面是一段**示意性**输出，不代表真实仓库内容，只是帮助你快速理解最终索引长什么样：

```md
---
cssclasses:
  - github-star-index
---

# GitHub Star 索引

> 这是自动生成页。请运行 GitHub Star Index Sync skill 重建（Codex：`$github-star-index-sync`；Claude Code：`/github-star-index-sync`）。
> 更新时间：2026-06-28 21:30:00
> 项目总数：2
> 分类总数：1
> 用途组总数：1

## 🗂 分类｜AI 工具（2）

### ◼ 用途组｜MCP 资源与调试（2）

#### 📦 项目｜Awesome MCP Tools · ★ 12.3k

- **拥有者：** [awesome](https://github.com/awesome)（组织）
- **链接：** [[github-star/awesome-mcp-tools.md|打开笔记]] · [awesome/mcp-tools](https://github.com/awesome/mcp-tools)
- **定位：** 为查找 MCP 能力提供分类目录和使用示例。
- **特点：** 按服务类型聚合 MCP 工具
- **适用场景：** 选型或调研 MCP 服务时
- **关键词：** MCP目录、服务选型、工具调研

#### 📦 项目｜README GPT · ★ 2.8k

- **拥有者：** [readme](https://github.com/readme)
- **链接：** [[github-star/readme-gpt.md|打开笔记]] · [readme/gpt](https://github.com/readme/gpt)
- **定位：** 通过 AI 整理仓库信息并产出结构化 README。
- **特点：** 面向仓库内容生成说明文档
- **适用场景：** 需要快速补齐项目 README 时
- **关键词：** README生成、项目文档、仓库说明
```

每个项目只保留支持检索和比较的关键信息，并按“一级分类 → 用途组 → 项目”排列。同一用途组内按项目名排序，拥有者和 Star 数只用于识别与参考。即使未安装 CSS，标题中的图标与显式标签也能区分三级结构。

拥有者类型来自 GitHub 仓库 API，并显示为“组织”“个人”或“机器人”。如果类型无法确认，只显示账号链接，不做推断。

## Schema v2 迁移

旧状态会在下一次 `prepare` 时进入迁移 pending。迁移会保留原有一级分类和项目链接，为所有项目补充用途组及新描述字段。用户确认并成功 `finalize` 前，旧状态和旧索引不会被覆盖。

已经使用 schema v3、但还没有拥有者字段的状态，会在下一次普通 `prepare` 中自动补齐。这个过程不会触发 AI 摘要，也不需要分类审批。

## 开发与验证

运行完整测试：

```bash
python3 -m unittest discover \
  -s skills/github-star-index-sync/tests \
  -v
```

`tests/` 不属于 skill 的运行时必需文件；没有测试目录时，安装器仍会编译检查核心脚本。但 GitHub 源码仓库建议保留测试，以便验证 schema 迁移、分类审批、owner/Star 增量更新、CSS 安装和全局安装行为。

## ROADMAP
- [x] 兼容 Codex / Claude Code，读取 Obsidian 星标笔记和 GitHub 仓库并生成索引
- [x] 按需求生成项目定位、特点、适用场景、关键词和用途组
- [x] 用户确认后调整分类结构
- [x] 展示项目拥有者和 Star 数，并支持无摘要的元数据增量更新
- [x] 提供分类、用途组、项目三级视觉层级和可安装的 Obsidian CSS
- [ ] 优化安装方式，兼容更多支持 Agent Skill 的 CLI 或 GUI 工具
