# jp-books

<p align="center">
  <a href="README_EN.md">English</a> | <a href="README.md">中文</a>
</p>

<p align="center">
  <a href="LICENSE"><img alt="License: MIT" src="https://img.shields.io/badge/License-MIT-yellow.svg"></a>
  <img alt="Type: Agent Skill" src="https://img.shields.io/badge/type-Agent%20Skill-blue">
  <img alt="Hosts: DeepSeek Harness · ZCode · Codex" src="https://img.shields.io/badge/hosts-DeepSeek%20Harness%20%C2%B7%20ZCode%20%C2%B7%20Codex-success">
</p>

Find digital copies of Japanese-language books (including works by Japanese authors). Check the copyright term first, then search Aozora Bunko, Wikisource, Wikimedia Commons, the National Diet Library, and the Internet Archive; verify the volume and edition, and finally verify the download. Focused on Japanese books rather than being a general book finder.

## When to use

Triggered by requests like "find me a Japanese book", "Japanese original ebook", "Japanese literature free", "あんやこうろ", "where can I read the Japanese version of this book". Not for Chinese translations or pure book reviews. Needs outbound network access; scripts use only the Python 3 standard library.

## How it works

```mermaid
flowchart LR
    A["1 Scope<br/>title / author / volume / format"] --> B["2 Copyright term<br/>death year + target country"]
    B --> C["3 Legal free sources<br/>Aozora / Wikisource / Commons / NDL / IA"]
    C --> D["4 Verify edition<br/>volumes / edition / access scope / purchase leads"]
    D --> E["5 Verify & deliver<br/>file checks + source/license table"]
    E -. "not available legally" .-> F["6 Grey sources (boundary)<br/>only on explicit request, warn first"]
```

| Phase | What it does | Detail |
|-------|--------------|--------|
| 1 Scope | Title / author / volume / desired format; ask only when the answer changes the result | [SKILL.md](SKILL.md) |
| 2 Copyright | Japan: 70 years after death (effective 2018-12-30, no revival); Korea: authors who died before 1963-01-01 are PD; US not computed | [copyright.md](phases/copyright.md) |
| 3 Legal free sources | Fixed order; fill gaps with web search; record unreachable sources honestly | [sources.md](phases/sources.md) |
| 4 Edition check | NDL bibliographic data, Open Library, Near Fine; distinguish 前篇 / 後篇 / combined | [sources.md](phases/sources.md) |
| 5 Verify & deliver | `%PDF-`/`PK` magic, size, page count, spot checks; source and license kept separate | [verify.md](phases/verify.md) |
| 6 Grey sources | LibGen / Anna's / Z-Library only as a last resort, on explicit request | [SKILL.md](SKILL.md) |

## Commands

```text
python scripts/jpbooks.py aozora "坂口安吾" [--limit 50]
python scripts/jpbooks.py commons "暗夜行路" [--limit 20]
python scripts/jpbooks.py commons --category "暗夜行路" [--limit 20]
python scripts/jpbooks.py ndl "暗夜行路" --creator "志賀直哉" [--limit 20]
python scripts/jpbooks.py wikisource "暗夜行路" [--limit 20]
python scripts/jpbooks.py pd 1971
python scripts/jpbooks.py fetch <url> -o <file> [--max-mb 300]
python scripts/jpbooks.py verify <file>
```

All commands accept `--format json`. A miss from the script does not prove absence: editions, bibliographic data, and access scope still need web checks.

## Design principles

- **Copyright first**: if a work is still protected, its absence from Aozora Bunko is expected, not a failed search.
- **Source labels ≠ target-country law**: a Commons `PD-South Korea` tag does not make the work PD in Japan.
- **Scripts + web**: deterministic queries via scripts; title variants, editions, purchase and access scope via web search.
- **Record unreachable sources**: SSL failures, API 400/429, login-gated pages are "unconfirmed", never "does not exist".
- **Grey sources last**: only when legal sources are unavailable and the user explicitly asks; state copyright and safety risks first.
- **Verify before delivering**: pages, size, edition and volume must match; if not downloaded, say "not verified by download".

## Layout

```
SKILL.md            Main flow, boundaries, and decision rules (progressive loading)
phases/
  copyright.md      Japan / Korea terms and transition rules; what each term implies
  sources.md        Aozora, Wikisource, Commons, NDL, IA, HathiTrust, grey sources
  verify.md         Download and file verification, delivery fields, common pitfalls
scripts/
  jpbooks.py        Data layer: aozora / commons / ndl / wikisource / pd / verify / fetch
tests/
  test_jpbooks.py   Offline regression tests (unittest)
LICENSE             MIT
```

## Install

Clone and link into the host's skills directory:

| Host | skills directory |
|------|------------------|
| DeepSeek Harness | `~/.dsh/skills/` |
| ZCode | `~/.zcode/skills/` |
| Codex | `~/.codex/skills/` |
| OpenCode | `~/.config/opencode/skills/` |

```bash
git clone https://github.com/ThinkDonk/jp-books.git
# Windows (junction)
mklink /J "%USERPROFILE%\.dsh\skills\jp-books" <clone-path>\jp-books
# macOS / Linux (symlink)
ln -s "$PWD/jp-books" ~/.dsh/skills/jp-books
```

## Sync semantics

- **In git**: SKILL.md, phases/, scripts/, tests/, README files (methods and tools shared across machines)
- **Not in git**: `downloads/`, `outputs/`, `__pycache__/`, `.venv/` (see `.gitignore`)
- Book files themselves are not distributed with the repository; it stores methods and verification tools only.

See [SKILL.md](SKILL.md) for the full flow and boundaries.

Issues and suggestions welcome.
