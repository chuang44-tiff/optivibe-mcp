# optivibe-viewer: the run viewer

A localhost page (it never writes a run) that follows a run folder while an agent works in it: status and ages, the working lens
(sketch with rays, lens table, tiered diff against the last save), saved candidates with pin and rank, a trend strip,
the agents panel, reviewer notes, and the last calls and messages.

The code is the package `optivibe_viewer`, installed with `optivibe-mcp`
(`packages/optivibe-harness/src/optivibe_viewer/`: `run_viewer.py`, `lens_model.py`, `run_viewer.html`, and
`__main__.py` for `python -m`). It is a separate package from `optivibe_harness` and never imports it.

## Run it

```
optivibe-viewer [run folder] [--port 8765] [--idle 180] [--transcript FILE] [--quit-unviewed MIN]
python -m optivibe_viewer [...]                                                   # the same
python packages/optivibe-harness/src/optivibe_viewer/run_viewer.py [...]          # from a source checkout, without installing
```

Binds `127.0.0.1` only (no host option) and prints the URL and the resolved run folder. The run folder is the argument,
else `OPTIVIBE_WORKSPACE_ROOT`, else the current directory; a folder that holds `optivibe_interactions.jsonl` or a
`candidates/zmx` directory is the run, otherwise the child folder with the newest log. `--port 0` picks a free port and
prints it. `--quit-unviewed MIN` stops the server after MIN minutes with no page view (a view is `GET /`, or a request whose `Sec-Fetch-Site` is `same-origin` or `none`, or, without that header, whose `Referer` is on `127.0.0.1` or `localhost`, as an open page's polls are every ~3 s; a request from another site is no view; header-less probes of anything but `/` (the launch hook polls `/api/state`) do not keep it up, so a closed page lets it go). It writes no file in the run folder or the package folder, writes no bytecode while it runs, and importing the package starts nothing and writes nothing.

Needs only the standard library; the sketch rays read the glass catalog of `optivibe_reference` (read only; from a source checkout it is also found under `packages/optivibe-reference/src`) and show
`no rays: glass data unavailable` when that is missing.

Read-only toward runs: it opens run files only for reading (`rb`), never opens `BEST_*`, and leaves a file untouched until it is
old enough (an age gate), so it does not block the harness's writes or `os.replace` onto a name. Files the harness
replaces are stat'ed through `os.scandir` (`dstat`), because on Windows a path stat can make a concurrent `os.replace`
fail. Browse mode writes one file outside the run and
viewer folders, `~/.optivibe/viewer-roots.txt`, and takes one state-changing request, `POST /api/roots` (needs `Content-Type: application/json`,
else 415; a `Host` other than `127.0.0.1:<port>` or `localhost:<port>` is refused with 403 on every request).

## Browse past runs

```
optivibe-viewer --browse [ROOT ...] [--port 8780] [--idle 180]
```

| Command | Roots | Saved |
|---|---|---|
| `--browse ROOT1 ROOT2` | the arguments | no: this session only (the page says so); the file is not read or written |
| `--browse`, file exists | its lines (an empty file is zero roots) | yes |
| `--browse`, no file | `OPTIVIBE_WORKSPACE_ROOT`, else the current directory | yes, from the first add or remove |


Lists every run under the roots (a run is a folder holding `optivibe_interactions.jsonl`, or a `candidates/zmx` folder directly, at
most 4 folders down; a run nested deeper than that is not listed; open it with `--browse` on its own folder) on port 8780, outside the launch hook's range. Each row opens the same run view at `/?run=<key>`; the key is the run's folder path (lower case on Windows), so a link survives a roots change. The positional
folder, `--transcript` and `--quit-unviewed` are refused with `--browse`.
The Load box at the top of the list takes an absolute folder path (`Load` or `Enter`) and lists a line per root with `x` to remove it; a bad path shows the server's error text.
Tabs `Live <n>` / `Past <n>` split the list (live = state `active`; with no `t` in the URL the tab is Live when a run is active, else Past); Live re-reads every 10 s while shown.
The page is light; the button at the right of the first header line switches to dark and the choice is kept per port (`localStorage`).

List: `Up` / `Down` / `Home` / `End` move the cursor, `Enter` opens, `/` focuses the filter (space-separated terms, each a substring of
group, name, model, arm or state), `Esc` clears it, a header click sorts and a second click reverses. Filter and sort live in the URL
(`/?q=...&s=-wall`) and are kept when a run is opened and `l` (or `< runs`) returns. Columns: `when` (first log time), `run`, `saves`
(`*` = a BEST exists), `wall` (`~` = estimated from the log, no `result.json`), `model`, `state` (`active` = no result, quiet under 1 h;
`ended` = no result, older; then `timeout`, `killed`, `failed`, `done` from `result.json`).
In a past run the page reads once and stops polling (reload the page to read again), the pill says `ENDED, no result` when there is no
`result.json`, an agent dispatch still running reads `unfinished`, `b` pins the BEST save (else the best measured one).
`b` and the tab title (the run name) act in the live viewer too; `l` and `b` also work with the ranked table open.

Labels: `saved <age of the newest save> ago` adds `(same lens since <age>)` when the newest save repeats an earlier lens;
`working from #NNN` is the lens file last loaded or saved, not the lens the Strehl was measured on; `Calls (last 20 of 452)` is the
20 calls sent out of the log's rows; with several designs a save reads `<design> #NNN`.

## Aberration tabs

On a save whose lens an aberration reviewer drew, the lens view gets tabs `Layout | Ray fan | Field curv/dist`. The files come from
`review_<n>/` under the run folder: the ray-fan and field-curvature figures (`fan_c<k>.png`, `fan_c<k>_body.png`, `fcd_c<k>.png`) that
the run's log says were rendered there, and the figure's `fan_reply.md` / `fcd_reply.md` text when it is not older than the figures beside
it. A file is shown only when it is at least 5 s old (the age gate), and the folder is read by name from the run folder, never by the
path the log recorded, so a moved or copied run still shows its figures.

A figure belongs to the save that was current when it was rendered: a save sets the current lens, and so does a `load_design` of a file in
this run's own candidates folder; any lens-changing call after that makes it stale, and a figure rendered while it is stale belongs to
no save. A candidate with no review of its own shows the review of the nearest save of the same lens, and the page says so
(`review_9 of #009 (same lens)`).

Not shown: a review rendered after a lens change with no save or reload in between, vision reviews, and older file names.

## Env panel

Shown only when the run called `thermal`. It lists the newest 10 logged `thermal` calls (newest first, the newest open): the housing,
the per-temperature table with a small focus-shift sparkline, the refocus, the proof flags, a refusal or `LENS NOT RESTORED` when the
tool says so. A call whose return was cut in the log, or holds a value the page cannot be sent, reads `result cut in the log; not readable`. The panel ends with
`Thermal numbers are not expert verified.` An entry the page cannot draw reads `entry not readable`; the other entries and that line are still drawn.

## Resize and fold

From 900 px wide, drag the thin handle between the two columns to move the split. Neither column goes under 320 px. Drag the bar under the
drawing to change its height (150 to 1200 px). The height is a cap: a wide, flat lens may not use all of it. Each section in the right column
has a bar at its bottom edge. Drag it to cap the section's height (60 px or more); the section then scrolls and its header stays in view.
Double-click any of the three handles to go back to the default. Click a section header (or focus it and press Enter or Space) to fold the section
to its header line, and again to unfold it. A click on a button, link or field in the header, or on the right-hand count text, does not fold it.
A folded section still updates. A section with no header (the spec block) cannot be folded. Changes to the split or the height redraw the sketch
once, when you let go, and the zoom is reset.

The settings are kept in the browser's `localStorage`, which is per address, so per port: `rv-cols` (left column width in px), `rv-boxh`,
`rv-sec-<id>` and `rv-fold-<id>` for `spec`, `env`, `agents`, `notes`, `calls` and `msgs`. A browser that blocks storage keeps them for the open page only.

## Scale bar

The layout sketch (not the PNG view) shows a bar under the drawing, at the left. Its length is a round number of lens units (1, 2, 5, 10, ... ) chosen so
that the bar is 60 to 150 px long at the current zoom; it changes as you zoom or resize. The unit is the file's (`mm`, `cm`, `in`, `m`); any other
unit shows `units` on the bar and no unit on the numbers. Under the bar: `lens 42.130 mm (S1-S12), track 55.300 mm`. The lens length runs from the front vertex
of the first glass element to the back vertex of the last one, along z, read from the sketch (vertices are rounded to 1e-5). The track is `derived.track`
(S1 to the image), the same number as the spec table. A folded system or a sketch that is not drawable shows neither.

## Started by the agent

A PreToolUse hook on `mcp__optivibe__optimize` can start the viewer detached for the session's folder on 8765, or the next free
port up to 8774, reusing a viewer that already serves the same run, with `--quit-unviewed 30`. With the package installed it starts
`python -B -m optivibe_viewer`; from a checkout it starts the file by path. It tells the agent the URL once per session (not in
headless runs), never blocks the call and returns in under 1 s.

Installed as the Claude Code plugin, the same hook ships in the plugin (on its `optimize` tool,
`mcp__plugin_optivibe_optivibe__optimize`) and starts the viewer from the plugin's own `uv` environment, so nothing
needs installing into your system Python.

In the Claude desktop app, the preview pane can show the viewer beside the session. From a clone, the repository's
`.claude/launch.json` names `http://localhost:8765`, and the launch hook starts the viewer there on the first
`optimize`. A viewer you start by hand on another port needs that URL changed.

The repository's `.claude/settings.json` registers it (the `PreToolUse` group that runs
`.claude/hooks/run_viewer_launch_hook.py`). To switch it off, remove that group, or start Claude Code with a settings file
that does not have it. With the plugin, disable or uninstall the plugin (`claude plugin disable optivibe@optivibe`).

