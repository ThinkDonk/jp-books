# jp-books

<p align="center">
  <a href="README_EN.md">English</a> | <a href="README.md">中文</a>
</p>

<p align="center">
  <a href="LICENSE"><img alt="License: MIT" src="https://img.shields.io/badge/License-MIT-yellow.svg"></a>
  <img alt="Type: Agent Skill" src="https://img.shields.io/badge/type-Agent%20Skill-blue">
  <img alt="Hosts: DeepSeek Harness · ZCode · Codex" src="https://img.shields.io/badge/hosts-DeepSeek%20Harness%20%C2%B7%20ZCode%20%C2%B7%20Codex-success">
</p>

查找日文原版书（含日本作者作品）的电子资源。先判著作权保护期，再按青空文庫、ウィキソース、Wikimedia Commons、国立国会図書館、Internet Archive 检索，核对卷册与版本，最后验证下载。围绕“日系书”这一个场景做了收窄，不试图做通用找书器。

## 使用方式

用「找一本日文书」「日文原版电子书」「日本文学 免费」「あんやこうろ」「这本书的日文版在哪看」等说法触发。不用于中文译本检索或纯书评推荐。需要能访问外部网络；脚本仅依赖 Python 3 标准库。

## 工作原理

```mermaid
flowchart LR
    A["1 明确书目<br/>书名 / 作者 / 卷册 / 形态"] --> B["2 判保护期<br/>没年 + 目标国规则"]
    B --> C["3 查合法免费源<br/>青空 / ウィキソース / Commons / NDL / IA"]
    C --> D["4 核对版本<br/>卷册 / 版次 / 馆藏范围 / 购买线索"]
    D --> E["5 验证与交付<br/>文件校验 + 来源·许可表"]
    E -. "合法源不可得" .-> F["6 灰色来源（边界）<br/>需用户明确要求，先讲风险"]
```

| 阶段 | 做什么 | 细节 |
|------|--------|------|
| 1 明确书目 | 书名 / 作者 / 卷册 / 想要形态；缺失且会改变结果时再问 | [SKILL.md](SKILL.md) |
| 2 判保护期 | 日本死后 70 年（2018-12-30 施行，不复活）；韩国 1963-01-01 前没者已 PD；美国不计算 | [copyright.md](phases/copyright.md) |
| 3 查合法免费源 | 按固定顺序查；脚本查不到的用网页补；不可达要如实记录 | [sources.md](phases/sources.md) |
| 4 核对版本 | NDL 書誌、Open Library、Near Fine；区分前篇 / 後篇 / 合本 | [sources.md](phases/sources.md) |
| 5 验证与交付 | `%PDF-`/`PK` 头、体积、页数、抽页确认；来源与许可分开写 | [verify.md](phases/verify.md) |
| 6 灰色来源 | LibGen / Anna's / Z-Library 等只作最后手段，需明确要求 | [SKILL.md](SKILL.md) |

## 命令

```text
python scripts/jpbooks.py aozora "坂口安吾" [--limit 50]
python scripts/jpbooks.py commons "暗夜行路" [--limit 20]
python scripts/jpbooks.py commons --category "暗夜行路" [--limit 20]
python scripts/jpbooks.py ndl "暗夜行路" --creator "志賀直哉" [--limit 20]
python scripts/jpbooks.py wikisource "暗夜行路" [--limit 20]
python scripts/jpbooks.py pd 1971
python scripts/jpbooks.py fetch <url> -o <文件> [--max-mb 300]
python scripts/jpbooks.py verify <文件>
```

全部命令支持 `--format json`。脚本查不到不等于不存在：书籍信息、版次、馆藏公开范围仍需网页检索补。

## 设计原则

- **保护期先行**：未进入公有领域时，青空文庫没有这本书是正常结果，不是检索失败。
- **来源标签与目标国法律分开**：Commons 的 `PD-South Korea` 等模板不等于在日本也已 PD。
- **脚本 + 网页互补**：固定接口用脚本、确定性查询；题名变体、版次、购买、馆藏范围用网页检索补证。
- **不可达要记录**：SSL 失败、API 400/429、登录后可见都写“未确认”，不写成“没有”。
- **灰色源最后**：只在合法源不可得且用户明确要求时提出，先讲版权与安全风险。
- **验证后再交付**：页数、体积、版次、卷册要核对；未下载就写“未下载验证”。

## 结构

```
SKILL.md            主干：流程、来源边界与判断规则（渐进加载）
phases/
  copyright.md      日本 / 韩国保护期与过渡规则；由保护期推出的可用来源
  sources.md        青空文庫、ウィキソース、Commons、NDL、IA、HathiTrust、灰色源的口径
  verify.md         下载与文件校验、交付字段、常见误判
scripts/
  jpbooks.py        数据层：aozora / commons / ndl / wikisource / pd / verify / fetch
tests/
  test_jpbooks.py   离线回归测试（unittest）
LICENSE             MIT
```

## 安装

本仓库为技能源目录，克隆后链接到宿主 skills 目录：

| 宿主 | skills 目录 |
|------|-------------|
| DeepSeek Harness | `~/.dsh/skills/` |
| ZCode | `~/.zcode/skills/` |
| Codex | `~/.codex/skills/` |
| OpenCode | `~/.config/opencode/skills/` |

```bash
git clone https://github.com/ThinkDonk/jp-books.git
# Windows（junction）
mklink /J "%USERPROFILE%\.dsh\skills\jp-books" <克隆路径>\jp-books
# macOS / Linux（symlink）
ln -s "$PWD/jp-books" ~/.dsh/skills/jp-books
```

## 同步语义

- **进 git**：SKILL.md、phases/、scripts/、tests/ 及 README（方法论与脚本，跨机器同步）
- **不进 git**：`downloads/`、`outputs/`、`__pycache__/`、`.venv/` 等本地产物（见 `.gitignore`）
- 书本文件本身不随仓库分发；仓库只保存方法与校验工具。

详细流程与边界见 [SKILL.md](SKILL.md)。

问题与建议欢迎提 Issue。
