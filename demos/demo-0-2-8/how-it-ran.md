# How the runs were set up, run and graded

[← All 0.2.8 demos](README.md)

## The task

Each agent got a written brief and, for the 10x only, a seed lens file; beyond those, it had only the harness described
in the next section.

Three tool words recur. **Monte Carlo** is the tolerance tool's mode that perturbs the lens many times and traces each
build in OpticStudio. **Gauge** is its fast in-loop mode: a linear model of the build that estimates the yield without
tracing every build; the tool's own note calls it a screen and the Monte Carlo the judge. **Push** is a lateral shift of
one element or cemented group, set at assembly to recover image quality.

Each brief has the same five parts:

- the **gate**: every nominal target; a lens that misses one fails whatever its yield;
- the **score**: the share of simulated builds that pass the brief's as-built rule;
- the **rule**: the tolerances the grade uses;
- the agent's **instrument**: what it may use to estimate yield in the loop;
- the **grade**: what the judge runs after delivery.

Five set a yield target of 80 % and the LWIR brief 75 %, all stated as "a target, not a gate", and required both reviews (layout, and
aberration) on the first lens that passes the gate and again before the lens is promoted.

### How each brief compares with lenses on sale

Each brief was checked against sold lenses by a research pass that reads makers' datasheets and published designs and
grades every spec item as too tight, about right, too loose, or not publicly benchmarked. The LWIR brief was checked
before its run and changed on the result (track, aspheres, germanium, the materials rule); the other four were checked
after their runs and left as run. Makers rarely publish contrast at a given frequency, thermal behaviour or yield, so
those items are mostly "not publicly benchmarked": the judge settles them, not a datasheet. The full reports are not
included in this folder.

Each demo page gives its own lens's comparison.

## What the agent and the harness did

Claude Opus 5.5 designed each lens through the OptiVibe MCP server in Claude Code; Claude Sonnet 5.5 ran the reviewer
subagents. The agent had:

- the server's tools, plus Read, Write, Glob, Grep, Skill, Agent, Task, SendMessage and ToolSearch;
- five shared skills (`optimize-loop`, `design-vision-review`, `design-aberration-review`,
  `design-tolerance-desensitize`, `design-glass-matching`), plus `design-athermal` for the LWIR run;
- five subagent definitions;
- six hook scripts on tool calls, turn ends and subagent ends.

These counts describe the bench the runs used. The shipped repository differs: it has six subagent definitions
(the tolerance analyst among them), and none of its hooks runs on subagent ends.

The brief allowed the local optimizer only.

| lens | start | minutes | designer calls | reviewer calls | optimizer runs | saves | reviewer dispatches |
|---|---|---|---|---|---|---|---|
| 10x objective | 60x seed | 122 | 444 | 398 | 32 | 23 | 19 |
| camera, one asphere | none | 93 | 325 | 202 | 17 | 11 | 13 |
| camera, spherical | none | 82 | 360 | 200 | 21 | 9 | 10 |
| camera, 2/3-inch, spherical | none | 63 | 232 | 140 | 5 | 8 | 10 |
| LWIR lens | none | 48 | 285 | 94 | 6 | 12 | 7 |
| scan lens | none | 33 | 249 | 96 | 9 | 7 | 7 |

Optimizer runs count the runs that executed (refused calls left out). Saves include saves that only record an answer to
a review. The subsections below count the first four runs; the 2/3-inch and LWIR runs came later and appear only in this
table and in their own results sections.

### Typed tools and their read-backs

Every promotion went through `promote_best`, which checks that the file on disk is the reviewed file, that its
clearances pass, and that every layout finding in scope has a recorded answer. All four final promotions passed the
identity and clearance checks. The layout findings answered at that point were 25 of 25 (10x), 10 of 10 (spherical
camera) and 9 of 9 (scan lens); the camera with one asphere had none to answer.

A tool that cannot do what it is asked says so and opens nothing: [the 10x page](objective-10x.md#the-instrument-and-the-grade) shows the gauge
refusing a list of thresholds.

### Reviewer subagents

A layout reviewer reads a saved drawing; two aberration reviewers read the ray fan and the field curvature and
distortion plots. Over the four runs the agent sent 7 / 5 / 4 / 3 layout reviews and 12 / 8 / 6 / 4 aberration reviews
(in each run, one more layout review than aberration pairs). Reviewer findings are advice: the agent answers each one,
and nothing a reviewer says edits the lens. Two examples from the scan lens:

- **A finding acted on.** On the first passing lens the layout reviewer flagged a thin third element, a thick front
  element in the cemented doublet and two steeply bent surfaces. The agent added angle-of-incidence and thickness
  constraints and saved the next candidate, which is the lens it delivered.
- **The agent checked a reviewer's concern against the measured spot.** The field-curvature reviewer estimated the corner blur at "17 um full
  width" from about 150 µm of astigmatism, and marked it as its own arithmetic. The agent answered with the measured
  corner spot, 3.85 µm RMS radius, which the judge's read confirms (3.853 µm). The two are not the same measure (full
  width against RMS radius), and the reviewer's figure was an estimate.