## Known limits

A `wall_s` of `inf` or a string in `result.json` shows `NaN:NaN` (the harness never writes one). On Windows a harness replace onto a PNG the
viewer is reading can fail. Page choices: `q` and `s` ride in run links; a past run draws like a finished one;
an answering save lists the finding it answers; the model column is not sortable; the list opens sorted by `when`, newest first; a first click sorts `run`,
`state` and `when` ascending and the other columns descending; a run name over 22 characters is cut in the middle under 900 px.

The lens request `/api/lens` carries `png_rev` (`<mtime_ns>-<size>` of the PNG) and the PNG URL is `/png?id=..&v=<png_rev>` (the server ignores `v`), so a re-rendered PNG is a new image;
while the PNG view is open each state poll re-reads the lens (never the PNG) to see a new `png_rev`. A failed PNG load shows `PNG not ready yet` with a `retry` button (a click, no timer). `/api/state`
sends only the candidate fields the page reads and an `ETag` (the state without `server_now`); the poll sends `If-None-Match` and keeps its state on a 304.

Aberration tabs: a review folder nested below a subfolder of the run (`<run>/sub/review_<n>`) is not a supported layout; a figure rendered there is read from the run folder's own `review_<n>`. A refused call counts as a lens change when its logged return says so, or when the log cut the return (a `...[truncated N chars]` ending), since the cut may have hidden the flag; an uncut refusal without the flag is no change. A save whose return does not begin with the usual `ok`, `design_name`, `label`, `seq` keys sets no current save, so its reviews are not shown. A design name holding a quote or a non-printable character sets no current save either.

With `--quit-unviewed`, a browser that sends no `Sec-Fetch-Site` counts a request to `/` with no `Referer` as a view, and a `Referer` on 127.0.0.1 or localhost counts whatever its port; the only effect is that the server stays up longer.

## Keys

`Left` / `Right` candidate (pins), `Home` first, `End` follow, click a table row (or a face on the drawing) to highlight
that surface, `Up` / `Down` move the selected row, `r` ranked view, `+` `-` `0` or `Ctrl`+wheel zoom, `b` the BEST save, `l` back to the run list (browse mode),
`Esc` backs out in this order: PNG view, ranked table, selected row, follow.
