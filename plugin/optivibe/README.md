# OptiVibe for Claude Code

Lens design automation for Zemax OpticStudio. The plugin installs the OptiVibe MCP server (typed OpticStudio
tools), the design skills and the review agents, plus five hooks.

Version 0.2.8. Licence: Apache-2.0. Source and issues: https://github.com/chuang44-tiff/optivibe-mcp

## Install

```
claude plugin marketplace add https://github.com/chuang44-tiff/optivibe-mcp
claude plugin install optivibe@optivibe
```

## Prerequisites

- Windows with your own licensed Zemax OpticStudio (the plugin does not include it). Without OpticStudio the
  tools refuse cleanly; the lookup tools that need no engine still work once the catalogs are built (below).
- [uv](https://docs.astral.sh/uv/) on your PATH. The server and the hooks run through `uv`; the first start
  downloads Python 3.11 and the OptiVibe package (about 20 seconds, network needed). Later starts take about a second.

## What you get

MCP server `optivibe` (tools are named `mcp__plugin_optivibe_optivibe__<tool>`).

Skills:

- `optivibe:bench-catalog`
- `optivibe:design-aberration-review`
- `optivibe:design-athermal`
- `optivibe:design-compare`
- `optivibe:design-glass-matching`
- `optivibe:design-review`
- `optivibe:design-tolerance-desensitize`
- `optivibe:design-vision-review`
- `optivibe:optimize-loop`
- `optivibe:zos-api-debug`

Agents:

- `optivibe:aberration-reviewer`
- `optivibe:colour-reader`
- `optivibe:glass-search`
- `optivibe:glass-trial-runner`
- `optivibe:tolerance-analyst`
- `optivibe:vision-reviewer`

Hooks:

- `glass_clock_hook.py`: a glass-search clock: a wall-clock budget for glass trials.
- `run_clock_hook.py`: a run clock and review check: notes the time used and left (once OPTIVIBE_RUN_BUDGET_MIN is set), the reviews a saved lens or a promote still needs, and at Stop whether a lens was promoted and read (and the yield, when bounds.json sets a yield target). It runs in note mode by default, so it notes and never blocks.
- `run_viewer_launch_hook.py`: a live run viewer launcher: starts a local, read-only page when an optimization runs.
- `tolerance_analyst_guard.py`: a tolerance-analyst guard: refuses the desensitize and monte_carlo modes of the tolerance tool when the tolerance analyst calls it, so the analyst only reads.
- `session_notice.py`: prints the two notices below at session start.

## The two notices

1. **Another OptiVibe server is configured.** If you added the server by hand earlier (`claude mcp add ...`), both
   it and the plugin's would run and compete for the single OpticStudio licence seat. Remove the old entry with
   `claude mcp remove optivibe`.
2. **The operand catalog is not built.** `lookup_operand` answers `operand_catalog_unavailable` until you run
   the build once, in the same environment the server uses (a bare `optivibe-build-data` is not on your PATH under
   `uv`):

   ```
   uvx --python 3.11 --from optivibe-mcp==0.2.8 python -m optivibe_reference.build_data --probe
   ```

   `--probe` is required: it runs the live probes that the operand catalog is built from, and it opens OpticStudio
   to read your own install, so run it with the seat free. The built files live in uv's
   package cache for this version: a cache clean or a version change means running it again.

## Notes

- Hook scripts run on Python 3.11 through `uv` or `uvx`; nothing is installed into your system Python.
- Uninstall: `claude plugin uninstall optivibe@optivibe`.