### The review gate

In every run (4 of 4) the first `promote_best` was refused. The scan lens's refusal read:

> "Review incomplete: seq 5 (sha ac2ef5f7edf9) is not fully reviewed. aberration: renders done, not checked: Grep one
> quoted value in …fan_c2_body.data.json. seq 4 is fully reviewed: promote it, or review seq 5. A review covers the lens
> until the next call that changes it."

Each time the agent then read or searched the reviewer's data file, and the next `promote_best` went through 4.7 / 7.3 /
8.2 / 4.8 seconds after the refusal. The gate checks that both reviews ran on this exact lens file and that the agent
read or searched the reviewer's raw data file. It does not check what the agent looked up there, or that the reviewer
was right.

The same review check also holds other work on an unreviewed candidate. In the 10x run a gauge read was held: "Review
hold, not a permission denial: checkpoint seq 14 … has no complete review yet. Finish one of these reviews (your pick),
then go on …". The agent finished a review lookup and then read the gauge. Holds of this kind: 1 / 2 / 1 / 1, on a yield
read (10x), an optimize run (camera, one asphere) and a save made without its drawing (three runs); none was on a
promotion.

In the camera run with one asphere, the reviewers' data files for two earlier reviews show the primary wavelength at
486.1 nm, where the brief requires 587.6 nm. The agent read those files (logged), reported that they showed this,
reordered the wavelengths to put 587.6 nm first, re-ran its 200-build yield and promoted that lens; the review of the
promoted lens shows 587.6 nm. The causal link is the agent's statement. The judge read a primary wavelength of 587.6 nm
on the delivered file.

Each brief asked for a promotion refusal to be reported verbatim. The camera runs' final reports say there was none, and
the scan run's report does not mention it; the hook logs show one in each run. Read the logs, not the reports, for
harness events.

### The design-rule hook

A hook refuses `optimize` when the merit function has changed since the agent last read its rows back:

> "T2: the merit function changed since it was last read back. Missing: a read of the operand rows. Call
> serialize_merit, check the rows, then optimize again."

This hook belongs to the bench the runs used and is not in the shipped repository, so its text is not found there.
11 calls were refused with this text over the four runs (3 / 3 / 4 / 1). In the camera run with one asphere, one more
refusal was for a kept candidate with no layout review yet.

### The run clock

A run-clock hook showed the time used and left (43 / 27 / 21 / 17 notes) and checks each attempt to finish. In the 10x
run, whose bounds carry the yield target, it sent the agent back twice. At 6597 s:

> "Not done: the yield is the score, and the target is 0.80. No gauge read of the promoted lens has returned a yield;
> gauge reads of other lenses do not count. Load the promoted lens and read the gauge on it. 40 min of the budget are
> left, 20 of them kept for the final measure, save, promote and report. …"

The agent read the gauge (4.6 %). At 6804 s it was sent back again ("The latest gauge yield read of the promoted lens
is 0.046. 37 min of the budget are left …"). It ran one more round, read 6.7 % on the gauge, had the new lens
reviewed, promoted it in place of the earlier one, and was let finish at 7289 s.

The lens promoted before the stop check was never judged, so this page can say the gauge reading rose from 4.6 % to
6.7 %; it cannot say the judged yield rose. The other three runs had no yield bar armed in the clock (see [Limits](limits.md)).

## How it was graded

- **10x.** 2000 simulated builds of the delivered lens, refocus plus one lateral push of up to 0.05 mm, the brief's
  tolerance budget, each field's RMS wavefront error against its own as-built limit (0.07 / 0.085 / 0.091 / 0.10 waves).
  Before the full run the judge probed three push groups on 200 builds each; two finished (50.5 % and 40 %) and
  one hit its 900 s cap unjudged. The chosen group is the higher of the two that finished.
- **Camera, scan and LWIR lenses.** The challenge's tolerance rules (for the judged cameras, also the camera-grade
  table; for the LWIR lens, the infrared table in [Tolerance tables](tolerance-tables.md)), each as a normal draw with sigma one third of the bound,
  one axial adjustment within the stated travel, a 200-build screen then 1000 builds on a different seed. Every as-built
  rule is a ratio that passes at ≤ 1, and the merit is the worst ratio; a build passes when that ratio is ≤ 1, every ray
  traced, and the adjustment stayed inside its travel. Pass counts carry a 95 % Wilson interval.
- **The judged file.** The camera and scan judges work on a copy of the delivered file with their own fields and a tilt
  break before the image (for the detector or target tilt); for the camera the judge also switches ray aiming to robust
  mode.

[← All 0.2.8 demos](README.md)
