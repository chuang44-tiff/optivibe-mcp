# Installing optivibe-mcp

The full install guide. The [README](../README.md) has the short version.

## Prerequisites

- **Windows.** OpticStudio and the ZOS-API .NET surface are Windows-only.
- **Zemax OpticStudio**, licensed for the ZOS-API. Developed against
  **2025 R1 (25.1.0, Premium)**; other versions are untested. Access is gated at
  first engine open on `IsValidLicenseForAPI`.
- **Python 3.11+.**
- **.NET Framework** — used automatically. The bootstrap sets
  `PYTHONNET_RUNTIME=netfx` and locates your install directory (via env override,
  registry, or a Program Files scan). No manual setup.

## Install

### From PyPI

In a Python 3.11+ virtual environment:

```bash
pip install optivibe-mcp "optivibe-reference[manual]"
optivibe-build-data --probe
optivibe-doctor
```

Both packages are on PyPI: [`optivibe-mcp`](https://pypi.org/project/optivibe-mcp/) and
[`optivibe-reference`](https://pypi.org/project/optivibe-reference/), released together with
matching versions. `optivibe-mcp` is the server; it brings the reference layer (`optivibe-reference`) with it. The
`[manual]` extra (PyMuPDF) is optional and reads your OpticStudio manual PDF (see
[Manual install](#manual-install)). `optivibe-build-data` builds the reference data from your own
OpticStudio install, and `--probe` also runs the two operand probes, which open OpticStudio and
need the ZOS-API licence. `optivibe-doctor` checks the install. Then
[register the server with Claude Code](#register-with-claude-code).

`optivibe-build-data` writes into the installed package's `data/` and `data/captures/`
directories, so install `optivibe-mcp` into a virtual environment (or with `pip install --user`)
rather than into a system Python whose site-packages is not writable.

### From a clone

Clone the repository, then run one command from its root:

```powershell
powershell -ExecutionPolicy Bypass -File install.ps1
```

It creates a virtual environment in `.venv`, installs both packages, builds the reference
data from your OpticStudio install, runs the doctor, and prints the command that registers
the server with Claude Code. It opens no OpticStudio session. Options:

- `-Python <path>`: the Python 3.11+ to build the environment from, when the `python` on
  PATH is older;
- `-Probe`: also run the two operand probes, which open OpticStudio and need the ZOS-API
  licence (see [Build the reference data](#build-the-reference-data));
- `-Register`: run the `claude mcp add` command for you.

The script only runs the steps below, which you can also do by hand.

### Manual install

From `packages/optivibe-harness/`:

```bash
pip install -e ../optivibe-reference   # reference layer first
pip install -e .                        # then the harness
```

Install the reference package first — the harness loads it in-process, and without
it the reference and lookup tools won't be available.

The `[manual]` extra (PyMuPDF) reads your OpticStudio manual PDF. It is needed for
**both** manual search **and** the operand/tolerance description enrichment (the
build extracts verbatim descriptions from the PDF). Without it, the operand and
tolerance catalogs build **synonyms-only** (grounding still works — every entry is
searchable by its synonyms — but carries no manual descriptions). To get the full
enriched build, install it:

```bash
pip install -e "../optivibe-reference[manual]"
```

A per-package `environment.yml` (Python 3.11) is provided if you prefer conda.

Then check the install:

```bash
python -m optivibe_doctor
```

It checks the interpreter, the two packages, their dependencies, the reference data and your
OpticStudio install directory, and prints one line per check with a remedy for anything that is
wrong. It opens no OpticStudio session unless you ask: `--engine` also opens one and proves the
ZOS-API licence, and `--boot` starts the real server once. On a fresh install the reference-data
checks read `WARN` until you [build the reference data](#build-the-reference-data), and the
exit code is 1 while any check warns.

## Register with Claude Code

```bash
claude mcp add optivibe -- /path/to/python -m optivibe_harness
```

`/path/to/python` is the interpreter of the environment you installed into — pointing it at
a different Python is a common cause of silent failures. You can find it with:

```bash
python -c "import sys; print(sys.executable)"
```

The equivalent JSON configuration:

```json
{ "command": "/path/to/python", "args": ["-m", "optivibe_harness"] }
```

After a PyPI install you can register the `optivibe-mcp` command instead. Give its full path
(`where.exe optivibe-mcp` prints it while the environment is active; in PowerShell, `where` alone means something else):

```bash
claude mcp add optivibe -- C:/path/to/venv/Scripts/optivibe-mcp.exe
```

## Build the reference data

The reference layer's data is built locally from your own licensed install; nothing
vendor-derived is committed. After a PyPI install, run `optivibe-build-data` (add `--probe`
to run the two probes below first); it needs no clone. From a clone, run it from the
repository root:

```bash
python packages/optivibe-reference/scripts/build_vendor_data.py
```

This reads the glass catalog from your `.agf` files (`ZEMAX_GLASSCAT`) and indexes the
manual PDF for search: it is found in your OpticStudio install directory, or wherever
`OPTIVIBE_MANUAL_PDF` points.

The operand and tolerance catalogs are built from a live probe of your install's
ZOS-API enum surface. Run the two probes **once** first (each boots a headless
OpticStudio session, reads the operand/tolerance surface, and reaps it):

```bash
python packages/optivibe-reference/scripts/probe_operands.py
python packages/optivibe-reference/scripts/probe_tolerances.py
```

If an input is missing the corresponding step is skipped: that tool (glass or
manual search, or operand/tolerance lookup) returns a typed "unavailable" result
and the rest of the server keeps working. Details and the data-source ledger are
in [PROVENANCE.md](../PROVENANCE.md).

## Other MCP clients

Any MCP client can run the server. Most take a JSON entry like this one:

```json
{ "mcpServers": { "optivibe": { "command": "C:/path/to/venv/Scripts/optivibe-mcp.exe", "args": [] } } }
```

The tools, the reference layer and `optivibe-viewer` work in every client. The skills (`.claude/skills/`), the
subagents (`.claude/agents/`) and the hooks below are Claude Code features.

## Hooks

Running Claude Code from a clone turns on the hooks in `.claude/settings.json`:

- `run_viewer_launch_hook.py`, before each `optimize`: starts the run viewer if it is not running, and tells the
  agent its address once.
- `glass_clock_hook.py`, on each prompt, after glass trials and loads, and at a stop: keeps a wall-clock budget for
  the glass search, reports the elapsed time after each trial, and blocks a stop (at most twice per prompt) while
  another trial still fits the budget.
- `run_clock_hook.py`, before and after each OptiVibe call and at a stop: after a saved lens it reminds the agent of
  the reviews the skills require, and it notes an early stop. In note mode, the default, it never blocks.

To turn a hook off, remove its entry from `.claude/settings.json`; the glass clock also turns off with
`OPTIVIBE_GLASS_CLOCK_MODE=off`.

## Glass tools

Once the optimizer has settled a lens, three tools help with the glass step. `explain_glass_swaps`
is read-only: it lists which glass elements carry the colour and Petzval terms. `trial_glass_swaps`
tries up to four swap sets, each re-optimized beside an unchanged control, and judges them on
measured image quality; it edits the open lens while it runs and restores it at the end.
`substitute_glass` makes one swap and leaves it in place. The `design-glass-matching` skill runs
this step.

To have Claude Code ask you before either tool that edits the lens runs, add an `ask` rule to your
settings (for example `.claude/settings.json`):

```json
{
  "permissions": {
    "ask": ["mcp__optivibe__trial_glass_swaps", "mcp__optivibe__substitute_glass"]
  }
}
```

An `ask` rule takes precedence over an `allow` rule and still asks under `bypassPermissions`. In a
headless run (`claude -p`) or in `dontAsk` mode there is no one to ask, so a matching call is
denied.
