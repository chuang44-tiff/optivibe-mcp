# optivibe-mcp

English | [中文](README.zh-CN.md)

[![PyPI](https://img.shields.io/pypi/v/optivibe-mcp)](https://pypi.org/project/optivibe-mcp/)
[![Python](https://img.shields.io/badge/python-%E2%89%A53.11-blue)](https://pypi.org/project/optivibe-mcp/)
[![License](https://img.shields.io/badge/license-Apache--2.0-blue)](LICENSE)
[![tests](https://github.com/chuang44-tiff/optivibe-mcp/actions/workflows/tests.yml/badge.svg?branch=main)](https://github.com/chuang44-tiff/optivibe-mcp/actions/workflows/tests.yml)
[![Downloads](https://static.pepy.tech/badge/optivibe-mcp/month)](https://pepy.tech/project/optivibe-mcp)
[![MCP Registry](https://img.shields.io/badge/MCP%20Registry-listed-blue)](https://registry.modelcontextprotocol.io/v0/servers?search=io.github.chuang44-tiff/optivibe-mcp)
[![optivibe-mcp MCP server](https://glama.ai/mcp/servers/chuang44-tiff/optivibe-mcp/badges/score.svg)](https://glama.ai/mcp/servers/chuang44-tiff/optivibe-mcp)

**Lens design with an AI agent.** optivibe-mcp gives a coding agent such as Claude Code typed tools for Zemax
OpticStudio, and skills that take a lens from its first form through glass choice to an as-built tolerance check.
It is experimental.

![An agent's design run replayed in the run viewer: the brief, the optimizer at work, subagents reviewing a saved lens, the kept best, then the glass and tolerancing stages](doc/run-viewer/run-viewer.gif)

*Replayed in the run viewer: an agent reworks a 60× objective into a 10× / NA 0.45 objective, with subagents reviewing
its saved lenses, then finishes the glass and tolerances it for the build. Newer: [five lenses designed end to end by
unattended agents, then judged as built](demos/demo-0-2-8/README.md).*

| | |
|---|---|
| **Typed tools** | 96 OpticStudio operations as MCP tools, each returning read-backs rather than raising |
| **Reviewer subagents** | look at the layout and the aberration plots of a saved lens and advise the agent |
| **Glass choice** | finds the elements that carry the colour and trials swaps against a control |
| **Tolerancing** | as-built yield, and a skill that makes a finished lens less sensitive |
| **Run viewer** | a local page that follows the run as the agent works |
| **Demos** | each demo in the Demos table ships its brief and lens files, with a script that re-measures them |

**Help wanted:** try it on your own lenses and [tell us](#help-wanted) what worked and what didn't.

## Quick start

On Windows with a ZOS-API licensed OpticStudio and Python 3.11+, in PowerShell (if activation is blocked, run
`Set-ExecutionPolicy -Scope CurrentUser RemoteSigned` once):

```powershell
python -m venv .venv; .\.venv\Scripts\Activate.ps1
pip install optivibe-mcp "optivibe-reference[manual]"
optivibe-build-data --probe
claude mcp add optivibe -- (Get-Command optivibe-mcp).Source
optivibe-doctor --engine
```

`optivibe-build-data` builds the reference data from your own OpticStudio install (`--probe` briefly opens
OpticStudio), and `optivibe-doctor --engine` checks the install and opens OpticStudio once to prove the ZOS-API
licence. On [PyPI](https://pypi.org/project/optivibe-mcp/) and in the official
[MCP Registry](https://registry.modelcontextprotocol.io/v0/servers?search=io.github.chuang44-tiff/optivibe-mcp) as
`io.github.chuang44-tiff/optivibe-mcp`.

**PyPI gives you the server and its commands.** The skills, subagents and hooks live in this repository's `.claude/`
folder: clone it and run Claude Code from the clone, or install the plugin (below), which carries them. Other MCP
clients, a clone install, the manual install and the reference data in detail: [doc/INSTALL.md](doc/INSTALL.md).

### Or install it as a Claude Code plugin

<p align="center"><img src="doc/ad/optivibe-ad.gif" width="360" alt="OptiVibe in 23 seconds: one AI agent designs five kinds of lens in Claude Code, calls in three subagents (a layout reviewer, an aberration reviewer and a tolerance analyst), raises a 10x objective's Strehl ratio across saves, and checks how the lens will build."></p>

One plugin brings the server, the skills, the subagents and the hooks; no clone and no venv. It needs
[uv](https://docs.astral.sh/uv/) on your PATH and, as above, a ZOS-API licensed OpticStudio.

```powershell
claude plugin marketplace add https://github.com/chuang44-tiff/optivibe-mcp
claude plugin install optivibe@optivibe
uvx --python 3.11 --from optivibe-mcp==0.2.9 python -m optivibe_reference.build_data --probe
```

The first start downloads Python 3.11 and the package (about 20 s, network needed); later starts take about a second.
The last line builds the reference data once (it briefly opens OpticStudio); run it again after a new version or a uv
cache clean. If you registered the server earlier with `claude mcp add`, remove it (`claude mcp remove optivibe`) so
two servers do not compete for the one licence seat. The plugin says so at session start.

### Try it

With the server registered, ask your agent, for example:

- *"Find glass pairs for an apochromatic doublet and explain the trade-offs."* (reference data only, no OpticStudio)
- From a clone: *"Load demos/seeds/seed_BEST_apo60x.zmx, report its first-order properties and draw its layout."*

Saved lenses, snapshots and logs go under the folder Claude Code runs in, or under `OPTIVIBE_WORKSPACE_ROOT` if set.

## What it does

- **96 typed tools** drive OpticStudio over the ZOS-API: load and edit lenses, analyse, optimize, trial glass swaps
  and tolerance, with aspheres, coordinate breaks, fold mirrors, gratings and gradient-index media. Each returns a
  result envelope with read-backs instead of raising, so the agent checks a value rather than assuming a call worked.
- **Skills and subagents** carry a design through form, glass choice and tolerancing (see [Skills](#skills)).
- **Thermal (new in 0.2.7, experimental)**: the `thermal` tool reads a lens over an operating temperature range on a copy and leaves your design as found. Each air gap expands with the housing you name, held at its rim, with the detector on the same housing. You can override the TCE of any gap, for a separately mounted detector or a compensating mount. It reports focus shift and RMS wavefront per temperature, optionally after refocus with the travel a focus mechanism needs. `mode='optimize'` optimises the lens over the range in one call and restores it with a proof. **Thermal results are not expert verified; have a thermal or mechanical engineer review them before relying on them for hardware.**
- **The run viewer** (`optivibe-viewer`) is a read-only local page that follows a run as the agent works: the lens
  sketch, each saved candidate, the reviews and the last calls. It opens on the first optimize, and the Claude desktop
  app can show it beside the session. [Details](doc/run-viewer/README.md).
- **A reference layer** (`optivibe-reference`) grounds the agent's choices: operand and glass lookups and manual
  search, with no engine needed.

The project ships **code only**. No vendor data (glass catalog, manual text, operand descriptions) is included; you
generate it from your own licensed OpticStudio install.

## Demos

### One brief, no starting lens

![One prompt, no seed lens: the brief typed into Claude Code, the agent's first tool calls building a lens from an empty system, its saves in the run viewer, a reviewer subagent's ray fan, the as-built yields against the 80 % target, and the agent's final report](doc/run-viewer/one-shot-mv16.gif)

*A 16 mm f/2.8 machine-vision lens for PCB inspection at 500 mm on a 1.1-inch sensor, designed from a written brief
with no starting lens, in one unattended 93-minute run. The kept best (7 elements, one asphere) meets every nominal
target in the brief. Judged as built against an 80 % target: 97.2 % on the higher-precision camera-grade table the brief
named, and 60.1 % on a looser camera-grade table that the agent never saw, judged with a different rule. The
[0.2.8 demo](demos/demo-0-2-8/README.md) has the brief, the lens file and the judging.*

| Demo | Result |
|---|---|
| [A 60× objective reworked into a 10× apochromat, unattended](demos/walk-in-10x/README.md) | Strehl ≥ 0.935 at all four field points in one run |
| [Five lenses designed end to end, then judged as built](demos/demo-0-2-8/README.md) | Six unattended runs; five lenses judged by an independent Monte Carlo judge (two cameras, a 10× objective, a scan lens, an LWIR lens), each yield on its own tolerance table, with its shortcomings |
| [Does the agent design better when it sees the drawing?](demos/vision-ab/README.md) | Every vision run made a shorter lens: 70–100 mm against 140–221 mm |
| [The glass step against OpticStudio's Hammer](demos/glass-picking/README.md) | On the 10×, all three runs beat Hammer's merit by 12–19 % |
| [Desensitizing a finished 10× so more built lenses pass](demos/tolerance-desensitize/README.md) | Builds diffraction-limited at every field: 57.50 % to 69.25–74.65 % in four runs |

[demos/](demos/README.md) lists each demo's files and has a script that re-measures a lens file.

## Running it

OpticStudio is not opened at startup: the engine is launched on the first tool call that touches a design, and it
works with one design at a time. The reference and lookup tools work with no engine running, and the ZOS-API licence
is checked only when the engine opens.

A note on trust: tools return a result envelope and don't raise on failure, so a call completing is not proof it did
what you intended. Check the returned value or the optimizer's verdict rather than the absence of an error.

## Skills

| Skill | For |
|---|---|
| `design-starting-form` | Pick a starting form for a brief with no starting lens, from a map of classic lens and mirror forms by aperture and field |
| `optimize-loop` | Run optimization with monitoring |
| `design-glass-matching` | Choose glass for a settled lens, keeping a swap only when overall image quality improves |
| `design-athermal` | Keep a lens's performance over a temperature range, passively or with a refocus mechanism: read it over the range, sweep the housing, weigh glass and power split, optimise over temperature, and judge against a control. Not expert verified |
| `design-tolerance-desensitize` | Make a finished lens less sensitive, keeping a change only when the as-built yield improves or falls by at most 0.3 points |
| `design-vision-review` | Read a rendered layout and report what lens data does not show (advisory) |
| `design-aberration-review` | Read the ray fan and field curvature / distortion plots (advisory) |
| `design-review` / `design-compare` | Assess a design against a spec, or compare designs side by side |
| `bench-catalog` | Benchmark and rank a folder of lens designs |
| `zos-api-debug` | Troubleshoot OpticStudio connection and licence errors |

**Build your own skills.** The shipped skills are templates, not a fixed pipeline. The same skill can steer an
agent differently from one Claude model to the next (for example Opus 4.8, 5 and 5.5), so a skill tuned on one model is
not tuned for yours. We suggest two steps:

1. **Try the shipped skills** on your own lenses and watch what the agent does with them.
2. **Fine-tune them for your tasks:** copy the closest one, then adjust its rules, targets and checks to your designs
   and the model you run.

Some skills hand work to the subagents in `.claude/agents/`, which call only the tools their files list. A skill of
yours with the same name in `~/.claude/skills` is loaded instead of the shipped one; rename or remove it to use the
shipped skill.

## Status

Experimental, early-stage and provided as-is. It has been developed against a single OpticStudio version
(2025 R1) on Windows; other versions are unverified. Running another version or licence tier? Please
[open an issue](https://github.com/chuang44-tiff/optivibe-mcp/issues/new/choose) with the output of `python -m optivibe_doctor --engine`, whether it works or
not.

## Help wanted

The project needs users more than features right now. Every report makes the next release better:

- **Try it on a lens of yours** and [open an issue](https://github.com/chuang44-tiff/optivibe-mcp/issues/new/choose):
  what the agent got right, where it went wrong, and the tool result that surprised you.
- **Another OpticStudio version or licence tier?** The `python -m optivibe_doctor --engine` output is useful whether
  it works or not.
- **Share a skill you tuned for your task.** The shipped skills are templates (see [Skills](#skills)); a pull request
  with yours, or a note in [Discussions](https://github.com/chuang44-tiff/optivibe-mcp/discussions) on what you
  changed, helps the next user.

## Contributing & licensing

Issues and pull requests are welcome; see [CONTRIBUTING.md](CONTRIBUTING.md). Please don't include vendor-derived data
(glass catalogs, manual text, operand descriptions).

Apache License 2.0 ([LICENSE](LICENSE), [NOTICE](NOTICE)). optivibe-mcp is code-only, drives your own licensed
OpticStudio install, and is not affiliated with or endorsed by Ansys/Zemax. Data sources and licences:
[PROVENANCE.md](PROVENANCE.md).

The OptiVibe mascot, the robot with the baton in the film, is not under Apache 2.0 but under CC BY 4.0
(https://creativecommons.org/licenses/by/4.0/): use it for anything, also to sell, with the credit "OptiVibe mascot by
chuang44-tiff" and a link to https://github.com/chuang44-tiff/optivibe-optiland.
