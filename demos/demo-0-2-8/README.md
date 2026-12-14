# Demo: one unattended agent per lens, from brief to judged as-built yield

![The 10x / NA 0.45 objective the agent delivered, as OpticStudio draws it](objective-10x-layout.png)
![The 16 mm f/2.8 camera lens (one asphere allowed) the agent delivered](camera-asphere-layout.png)
![The dual-band telecentric scan lens the agent delivered](scan-lens-layout.png)
![The 16 mm f/2.8 camera lens on a 2/3-inch sensor, spherical only; the lens is small because the 500 mm object is drawn](camera-23in-spherical-layout.png)
![The 25 mm f/1.0 passive athermal LWIR lens the agent delivered, with the detector's germanium window](lwir-layout.png)

**Six briefs, six reported runs, no human during the run (the 10x brief was launched twice; the first launch ended
with no lens promoted, see Limits). Five of the six started from no seed lens, and every run used local optimization
only. In each run one designing agent worked inside the harness: its
reviewer subagents, skills, hooks and typed tools. Five lenses passed their nominal targets (by the agents' reads, with
the main ones re-read by the judge) and were judged; the sixth missed and was not.** An independent Monte Carlo judge
then built each judged lens many times in simulation.

Two labels say who measured a number. "Re-read by the judge" means the judge measured it on a fresh load of the
delivered file (its checksum equals the promoted file's in all five judged runs). "The run's own reading" means the
agent measured it during the run and nobody re-read it.

The camera and scan-lens briefs come from a written lens-design challenge: a set of target sheets with a tolerance table
for each lens. "The challenge's tolerance rules" means that table as the brief states it. For the camera lenses this
page calls the challenge's table the **higher-precision camera-grade table**: it is tight for a camera, so every judged
camera lens was also graded, after its run, on a looser **camera-grade table** (radius ±0.20 %, centre thickness
±50 µm, air spacing ±30 µm, group decenter ±25 µm, group tilt ±3′, index ±0.0005, detector tilt ±3′). The 1.1-inch
camera agent designed to the higher-precision table and never saw the camera-grade one; the 2/3-inch agent's brief
named the camera-grade table. The camera-grade result is each camera's headline below.

**A yield is relative to its tolerance table.** The same lens passes more builds on a tighter table and fewer on a
looser one; for a lens with nominal margin, tight enough tolerances make nearly every build pass. So each yield below is read with its table, and
yields on different tables are not compared. Every table is listed in "Tolerance tables" at the end of this page.

| lens | judged yield | what was judged | target in the brief |
|---|---|---|---|
| 10x / NA 0.45 microscope objective | **52.4 %** (1048 of 2000 builds) | 2000 builds; refocus plus one lateral push of up to 0.05 mm; each field against its own as-built wavefront limit | 80 % |
| 16 mm f/2.8 camera lens, one asphere allowed (1.1-inch sensor, the challenge) | **60.1 %** (601 of 1000; 95 % interval 57.0 to 63.1 %) | the camera-grade table; 1000 builds after a 200-build screen; normal draws, sigma = bound / 3; one axial focus adjustment within ±0.10 mm. On the higher-precision camera-grade table it designed to: 97.2 % (972 of 1000) | 80 % |
| 16 mm f/2.8 camera lens, spherical only, 2/3-inch sensor (our smaller-format variant) | **83.9 %** (839 of 1000; 95 % interval 81.5 to 86.0 %) | the camera-grade table, as for the 1.1-inch lens. On the higher-precision camera-grade table: 98.7 % (987 of 1000) | 80 % |
| dual-band telecentric scan lens | **100 %** (1000 of 1000; 95 % interval 99.6 to 100 %) | the challenge's tolerance rules; 1000 builds after a 200-build screen; normal draws, sigma = bound / 3; one axial target adjustment within ±0.15 mm | 80 % |
| 25 mm f/1.0 LWIR thermal lens, passive athermal, −40 to +80 °C | **88.9 %** (889 of 1000; 95 % interval 86.8 to 90.7 %) | an infrared table we set (the camera-grade values with index ±0.0010); 1000 builds after a 200-build screen; one axial focus adjustment within ±0.10 mm; graded at 20 °C | 75 % |
| 16 mm f/2.8 camera lens, spherical only (1.1-inch sensor) | not judged | missed four of five 60 lp/mm contrast targets nominally | 80 % |

What to read from the table:

- **The 1.1-inch camera lens beat its brief's 80 % target on the table the brief named** (the higher-precision
  camera-grade table, 97.2 %) **and missed it on the looser camera-grade table** (60.1 %), which the agent never saw and
  which this page uses as its headline. The two grades also differ in judge rule. Section "As built", under the camera
  results, gives both grades.
- **On a 2/3-inch sensor, the spherical camera lens met its target on the camera-grade table** (83.9 %), with the same
  per-field contrast targets on a smaller image circle. Of its 161 failed builds, 128 reached the ±0.10 mm focus
  limit and 33 failed with focus inside it. Section "16 mm f/2.8 camera lens on a 2/3-inch
  sensor" gives both grades.
- **The LWIR lens met every nominal and thermal target and its yield target** (88.9 % against 75 %). With focus fixed at
  20 °C, the model passed all five temperature checks; the agent chose its materials (chalcogenide, ZnSe and germanium)
  to offset the thermal focus shift and used the thermal tool only to measure. The thermal numbers are the run's own,
  on extrapolated material data, and the 88.9 % is graded at 20 °C only. Section "25 mm f/1.0 LWIR lens".
- **The 10x missed its yield target.** The agent's own yield instrument read 6.7 % at one threshold for all fields
  where the judge measured 52.4 % at each field's own limit. Section "The instrument and the grade", under the 10x
  results, says why the two differ.
- **The spherical-only camera lens failed its nominal gate,** so it has no judged yield. The camera brief that allows
  one asphere gave a lens that passed and was judged. That is one run each: a hint, not an effect (see Limits).
- **Run time.** The runs took 122 minutes (10x), 93 (camera, one asphere), 82 (camera, spherical), 63 (camera,
  2/3-inch) and 33 (scan lens) against a 150-minute cap, and 48 (LWIR) against a 180-minute cap.
- **One run each.** Each claim here rests on one reported run per brief; the 10x brief was launched twice, and this page
  reports the second launch (see Limits).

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

- **10x objective, from a seed.** Rework a finished 60x / NA 0.9 dry apochromat into a 10x objective: focal length 20 mm
  ± 1 %, NA 0.45 ± 0.02, working distance ≥ 5 mm to the rim of the last surface, track ≤ 90 mm, the seed's element
  count, spherical surfaces only. Nominal RMS wavefront error ≤ 0.050 / 0.0625 / 0.0675 / 0.075 waves at 0 / 0.5 / 0.7 /
  1.0 field. As built: < 0.07 / 0.085 / 0.091 / 0.10 at every field, with refocus plus one lateral push. Instrument: the
  tolerance tool's sensitivity, gauge and push-picking modes; no Monte Carlo by the agent. Grade: 2000 builds.
- **16 mm f/2.8 camera lens, no seed, at most one asphere.** Object at 500 mm; 60 lp/mm contrast (lower of sagittal and
  tangential) ≥ 0.68 / 0.60 / 0.52 / 0.40 / 0.28 at image heights 0 / 2.75 / 5.50 / 7.00 / 8.80 mm, floors at 100 lp/mm
  too, distortion ≤ 3.5 %, track ≤ 70 mm, at most 11 elements. As built: 60 lp/mm contrast ≥ 0.55 / 0.48 / 0.42 /
  0.32 / 0.20 and distortion ≤ 4.0 %, at one focus adjustment of up to ±0.10 mm. Instrument: a merit function the
  agent builds itself, run through the tolerance tool. Grade: 200, then 1000 builds.
- **The same camera brief, spherical only.** The text is the same except "spherical surfaces only" in place of the
  asphere allowance.
- **The same spherical camera on a 2/3-inch sensor (our variant, not from the challenge).** Image heights 0 / 1.72 /
  3.44 / 4.38 / 5.50 mm with the same contrast targets and as-built floors per field; the brief named the camera-grade
  table, and its in-loop budget the closest preset to it.
- **Dual-band telecentric scan lens, no seed.** Two bands (810 to 890 nm and 1000 to 1100 nm), focal length 35.8 mm, a
  25-point scan grid to ±7.5 degrees, scan-law position error ≤ 70 µm, chief-ray incidence ≤ 1.0 degree, RMS spot ≤ 6 /
  8 µm, band separation ≤ 15 µm, at most 8 elements and 2 aspheres. As built: spot ≤ 9 / 11 µm, position ≤ 100 µm,
  incidence ≤ 1.5 degrees, separation ≤ 25 µm, at one target adjustment of up to ±0.15 mm. Instrument and grade as for
  the camera.
- **25 mm f/1.0 passive athermal LWIR lens, no seed (our brief; the challenge sheet has no infrared lens).** An uncooled
  640 × 512, 17 µm bolometer behind a 1.0 mm germanium window; 8 / 10 / 12 µm; contrast at 29.4 lp/mm (the detector's
  limit) ≥ 0.40 at five fields to 6.97 mm; distortion ≤ 2 %, edge relative illumination ≥ 85 %, at most 4 elements and
  3 aspheres, no diffractive surface, first vertex to detector ≤ 40 mm. Thermal gate: in an aluminium barrel, focus set
  once at 20 °C, worst RMS wavefront ≤ 0.15 waves and focal length within 1 % at −40, −10, 20, 50 and 80 °C. As built,
  at 20 °C: contrast ≥ 0.30 at every field and distortion ≤ 2.5 %, one focus adjustment of up to ±0.10 mm. The brief was
  checked against sold lenses before the run, and the athermal skill was added for it; cap 180 minutes.

### How each brief compares with lenses on sale

Each brief was checked against sold lenses by a research pass that reads makers' datasheets and published designs and
grades every spec item as too tight, about right, too loose, or not publicly benchmarked. The LWIR brief was checked
before its run and changed on the result (track, aspheres, germanium, the materials rule); the other four were checked
after their runs and left as run. Makers rarely publish contrast at a given frequency, thermal behaviour or yield, so
those items are mostly "not publicly benchmarked": the judge settles them, not a datasheet. The full reports are not
included in this folder.

- **16 mm camera, 1.1-inch.** The class is sold: 16 mm f/2.8 lenses for 1.1-inch sensors from Edmund Optics and Tamron,
  and a faster one from Kowa. The brief's 3.5 % distortion cap is far looser than those products publish (0.2 to
  0.5 %), and its ≥ 12 mm rear clearance is slightly tight (one product ships at 11.9 mm). A published tolerancing study
  found that one focus adjustment alone did not reach its yield target, which fits this lens's 60.1 % on the
  camera-grade table.
- **16 mm camera, 2/3-inch.** Sold by Kowa, Basler (a 16 mm f/2.8) and Navitar. Distortion and the 100 lp/mm floors are
  looser than products publish, and f/2.8 is slower than most stocked lenses. The check also notes that the brief's
  draw rule (sigma one third of each bound) is stricter than the tolerancing tool's default (a bound of two sigma).
- **Dual-band scan lens.** Single-band f-theta scan lenses with wider scan angles and larger pupils are catalog products,
  so the geometry, envelope and asphere allowance are ordinary practice. No maker in the check sells a dual-band
  850 / 1050 nm scan lens, so the scan-law, spot and band-separation gates have no published counterpart; the check
  names the band separation as the hardest item.
- **10x / NA 0.45 objective.** At the edge of what is sold: the closest catalog 10x objectives (Navitar's 10X HR, Evident's
  UPLXAPO10X) stop at NA 0.40, so NA 0.45 with ≥ 5 mm working distance on a spherical-only form is custom territory.
  Focal length, working distance, field and tube format match products. The 10x tolerance budget matches published
  high-precision shop grades where those exist.
- **25 mm LWIR lens.** 25 mm f/1.0 athermalized LWIR lenses for 17 µm detectors are catalog products rated to −40 or
  −45 °C and +80 °C (operating ranges); no product in the check publishes contrast or focus drift over temperature. See
  the LWIR results section.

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

A tool that cannot do what it is asked says so and opens nothing: section "The instrument and the grade" shows the gauge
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
6.7 %; it cannot say the judged yield rose. The other three runs had no yield bar armed in the clock (see Limits).

## How it was graded

- **10x.** 2000 simulated builds of the delivered lens, refocus plus one lateral push of up to 0.05 mm, the brief's
  tolerance budget, each field's RMS wavefront error against its own as-built limit (0.07 / 0.085 / 0.091 / 0.10 waves).
  Before the full run the judge probed three push groups on 200 builds each; two finished (50.5 % and 40 %) and
  one hit its 900 s cap unjudged. The chosen group is the higher of the two that finished.
- **Camera, scan and LWIR lenses.** The challenge's tolerance rules (for the judged cameras, also the camera-grade
  table; for the LWIR lens, the infrared table above), each as a normal draw with sigma one third of the bound,
  one axial adjustment within the stated travel, a 200-build screen then 1000 builds on a different seed. Every as-built
  rule is a ratio that passes at ≤ 1, and the merit is the worst ratio; a build passes when that ratio is ≤ 1, every ray
  traced, and the adjustment stayed inside its travel. Pass counts carry a 95 % Wilson interval.
- **The judged file.** The camera and scan judges work on a copy of the delivered file with their own fields and a tilt
  break before the image (for the detector or target tilt); for the camera the judge also switches ray aiming to robust
  mode.

## Results

The tables below use the two labels defined at the top of the page.

### 10x / NA 0.45 objective

| | axis | 0.5 field | 0.7 field | 1.0 field |
|---|---|---|---|---|
| RMS wavefront error, waves (re-read by the judge) | 0.0435 | 0.0457 | 0.0510 | 0.0693 |
| nominal limit | 0.050 | 0.0625 | 0.0675 | 0.075 |
| as-built limit | 0.07 | 0.085 | 0.091 | 0.10 |

The agent's own reads of the four wavefront values agree with the judge's to 4 decimals.

| | measured | target | who measured |
|---|---|---|---|
| focal length | 20.0003 mm | 20 mm ± 1 % | re-read by the judge |
| working distance, at the vertex | 5.870 mm | — | re-read by the judge |
| clearance | passes | no violations | re-read by the judge |
| NA, real marginal ray | 0.4499 | 0.45 ± 0.02 | the run's own reading |
| working distance, at the rim | 5.15 mm | ≥ 5 mm | the run's own reading |
| total track | 78.02 mm | ≤ 90 mm | the run's own reading |
| thickest centre / thinnest glass edge / smallest air gap | 7.90 / 1.236 / 0.517 mm | ≤ 8 / ≥ 1.0 / ≥ 0.5 mm | the run's own reading |
| field sag, S / T | 0.42 / −0.32 µm | ≤ 5 µm | the run's own reading |

**As built.** 2000 builds, with refocus plus one push of up to 0.05 mm on the cemented group the judge picked, which is
the group the agent chose. The tolerance budget is as the brief stated. A build passes when every field meets its own
as-built limit.

| builds passing | yield | 95 % interval | mean worst ratio | 90th-percentile worst ratio | builds at the push limit | target |
|---|---|---|---|---|---|---|
| 1048 of 2000 | **52.4 %** | 50.2 to 54.6 % | 1.032 | 1.308 | 0 | 80 % |

A worst ratio is the largest of the four field values divided by its limit; a build passes at ≤ 1. The nominal lens has
a worst ratio of 0.693. **The target was missed by 27.6 points: about one build in two misses the as-built limits.**

#### The instrument and the grade

The brief named a per-field as-built rule and the gauge as the in-loop instrument. The agent's first gauge call passed
the four limits as a list, and the tool refused: "threshold takes ONE number in mode='gauge', got a list; nothing was
opened". Every gauge read after that used one threshold, 0.085 waves, for all four fields. The last read was 6.73 %
over 10 000 model builds; by field, against 0.085: 75.9 / 68.4 / 54.5 / 9.8 %. The judge, at each field's own limit,
measured 52.4 %.

Two things differ between those numbers:

- **One threshold against four.** 0.085 is looser than the rule on axis (0.07) and tighter at full field (0.10), where
  the gauge read 9.8 %.
- **A linear model of the build against ray-traced builds.**

The gauge also used 10,000 model builds against the judge's 2,000. How much of the 45.7-point gap each difference
explains was not measured. The agent's report says so itself: "The gauge accepts
only one threshold, so these are not readings at the brief's per-field limits." The agent used the gauge 13 times (9
returned a yield), the sensitivity mode 6 times and one desensitize call; it did not use the push-picking mode.

### 16 mm f/2.8 camera lens, one asphere allowed

The delivered lens has 7 elements in 5 groups and one even asphere.

| 60 lp/mm contrast, lower of S and T | 0 mm | 2.75 mm | 5.50 mm | 7.00 mm | 8.80 mm |
|---|---|---|---|---|---|
| re-read by the judge | 0.802 | 0.765 | 0.765 | 0.758 | 0.742 |
| the run's own reading | 0.798 | 0.760 | 0.760 | 0.752 | 0.736 |
| nominal target | 0.68 | 0.60 | 0.52 | 0.40 | 0.28 |
| 100 lp/mm, the run's own reading | 0.640 | 0.576 | 0.574 | 0.574 | 0.582 |
| 100 lp/mm target | 0.45 | 0.28 | 0.28 | 0.10 | 0.10 |

| | measured | target | who measured |
|---|---|---|---|
| distortion | 3.10 % | ≤ 3.5 % | re-read by the judge |
| distortion | 3.000 % | ≤ 3.5 % | the run's own reading |
| focal length | 15.895 mm | 16.0 ± 0.2 mm | the run's own reading |
| working f-number | 2.817 | 2.80 ± 0.05 | the run's own reading |
| relative illumination, edge | 71.2 % | ≥ 45 % | the run's own reading |
| chief-ray angle, largest | 13.01° | ≤ 18° | the run's own reading |
| track | 66.000 mm | ≤ 70 mm | the run's own reading |
| rear vertex to sensor | 15.582 mm | ≥ 12 mm | the run's own reading |

The judge's and the agent's reads differ by 0.004 to 0.006 in contrast and 0.10 point in distortion. The judge switched
ray aiming to its robust mode; the cause of the difference is not established.

**As built.** Radius, thickness, spacing, group decenter and tilt, index and detector tilt, each a normal draw with
sigma = bound / 3. One axial focus adjustment within ±0.10 mm. A build passes when every field meets its own 60 lp/mm
floor and distortion is ≤ 4.0 %. The lens was graded twice, on the same judge seeds.

**Camera-grade table (the headline).** Radius ±0.20 %, centre thickness ±50 µm, air spacing ±30 µm, group decenter
±25 µm, group tilt ±3′, index ±0.0005, detector tilt ±3′. The agent did not design to this table.

| | builds | passing | yield | 95 % interval |
|---|---|---|---|---|
| screen | 200 | 127 | 63.5 % | 56.6 to 69.9 % |
| judge | 1000 | **601** | **60.1 %** | 57.0 to 63.1 % |

None of the 399 failed builds was untraceable. All 72 builds that reached the 0.10 mm travel limit also exceeded the
combined ratio limit (which includes a travel term). A variant with only the contrast rows in the merit also passed 127
of the same 200 screen builds, but with eight verdicts changing between the two, so the shares of contrast and
distortion in the full grade were not isolated. Which field fails most was not measured. Median worst ratio 0.942,
90th percentile 1.187. A near-zero-tolerance check (one millionth of the table) passed 50 of 50 first.

**The higher-precision camera-grade table (the challenge's table; what the agent designed to).** Radius ±0.10 %, centre thickness ±30 µm, air spacing ±25 µm,
group decenter ±15 µm, group tilt ±2′, index ±0.0002, detector tilt ±3′.

| | builds | passing | yield | 95 % interval |
|---|---|---|---|---|
| screen | 200 | 197 | 98.5 % | 95.7 to 99.5 % |
| judge | 1000 | **972** | **97.2 %** | 96.0 to 98.1 % |

In this judge, 974 builds met every optical ratio and 2 of them reached the 0.10 mm travel limit, so the yield is 972 by
the rule and 974 without the travel limit. Median worst ratio 0.780, 90th percentile 0.888.

The two grades differ in more than the table. The camera-grade judge carries a row that steers the focus adjustment
inside its travel, and it assigns thickness errors in the last group to the detector position, so the back gap carries
only the adjustment. The earlier judge had neither. How much of the drop from 97.2 % to 60.1 % comes from the judge
rule rather than the table was not measured.

### 16 mm f/2.8 camera lens, spherical only (not judged)

**The lens failed the gate, so it was not judged.** All of this section is the run's own reading; nothing here was
re-read. The tool return does not label its five series by image height, so the columns are in the order the run
reported them (fields 1 to 5).

| | field 1 | field 2 | field 3 | field 4 | field 5 |
|---|---|---|---|---|---|
| 60 lp/mm contrast | 0.577 | 0.640 | 0.398 | 0.224 | 0.074 |
| 60 lp/mm target (0 / 2.75 / 5.50 / 7.00 / 8.80 mm) | 0.68 | 0.60 | 0.52 | 0.40 | 0.28 |
| 100 lp/mm contrast | 0.366 | 0.416 | 0.287 | 0.036 | 0.018 |
| 100 lp/mm target | 0.45 | 0.28 | 0.28 | 0.10 | 0.10 |

Four of five fields miss at 60 lp/mm and three of five at 100 lp/mm. Distortion 3.34 %, edge relative illumination
89.8 %, track 63.99 mm and 11 elements all pass.

### 16 mm f/2.8 camera lens on a 2/3-inch sensor, spherical only

**Our smaller-format variant of the camera brief, not part of the challenge.** The same 16 mm f/2.8 at 500 mm, spherical
surfaces only, on a 2/3-inch sensor: image heights 0 / 1.72 / 3.44 / 4.38 / 5.50 mm with the same per-field contrast
targets and as-built floors as the 1.1-inch brief. The agent delivered 7 elements, all spherical, in 63 minutes.

| 60 lp/mm contrast, lower of S and T | 0 mm | 1.72 mm | 3.44 mm | 4.38 mm | 5.50 mm |
|---|---|---|---|---|---|
| re-read by the judge | 0.779 | 0.778 | 0.793 | 0.806 | 0.667 |
| the run's own reading | 0.775 | 0.774 | 0.788 | 0.802 | 0.663 |
| nominal target | 0.68 | 0.60 | 0.52 | 0.40 | 0.28 |
| 100 lp/mm, the run's own reading | 0.610 | 0.610 | 0.658 | 0.662 | 0.489 |
| 100 lp/mm target | 0.45 | 0.28 | 0.28 | 0.10 | 0.10 |

| | measured | target | who measured |
|---|---|---|---|
| distortion | 2.98 % | ≤ 3.5 % | re-read by the judge |
| distortion | 2.83 % | ≤ 3.5 % | the run's own reading |
| focal length | 15.961 mm | 16.0 ± 0.2 mm | the run's own reading |
| working f-number | 2.837 | 2.80 ± 0.05 | the run's own reading |
| relative illumination, edge | 94.0 % | ≥ 45 % | the run's own reading |
| chief-ray angle, largest | 11.2° | ≤ 18° | the run's own reading |
| track | 57.19 mm | ≤ 70 mm | the run's own reading |
| rear vertex to sensor | 12.4995 mm | ≥ 12 mm | the run's own reading |

**As built.** The same draw rule, floors and ±0.10 mm focus adjustment as the 1.1-inch lens, graded on both tables with
the same judge rule (the travel row included) and the same seeds, so the two grades differ only by the table.

| | camera-grade table | higher-precision camera-grade table |
|---|---|---|
| screen | 172 of 200 (86.0 %; 80.5 to 90.1 %) | 200 of 200 (100 %; 98.1 to 100 %) |
| judge | **839 of 1000 (83.9 %; 81.5 to 86.0 %)** | **987 of 1000 (98.7 %; 97.8 to 99.2 %)** |
| builds at the ±0.10 mm travel limit | 128 | 9 |
| over a limit with focus inside travel | 33 | 4 |
| untraceable | 0 | 0 |

No build passed the camera-grade table and failed the higher-precision one. A near-zero-tolerance check (one millionth
of the table) passed 50 of 50. Only 33 of the 1000 builds (3.3 %) failed with focus inside the ±0.10 mm travel.

**Most failed builds on the camera-grade table reached the focus limit.** 128 of the 161 failed builds reached the
±0.10 mm travel limit; 33 were over a limit with focus inside travel. How many of the 128 would pass with more travel
was not measured, so the judged yield stays 83.9 % under the brief's rule. The ±0.10 mm is the challenge's assembly
allowance, not a property of the glass: the tolerances move this lens's focus further than it allows. The judge's
travel guide reads up to about 0.15 low in ratio on negative focus moves (cause not found), and which field fails most
was not measured.

The agent's own estimate was 165 of 200 (82.5 %), on the closest preset to the camera-grade table and with a focus
compensator of about ±0.5 mm, not ±0.10 mm.

### 25 mm f/1.0 LWIR lens, passive athermal

**Every nominal and thermal target passed.** The agent chose a 4-element Petzval-type form with the stop in front:
chalcogenide (IRG26), ZnSe, chalcogenide, and a weak germanium meniscus, then the detector window. Its stated reason:
a positive chalcogenide and negative ZnSe pair can correct colour and cancel the aluminium barrel's focus shift at the
same time. It never used the thermal tool's optimizer; ordinary local optimization at 20 °C kept the balance, and the
thermal tool measured it.

| 29.4 lp/mm contrast, lower of S and T | 0 mm | 3.48 mm | 4.88 mm | 6.00 mm | 6.97 mm |
|---|---|---|---|---|---|
| re-read by the judge | 0.547 | 0.493 | 0.546 | 0.538 | 0.474 |
| the run's own reading | 0.541 | 0.488 | 0.541 | 0.530 | 0.467 |
| nominal target | 0.40 | 0.40 | 0.40 | 0.40 | 0.40 |

| | measured | target | who measured |
|---|---|---|---|
| distortion | 0.597 % | ≤ 2.0 % | re-read by the judge |
| focal length | 25.000 mm | 25.0 ± 0.3 mm | re-read by the judge |
| working f-number | 1.006 | 1.00 ± 0.03 | the run's own reading |
| relative illumination, edge | 85.6 % | ≥ 85 % | the run's own reading |
| first vertex to detector | 39.0 mm | ≤ 40 mm | the run's own reading |
| elements / aspheres / diffractive | 4 / 3 / 0 | ≤ 4 / ≤ 3 / 0 | the run's own reading |

**Thermal** (the run's own reading, `thermal` tool, aluminium 23.6e-6/K, focus set once at 20 °C):

| | −40 °C | −10 °C | 20 °C | 50 °C | 80 °C |
|---|---|---|---|---|---|
| worst RMS wavefront, waves (gate 0.15) | 0.105 | 0.091 | 0.083 | 0.081 | 0.089 |
| focal length, mm | 25.039 | 25.020 | 25.001 | 24.982 | 24.963 |
| free-refocus distance, mm (diagnosis only) | +0.018 | +0.009 | 0 | −0.009 | −0.017 |

In the model, the free-refocus offset is at most 18 µm from the 20 °C setting (+17.7 to −17.0 µm, a 35 µm span
across the 120 °C range). Every thermal number rests on catalog dn/dT data fitted near
1 µm and extrapolated to 8 to 12 µm; the agent flagged this, as the brief asked. Contrast at each temperature was not
measured.

**As built.** The infrared table (radius ±0.20 %, centre thickness ±50 µm, air spacing ±30 µm, element decenter ±25 µm,
element tilt ±3′, index ±0.0010, detector tilt ±3′), normal draws with sigma = bound / 3, one focus adjustment within
±0.10 mm, the window treated as part of the detector. Graded at 20 °C only.

| | builds | passing | yield | 95 % interval |
|---|---|---|---|---|
| screen | 200 | 180 | 90.0 % | 85.1 to 93.4 % |
| judge | 1000 | **889** | **88.9 %** | 86.8 to 90.7 % |

None of the 111 failed builds was untraceable. 45 reached the ±0.10 mm travel limit (12 of them met every optical
ratio and failed on travel alone) and 66 failed with focus inside travel. A diagnostic re-run of the 200 screen builds
with ±0.5 mm of travel and the travel row removed passed 182 against 180: 7 failures became passes, 5 passes became
failures and 13 failed both, so it cannot isolate the effect of extra travel. The agent and both reviewers name
high-order oblique aberration at the rim of the pupil at the edge field as the lens's limit. Median worst ratio 0.866,
90th percentile 0.999. A near-zero-tolerance check (one millionth of the table) passed 50 of 50.

The agent's own Monte Carlo read 69.5 to 71 % early in the run and 86.0 to 86.5 % late, on the same seed; the agent
reported that it could not explain the difference. Its estimates used a vendor preset and an uncapped refocus, so
the later values do not confirm the judge's 88.9 % (see Limits, item 6).

**Against lenses on sale.** Wavelength Optical Electronics lists a 25 mm f/1.0 athermalized family for 17 µm detectors
rated −45 to +80 °C; SAM's catalog has a focusable 25 mm f/1.0 athermalized lens (OP6413) rated −40 to +80 °C, detector
format not stated in our check. These are operating ranges, not fixed-focus test results. Separately, the literature check found a 4-element
120 mm f/1.1 passive design with 3 aspheres, a germanium element and a diffractive surface, studied to +65 °C; at five
times the focal length it is a different class, not a benchmark for this lens. The products in our check publish operating
ranges, not contrast or focus drift over temperature, and this run did not measure contrast over temperature either. The products are built hardware; this lens is a simulation on extrapolated
material data.

### Dual-band telecentric scan lens

The delivered lens has 5 elements in 4 groups (three singlets and a cemented doublet), all spherical, though the brief
allowed two aspheres.

| at all 25 grid points | band A | band B | target | who measured |
|---|---|---|---|---|
| worst RMS spot radius | 3.853 µm | 3.674 µm | ≤ 6 / ≤ 8 µm | re-read by the judge |
| worst scan-law position error | 10.66 µm | 10.25 µm | ≤ 70 µm | re-read by the judge |
| chief-ray incidence, worst | 0.032° | | ≤ 1.0° | re-read by the judge |
| band centroid separation, worst | 0.93 µm | | ≤ 15 µm | re-read by the judge |
| focal length | 35.7992 and 35.7994 mm in the two band configurations | | 35.8 ± 0.5 mm | the run's own reading |

The agent's own reads match the judge's to within 0.01 µm. By the run's own reading the pivot sits 18.84 mm before the
first vertex (target 10 to 22 mm) and the back gap is 30.62 mm (≥ 23 mm; the judge reads 30.615 mm).

**As built.** The challenge's tolerance rules: radius, thickness, spacing, group decenter and tilt, index and target
tilt, each a normal draw with sigma = bound / 3. One axial target adjustment within ±0.15 mm. A build passes when spot,
position, incidence and separation all meet the as-built limits at every grid point in both bands.

| | builds | passing | yield | 95 % interval |
|---|---|---|---|---|
| screen | 200 | 200 | 100 % | 98.1 to 100 % |
| judge | 1000 | **1000** | **100 %** | 99.6 to 100 % |

Worst build ratio 0.805, median 0.440; no build at the travel limit.

## Shortcomings, lens by lens

What each result does not show, in one place. The Limits section below gives the detail.

- **16 mm camera, 1.1-inch, one asphere.** Missed its yield target on the camera-grade table (60.1 % against 80 %);
  its 97.2 % is on the tighter higher-precision table it designed to, and the two grades also differ in judge rule.
  Which rule and field fail the builds was not isolated. Its last layout review returned no findings after failing to
  read 7 surface labels and making 24 failed tool calls. Its spherical-only sibling missed the nominal gate and was not judged.
- **16 mm camera, 2/3-inch, spherical.** Our smaller-format variant, not part of the challenge, and an easier format: it
  does not show the 1.1-inch problem solved. It met the 80 % target with an interval of 81.5 to 86.0 %. Of its 161
  failed builds, 128 reached the ±0.10 mm focus limit; how many more travel would recover was not measured, and the
  judge's travel guide reads up to about 0.15 low in ratio on negative focus moves (cause not found).
- **10x / NA 0.45 objective.** Missed its yield target by 27.6 points (52.4 %), and passed nominal only narrowly at full
  field. The agent steered on a gauge number (6.7 %) that was not the brief's score. The brief was launched twice; this
  is the second launch. The 10x tolerance budget matches high-precision shop grades where those are published (power,
  irregularity, thickness, tilt); its decenter, index and Abbe values and its push adjustment have no published
  benchmark.
- **Dual-band scan lens.** 100 % on the challenge's scan-lens table (tighter than the higher-precision camera table
  on every element tolerance except index, which is equal, with a wider ±0.15 mm adjustment), the only table it was graded on. The agent's own yield merit was a single-configuration stand-in that left out
  target tilt (the judge includes it), and the layout reviewer flagged the lens as hard to tolerance.
- **25 mm LWIR lens.** Our brief: the challenge sheet has no infrared lens, and its tolerance table is one we set. An
  athermal skill was added for this run. The thermal results are the run's own simulation (not re-read by the judge) on
  material data extrapolated from about 1 µm to 8 to 12 µm, contrast over temperature was not measured, and the yield is
  graded at 20 °C only (no build was carried through temperature). Its edge relative illumination passes by 0.6 points.
  The agent's own yield reads disagreed by 15 points on the same seed, for a reason it could not find. The products in our
  check publish operating ranges, not thermal contrast, to compare with.
- **Across all runs.** One reported run per brief, so nothing here says how often a run succeeds. The judges' tolerance tables
  hold aspheric coefficients fixed and do not tolerance surface irregularity, which flatters the aspheric lenses (the
  1.1-inch camera and the LWIR lens) somewhat. The harness sections, "what got worse" and the reviewer-error limits cover
  the first four runs only; the 2/3-inch and LWIR runs were not audited for those. Reviewers ran on a
  smaller model than the designer. The yields use different tables and judge rules, so they are not a ranking.

## What got worse, and what the agent left open

These are the agents' own reads and statements.

- **10x.**
  - Worse than the first passing lens: the delivered lens is worse at full field (0.0693 against 0.0580 waves) and
    longer (78.0 against 63.6 mm); the agent reported spending both on lowering sensitivity.
  - A finding declined: acting on a review finding, the agent tried a 32-degree ceiling on the steepest surface and
    declined it on gauge yield and track, which the agent's report calls a deviation from the brief's rule for declining
    a finding.
  - Left open: the agent ran six glass-swap trials aimed at lateral colour and never used the push-picking mode; its
    report lists as not tried the glass screen on six named surfaces and the rim-ray and spherochromatism rows. It also
    reported that the last optimizer run stopped at its 90 s budget, so the lens is not converged.
- **Camera, one asphere.** Distortion and edge relative illumination got worse from the start lens and stayed in spec
  (2.98 to 3.000 %, 84 to 71.2 %).
- **Camera, spherical.** Acting on a review moved the on-axis contrast from 0.705 (pass) to 0.577 (fail), while the
  outer two fields rose. The agent reported that a form change the reviewers suggested (split an element, move the stop)
  was not tried.
- **Scan lens.** The agent acted on the first layout review (the delivered candidate records those findings as acted)
  and, by its recorded answer, indirectly on one aberration finding; it accepted or agreed with two more, and declined
  the rest with a recorded reason, usually a measured spot or target figure.

## Limits

1. **One reported run per brief.** The camera has two briefs (one asphere allowed, spherical only), one run each; the
   10x brief was launched twice (limit 2). With one run per brief, nothing here says how often a run succeeds.
2. **This page's 10x is the second launch of the same brief.** The first launch ended after 69 minutes with nothing
   promoted. Its last act was to resume a glass-trial helper subagent, which runs in the background; the agent's last
   text says it will wait for that result, and the headless client stopped the helper 10 minutes later and the run
   ended. The bench now waits for background helpers, and did for this page's 10x run: the setting was in place before
   that launch started. Seven more scan-lens launches never started (no transcript, no candidates).
3. **The 10x missed its yield target: 52.4 % against 80 %.** Nominal passed at every field, narrowly at full field
   (0.0693 against 0.075).
4. **The 10x agent's instrument did not measure the brief's score.** The gauge takes one threshold, so the agent steered
   on a single-threshold number (6.7 %) far from the grade (52.4 %).
   - Two candidates read 6.9 % and 6.6 % and were not promoted (the agent reported dropping them on those reads);
     the delivered one read 6.7 % and, by the agent's report, was kept on a paired comparison. None of the dropped
     candidates was judged, so whether those calls were right is unknown.
   - The stop check that held the run used the same gauge number.
   - On three more reads the gauge refused: twice because the lens's nominal was outside its model, once because the
     folded rows carried too large a share of the change.
5. **Camera pair: a hint, not an effect.** With one asphere the lens passed and the judge measured 60.1 % on the
   camera-grade table (97.2 % on the higher-precision camera-grade table); spherical only, the lens missed four of five 60 lp/mm targets and
   was not judged. One run each. The 2/3-inch spherical lens met its targets and was judged (83.9 % and 98.7 %), but it
   is a smaller format, so it does not separate the asphere from the format.
6. **The agents' own yield estimates are not the grade, and each used a stand-in.**
   - Camera, one asphere: its own Monte Carlo read 197 of 200 on a merit of its own (by the agent's report, contrast
     floors and distortion), with the preset budget closest to the higher-precision camera-grade table (a vendor preset
     plus element decenter and tilt, as the brief directed; no detector-tilt row) and a refocus given no travel limit. The judge's screen also read 197 of 200. These
     are two different runs under different rules; the equal counts are a coincidence and do not confirm each other.
   - Camera, spherical: its own read was 45 of 50 against one merit threshold. The agent reported that this threshold
     averages the fields and that the share under the brief's per-field rule is "effectively 0 %": by its own reads
     the nominal lens already misses three as-built floors. That 90 % is not a yield.
   - Camera, 2/3-inch: its own Monte Carlo read 165 of 200 (82.5 %) on the closest preset to the camera-grade table,
     with a focus compensator of about ±0.5 mm in place of ±0.10 mm; the judge measured 83.9 %. Different rules again,
     so the closeness is not a confirmation.
   - Scan lens: its own reads were 200 of 200 twice; the tolerance list it passed has no row on the target, so target
     tilt is not in it, and the agent reported that the merit was a single-configuration stand-in. Its first two reads
     (186 and 161 of 200) used a different threshold, which the agent reported withdrawing. The judge's 1000 of 1000
     includes target tilt.
   - LWIR lens: its own Monte Carlo read 69.5 to 71 % early and 86.0 to 86.5 % late on the same seed, with a vendor
     preset and an uncapped refocus; the agent could not explain the difference. The judge measured 88.9 %. Different
     rules again, so the closeness of the later reads is not a confirmation.
7. **The yield stop check was armed on the 10x only.** The other five runs had no yield bar, so nothing in the harness
   held the spherical camera run, which stopped with the gate missed and 68 minutes unused, or checked the other four
   runs' yield before they stopped.
8. **How the judge sets the adjustment, and its travel.**
   - Compensator: the judge sets the adjustment on its whole pass merit, the worst ratio over every rule, with a
     damped-least-squares compensator of 3 cycles. A camera variant with only the contrast rows in the merit gave the
     same count as the full merit on the same 200 screen builds: 197 of 200 on the higher-precision camera-grade table, 127 of 200 on the
     camera-grade table.
   - Scan lens travel: the judge's merit carries a row on the adjustment's travel, so the compensator is steered inside
     its 0.15 mm. Without that row, an earlier judge (stopped unfinished) ran the compensator past travel on builds that
     met every optical ratio: 185 of 200 on the screen and 429 of 450 on the three judge chunks that finished, every
     fail a travel fail.
   - Camera travel: the camera-grade judge carries the travel row; 72 builds ended at the limit, all of them also over
     an optical limit. The earlier judge on the higher-precision camera-grade table had no travel row; there 2 builds passed every ratio
     and failed on travel alone (972 by the rule, 974 without it).
   - Budgets and merit rows: the 10x keeps its own budget and judge (2000 builds, refocus plus one push). The camera
     judges' pass merits hold 60 lp/mm contrast and distortion rows, plus the travel row in the camera-grade judge; the scan judge's holds spot, position,
     incidence, separation and the travel row.
9. **"Hard to tolerance" did not predict the judged yield.** In the first four runs the layout reviewer's last reply
   flagged all four delivered lenses as hard to tolerance, including the camera and scan lenses, judged at 97.2 % and 100 % under the
   challenge's tolerance rules. On the camera-grade table the camera lens fell to 60.1 %, so the flag fits the camera
   once the table is loosened; the scan lens was not re-graded. The flag is the reviewer's judgment from the drawing and the edge-field angles of
   incidence; its instructions give it no tolerance budget.
10. **The camera's layout review found nothing, and that is not a clean bill.** Its last reply read 6 surface labels and
    could not read 7, and the reviewer made 24 failed tool calls ("No such tool available: get_operand"). The effect on
    its findings was not assessed. The spherical camera's last layout reply could not read 11 of 21 labels.
11. **Which numbers are independent.** The judges re-read these: the 10x wavefront error per field, focal length, vertex
    working distance and clearance; the two judged cameras' 60 lp/mm contrast and distortion; the scan lens's spot, position error,
    incidence and band separation at all 25 points in both bands; the LWIR lens's 29.4 lp/mm contrast, distortion and
    focal length (its thermal table is the run's own). The tables label each number "re-read by the judge" or
    "the run's own reading"; all of the spherical camera is the run's own.
12. **Reviewers ran on a smaller model than the designer.** Local optimization only, by the brief.
13. **Run time includes the agent's own Monte Carlo.** In the camera run with one asphere, its four Monte Carlo runs
    took about 48 of the 93 minutes (two of 5 to 6 minutes, two of 18 to 19).

## Check it yourself

This folder has the six briefs and the six delivered lens files:

| lens | brief | delivered lens | layout drawing |
|---|---|---|---|
| 10x / NA 0.45 objective | [brief-10x.md](brief-10x.md) | `result_10x.zmx` | `objective-10x-layout.png` |
| 16 mm camera, one asphere, 1.1-inch | [brief-camera-asphere.md](brief-camera-asphere.md) | `result_camera-asphere.zmx` | `camera-asphere-layout.png` |
| 16 mm camera, spherical, 1.1-inch (not judged) | [brief-camera-spherical.md](brief-camera-spherical.md) | `result_camera-spherical.zmx` | not included |
| 16 mm camera, spherical, 2/3-inch | [brief-camera-23in.md](brief-camera-23in.md) | `result_camera-23in.zmx` | `camera-23in-spherical-layout.png` |
| dual-band scan lens | [brief-scan.md](brief-scan.md) | `result_scan.zmx` | `scan-lens-layout.png` |
| 25 mm f/1.0 LWIR lens | [brief-lwir.md](brief-lwir.md) | `result_lwir.zmx` | `lwir-layout.png` |

The 10x started from the 60x seed, `demos/seeds/seed_BEST_apo60x.zmx` (described in [demos/](../README.md)); the
other five started from no lens. Each lens file is the file the run promoted; for the five judged lenses its checksum equals the
file the judge loaded. Each brief is the text the agent received, with the edits listed at its top.

The judge results are the tables on this page. The judges' merit files, the spec-check reports and the tool-call
transcripts are not included. A script that re-measures lens files (it does not read every figure on every page) is in
[demos/](../README.md).

## Tolerance tables

A judged yield is relative to the tolerance table it was graded on. The same lens passes more builds on a tighter table
and fewer on a looser one: for a lens with nominal margin, tight enough tolerances make nearly every build pass. So read each yield on this page
together with its table below, and do not compare yields across tables.

All the judges' tables use the same draw rule: each singlet or cemented group is one rigid mount, tilted about its front
vertex. A shared cemented radius is perturbed once, index offsets apply at all wavelengths, and aspheric coefficients
stay fixed. Every value is a normal draw with sigma = bound / 3, truncated at 3 sigma. The axial adjustment is the
compensator, and a build that needs it past its travel fails.

### 16 mm camera lenses (1.1-inch and 2/3-inch sensors)

| tolerance | camera-grade (the page's headline) | higher-precision camera-grade (the challenge's table) |
|---|---|---|
| radius, per curved surface | ±0.20 % | ±0.10 % |
| glass centre thickness | ±50 µm | ±30 µm |
| air spacing between groups | ±30 µm | ±25 µm |
| group decenter, X and Y | ±25 µm | ±15 µm |
| group tilt, X and Y | ±3′ | ±2′ |
| index, per element | ±0.0005 | ±0.0002 |
| detector tilt, X and Y | ±3′ | ±3′ |
| axial focus adjustment (compensator travel) | ±100 µm | ±100 µm |
| judged yield, 1.1-inch lens, one asphere | 60.1 % (601 / 1000) | 97.2 % (972 / 1000) |
| judged yield, 2/3-inch lens, spherical only | 83.9 % (839 / 1000) | 98.7 % (987 / 1000) |

For the 1.1-inch lens the two grades also differ in judge rule (a travel row, and last-group thickness errors assigned to
the detector position, in the camera-grade judge only). The 2/3-inch lens was graded on both tables with the same judge
rule and seeds, so its pair isolates the table.

The agent's in-loop gauge cannot take this table. It takes a vendor preset plus element decenter and tilt, and the
closest match is:
- camera-grade: `{"vendor": "Generic", "grade": "Precision", "element_decenter": 0.025, "element_tilt": 0.05}`;
- higher-precision camera-grade: `{"vendor": "Generic", "grade": "HighPrecision", "element_decenter": 0.015, "element_tilt": 0.0333}`.

### Dual-band scan lens (challenge table)

| tolerance | value |
|---|---|
| radius, per curved surface | ±0.08 % |
| glass centre thickness | ±25 µm |
| air spacing between groups | ±20 µm |
| group decenter, X and Y | ±12 µm |
| group tilt, X and Y | ±1.5′ |
| index, per element | ±0.0002 |
| target tilt, X and Y | ±2′ |
| axial target adjustment (compensator travel) | ±150 µm |
| judged yield | 100 % (1000 / 1000) |

### 25 mm f/1.0 LWIR lens (an infrared table we set)

The challenge sheet has no infrared column. This table is the camera-grade values with the index tolerance doubled
(our choice). The detector's germanium window is
part of the detector and gets no tolerances.

| tolerance | value |
|---|---|
| radius, per curved surface | ±0.20 % |
| centre thickness | ±50 µm |
| air spacing | ±30 µm |
| element decenter, X and Y | ±25 µm |
| element tilt, X and Y | ±3′ |
| index, per element | ±0.0010 |
| detector tilt, X and Y | ±3′ |
| axial focus adjustment (compensator travel) | ±100 µm |
| judged yield, at 20 °C | 88.9 % (889 / 1000) |

In-loop gauge preset: `{"vendor": "Generic", "grade": "Precision", "element_decenter": 0.025, "element_tilt": 0.05}`.

### 10x / NA 0.45 microscope objective

The 10x judge uses the tolerance tool's preset budget,
`{"vendor": "Generic", "grade": "HighPrecision", "element_decenter": 0.010, "element_tilt": 0.0167}`, with refocus
plus one lateral push of up to 0.05 mm. Judged yield: 52.4 % (1048 / 2000).
