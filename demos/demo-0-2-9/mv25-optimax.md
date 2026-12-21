# Demo: one agent, one shop's glass list, one machine-vision lens, judged as built

![The 25 mm f/2.8 machine-vision lens the agent delivered, drawn to scale from its saved file: 7 elements in 5 groups, meridional rays at 587.6 nm for five fields. The object, 300 mm away, is not drawn.](mv25-optimax-layout.png)

**One agent got a written brief, one optics shop's preferred glass list and no starting lens. It delivered a 25 mm
f/2.8 lens for a 2/3-inch sensor in 84 minutes, against a 150-minute cap.** An independent Monte Carlo judge then built
the delivered lens 1000 times in simulation at each of the shop's two tolerance grades:

- **Precision grade: 979 of 1000 builds passed** the brief's as-built rule (95 % interval 96.8 to 98.6 %), against a
  target of 80 %.
- **Commercial grade (looser, cheaper): 447 of 1000 passed** (95 % interval 41.6 to 47.8 %). The brief set no target
  there; under half the builds pass.

Three cautions come before the numbers:

- All 21 failed Precision builds hit the focus-adjustment limit; 17 of them would otherwise have passed the image rule
  (see "As built").
- The agent's own Commercial reading, 2 of 30 builds, does not agree with the judge's 447 of 1000, and the cause was not
  found (see "Limits").
- One run.

Terms used on this page:

- **MTF** is the modulation transfer function: the contrast the lens passes at a given line frequency, from 0 to 1.
- **lp/mm** is line pairs per millimetre on the sensor.
- **An axial focus adjustment** is a single move of the sensor along the axis, set once at assembly.
- **Precision and Commercial** are two tolerance grades of the shop, Optimax. The engine ships a tolerance preset for
  each.

Two labels say who measured a number:

- "Re-read by the judge" means the judge measured it on a fresh load of the delivered file. That file's checksum equals
  the promoted file's.
- "The run's own reading" means the agent measured it during the run and nobody re-read it.

| | result | target | who measured |
|---|---|---|---|
| as-built yield, Precision grade | **979 of 1000 (97.9 %; 95 % interval 96.8 to 98.6 %)** | 80 % (a target, not a gate) | the judge |
| as-built yield, Commercial grade | 447 of 1000 (44.7 %; 95 % interval 41.6 to 47.8 %) | none set | the judge |
| 60 lp/mm contrast, edge field (5.50 mm) | 0.643 (run) / 0.647 (judge) | ≥ 0.35 | both |
| distortion | 0.0064 % (run) / 0.0074 % (judge) | ≤ 0.3 % | both |
| working f-number | 2.819 | 2.80 ± 0.05 | the run's own reading |
| run time | 84 min (5017 s) | cap 150 min | the run's log |

What to read from the table:

- **The lens passed every nominal target that was read.** The judge re-read 60 lp/mm contrast and distortion; the two
  reads agree to within 0.006 in contrast. The other nominal numbers are the run's own.
- **The Precision yield is 979 of 1000.** All 21 failures needed more than the ±0.10 mm focus adjustment. 996 of the
  1000 builds met the image rule.
- **The Commercial yield is 447 of 1000.** The brief asked for Commercial work only after Precision was met, and set no
  Commercial target. The agent's one Commercial round changed its own reading from 1 to 2 builds in 30.
- **One run.** Nothing here says how often a run succeeds.

## The task

### The brief

The lens images an object plane 300 mm away onto a 2/3-inch sensor (11.0 mm image circle). It is meant to be built by
one optics shop, Optimax: every glass comes from Optimax's preferred list, and the as-built yield is read with Optimax's
own tolerance grades.

- **Nominal (a gate).**
  - Focal length 25.0 ± 0.3 mm, entrance pupil 8.929 mm, working f-number 2.80 ± 0.05.
  - Four wavelengths, 486.1 / 546.1 / 587.6 / 656.3 nm, weights 1 / 2 / 2 / 1, primary 587.6 nm.
  - Image heights 0 / 1.75 / 3.50 / 4.45 / 5.50 mm; the matching object points frozen. Flat sensor.
  - 60 lp/mm MTF (lower of sagittal and tangential) ≥ 0.68 / 0.62 / 0.55 / 0.45 / 0.35 at those heights.
  - 100 lp/mm MTF ≥ 0.45 on axis, ≥ 0.30 at 1.75 and 3.50 mm, ≥ 0.15 at 4.45 and 5.50 mm.
  - Distortion ≤ 0.3 %, against paraxial magnification at 587.6 nm.
  - Relative illumination ≥ 60 % at the edge; chief-ray angle ≤ 12° at every field.
  - At most 9 elements, spherical surfaces only. First vertex to sensor ≤ 75 mm; rear vertex to sensor ≥ 11.5 mm;
    clear diameter ≤ 36 mm.
  - Centre and edge thickness ≥ 1.0 mm, air ≥ 0.15 mm.
  - Glass: Optimax preferred only. Any other glass fails the lens.
- **As built (the score).** The share of simulated builds with 60 lp/mm MTF ≥ 0.55 / 0.50 / 0.44 / 0.36 / 0.28 at the
  five heights and distortion ≤ 0.8 %, after one axial focus adjustment of up to ±0.10 mm. First at Precision grade;
  once the target is met there, every further round aims at Commercial grade. Target 80 % at Precision.

The brief allowed local optimization only. It required both reviews (layout, and aberration) on the first lens that
passed every target and again on the lens to be promoted.

**The grade.** After delivery, an independent judge screens 200 simulated builds and then grades 1000 more on four
other seeds, at each grade. It works on a copy of the delivered file with ray aiming switched to its robust mode.
Section "As built" gives the rule.

### How the brief compares with lenses on sale

Before the run, a research pass checked a draft of the brief against sold lenses. It found 25 mm lenses for the
2/3-inch format from Computar, Hikrobotics, Kowa (two), Keyence, Opto Engineering and a Moritex series, and the shop's
own tolerance chart. Its verdicts:

- **About right:** the 300 mm conjugate, the f-number (f/2.8 parts exist: a Computar 2/3-inch 25 mm f/2.8 and the Kowa
  LM25JC5MC), the field heights, the glass rule, the two tolerance grades and the single focus adjustment.
- **Not publicly benchmarked:** the focal-length tolerance, the waveband, contrast at 60 and 100 lp/mm, relative
  illumination, chief-ray angle, element count, surface type, length and clear diameter. No maker in the check
  publishes them, so those targets are the brief's own.
- **On the wrong side** in the draft: distortion ≤ 0.5 % was too loose, rear clearance ≥ 12 mm too tight (the
  Computar lens has 11.5 mm, the Kowa 11.7 mm) and edge thickness ≥ 0.7 mm too loose (the shop's cost estimator
  enforces 1 mm).

The brief was then changed to distortion ≤ 0.3 %, rear clearance ≥ 11.5 mm and edge thickness ≥ 1.0 mm. The check had
suggested 0.1 % for distortion: same-class lenses quote 0.01 to 0.1 %, and only the Computar lens (0.77 % at the edge)
is looser than the brief. The check ran 25 claims: 23 supported, 2 unclear, none refuted.

## What the agent had

OptiVibe is an agent harness: the agent drives OpticStudio through typed tools, with reviewer subagents, skills and
hooks around it. Claude Opus 5.5 designed the lens through the OptiVibe MCP server; Claude Sonnet 5.5 ran the reviewer
subagents. The agent had:

- the server's tools, plus Read, Write, Glob, Grep, Skill and Agent;
- six skills (`optimize-loop`, `design-starting-form`, `design-vision-review`, `design-aberration-review`,
  `design-glass-matching`, `design-tolerance-desensitize`); it invoked three of them with the Skill tool: the
  starting-form skill and the two review skills;
- three subagent definitions;
- four hook scripts.

No seed lens was given. To make the engine take its glass from the Optimax catalogue, the agent wrote a lens file with
no elements that names that catalogue, loaded it, and built its starting lens from there.

## Nominal results

The delivered lens has 7 elements in 5 groups, all spherical, in three glasses. The element list is the judge's read of
the delivered file; the sign of each element's power is from its surface radii.

| element | glass | power | note |
|---|---|---|---|
| 1 | S-LAH53 | positive | meniscus, front |
| 2 | S-LAL8 | positive | cemented to 3 |
| 3 | S-TIH1 | negative | cemented to 2; the stop follows |
| 4 | S-TIH1 | negative | cemented to 5 |
| 5 | S-LAL8 | positive | cemented to 4 |
| 6 | S-LAH53 | positive | meniscus |
| 7 | S-LAH53 | positive | biconvex, last before the sensor; added in the second yield round |

| glass (the run's own reading, glass tool) | catalogue | status | n<sub>d</sub> | v<sub>d</sub> |
|---|---|---|---|---|
| S-LAH53 | OPTIMAX | preferred | 1.8061 | 40.93 |
| S-LAL8 | OPTIMAX | preferred | 1.7130 | 53.87 |
| S-TIH1 | OPTIMAX | preferred | 1.7174 | 29.52 |

| 60 lp/mm contrast, lower of S and T | 0 mm | 1.75 mm | 3.50 mm | 4.45 mm | 5.50 mm |
|---|---|---|---|---|---|
| re-read by the judge | 0.832 | 0.829 | 0.807 | 0.761 | 0.647 |
| the run's own reading | 0.829 | 0.827 | 0.805 | 0.756 | 0.643 |
| nominal target | 0.68 | 0.62 | 0.55 | 0.45 | 0.35 |
| 100 lp/mm, the run's own reading | 0.716 | 0.704 | 0.655 | 0.578 | 0.468 |
| 100 lp/mm target | 0.45 | 0.30 | 0.30 | 0.15 | 0.15 |

The two 60 lp/mm reads agree to within 0.006 at every field (largest gap 0.005, at 4.45 mm). The run read MTF at
256 × 256 sampling; the judge reads MTF rows in a merit function.

**The agent's report prints a different 60 lp/mm row** (0.878 / 0.829 / 0.827 / 0.756 / 0.643). It took the tool's
series 0, 1, 2, 4 and 5: series 0 is the diffraction limit, and the 3.50 mm field is skipped. The page uses the tool
return. Every field passes with either row.

| | measured | target | who measured |
|---|---|---|---|
| distortion, against paraxial magnification | 0.0074 % (largest, at 3.50 mm) | ≤ 0.3 % | re-read by the judge |
| distortion, the tool's per-field definition | 0.0064 % | ≤ 0.3 % | the run's own reading |
| back clearance, rear vertex to sensor | 11.80 mm | ≥ 11.5 mm | both |
| focal length | 24.999 mm | 25.0 ± 0.3 mm | the run's own reading |
| working f-number | 2.819 | 2.80 ± 0.05 | the run's own reading |
| relative illumination, edge | 92.2 % | ≥ 60 % | the run's own reading |
| chief-ray angle at the sensor | 0.47° at most (largest at 5.50 mm) | ≤ 12° | the run's own reading |
| first vertex to sensor | 42.13 mm | ≤ 75 mm | the run's own reading |
| clear diameter | 15.87 mm | ≤ 36 mm | the run's own reading |
| thickness and air clearances | 0 violations | 1.0 mm glass, 0.15 mm air | the run's own reading |

The chief-ray angle was read at the four off-axis fields.

## As built

**The rule** (the judge's table, equal to the brief's):

- the engine's own Optimax preset rows for the grade, as written;
- Precision / Commercial bounds: radius 3 / 5 fringes, thickness ±0.05 / ±0.15 mm, surface wedge ±0.01 / ±0.05 mm,
  irregularity 0.5 / 2 fringes, index ±0.0005 / ±0.001, and an Abbe-number row per element;
- normal draws, sigma = bound / 3;
- one axial focus adjustment of the back gap within ±0.10 mm.

The table has no element decenter, no element tilt and no sensor tilt.

A build passes when 60 lp/mm MTF meets its floor at every one of 17 field points and distortion ≤ 0.8 %, every ray
traced, and the adjustment stayed inside its travel. Each rule is a ratio that passes at ≤ 1; the worst ratio is the
build's score. The judge traces each build in OpticStudio.

| grade | | builds | passing | yield | 95 % interval |
|---|---|---|---|---|---|
| Precision | screen | 200 | 195 | 97.5 % | 94.3 to 98.9 % |
| Precision | judge | 1000 | **979** | **97.9 %** | 96.8 to 98.6 % |
| Commercial | screen | 200 | 97 | 48.5 % | 41.7 to 55.4 % |
| Commercial | judge | 1000 | **447** | **44.7 %** | 41.6 to 47.8 % |

**Precision.**

- The judge ran in four chunks of 250 builds: 244, 242, 245 and 248 passed.
- Median worst ratio 0.512, 90th percentile 0.543, worst 1.446.
- The delivered lens has a worst ratio of 0.491 at its delivered focus. The engine's tolerance run reports a nominal of
  0.4889, the same 8 digits as the agent's own tolerance run.
- **All 21 failed builds were past the focus travel.** 17 of them met the image rule and needed only more travel; 4 also
  failed the image rule at that focus. The largest overshoot was 0.42 mm past the ±0.10 mm limit. So 996 of 1000 builds
  met the image rule, and 979 met it inside travel.

**Commercial.**

- Chunks: 112, 112, 110 and 113 of 250.
- Median worst ratio 0.898, 90th percentile 1.445.
- 641 builds met the image rule. 388 were past travel, of which 194 would otherwise have passed.

The judge took about 16 to 17 s per build: 3.5 hours for the Precision screen and judge, 3.3 hours for Commercial.

**The agent's own readings** (30 builds or fewer, seed 1, the run's tolerance tool on the same preset):

| lens | grade | builds | passed |
|---|---|---|---|
| seq 5 | Precision | 20 | 12 |
| seq 6 | Precision | 30 | 23 |
| seq 7 | Precision | 30 | 24 |
| seq 7 | Commercial | 30 | 1 |
| seq 8 (delivered) | Precision | 30 | 27 |
| seq 8 (delivered) | Commercial | 30 | 2 |

The tool version the run used needed element decenter and tilt values greater than 0, while the brief said to add none (in the released tool, 0 turns that axis off). The agent
passed 1e-6 mm and 1e-6°, so its table was, in effect, the preset. Its refocus ran 3 cycles per build; the judge's ran
10.

## The design path

Times are minutes from the start of the run, from the run clock's log. "Seq" is the save number of a candidate.

| time | what happened |
|---|---|
| 1.5 | The agent loaded the empty lens file it had written for the Optimax catalogue. |
| 2 | Seq 1 saved: a 6-element double-Gauss starting lens the agent built itself. |
| 3.4 | The first `optimize` was held until seq 1 had a review (see "What the harness did"). |
| 7 | Seq 3 saved: the first lens the agent saved as passing every target (6 elements). Both reviews followed. |
| 8.6 to 18 | Three `tolerance` calls refused, then the first sensitivity run: 69 % of the yield risk on element 2 (S-LAL8, the front of the first cemented doublet). |
| 20 | Seq 5, round 1, **tolerancing optimization** by curvature limits: 12 of 20 builds at Precision, the run's first yield reading. By the agent's report the recipe had negligible effect; the next round started from the seq 5 file. |
| 27 | Seq 6, round 2: a seventh element, a positive S-LAH53 singlet behind the rear group: 23 of 30. |
| 46 | Seq 7, round 3, **glass substitution**: both S-TIH6 flints changed to S-TIH1: 24 of 30 at Precision, 1 of 30 at Commercial. The spread of the focus adjustment fell from 0.120 to 0.066 mm. |
| 70 | Seq 8 (delivered), round 4, **tolerancing optimization** for Commercial grade: a tighter curvature limit on surface 5. Precision 27 of 30, Commercial 2 of 30. |
| 82 to 83 | Reviews of seq 8; `promote_best` refused once, then passed. The stop check let the run end at 5016 s. |

Counts over the run:

- 470 tool calls;
- 11 optimizer runs executed, of 16 called;
- 17 `tolerance` calls, 6 of them refused by the tool;
- 14 reviewer dispatches (6 layout, 8 aberration);
- 11 `save_candidate` calls, one refused by a hook: 10 saves, 6 lenses (seq 1, 3, 5, 6, 7, 8) and 4 records of answers
  to reviews (seq 2, 4, 9, 10).

## What the harness did

### A review hold before optimizing a saved lens

The first `optimize` on seq 1 was held:

> "Review hold, not a permission denial: checkpoint seq 1 … has no complete review yet. Finish one of these reviews
> (your pick), then go on …"

The agent recorded the layout review of seq 1 and went on. The same hook refused one save that skipped the layout
figure: "a checkpoint save renders the layout, so call save_candidate again without render=False."

### Read the merit function back first

A hook refuses `optimize` when the merit function has changed since the agent last read its rows back:

> "… merit function changed since it was last read back. Missing: a read of the operand rows. Call serialize_merit,
> check the rows, then optimize again."

The hook's log counts 5 refusals of `optimize`; the first is the review hold above, which also carried this rule.

### The review gate at promotion

The first `promote_best` was refused:

> "Review incomplete: seq 8 … is not fully reviewed. aberration: no ray fan by an aberration-reviewer on this lens …"

The aberration figures had been drawn on the live lens after tolerancing, not on the saved seq 8 file. The agent
reloaded seq 8, ran both aberration reviewers on it, and the next `promote_best` passed 79 s after the refusal. That call
confirmed that the file on disk was the reviewed file, that its clearances passed (0 violations), and that all 7
recorded findings were answered.

The gate checks that the reviews ran on this exact file and that their outcome was recorded. It does not check that a
reviewer was right.

### Typed-tool refusals on the way to a yield reading

The `tolerance` tool refused 6 calls and said why:

- the focus-travel rule needs a Monte Carlo run, which prints a back-gap value per build; a sensitivity run prints none;
- the budget needs element decenter and tilt keys, and they must be greater than 0 (in the tool version the run used; the released tool takes 0 to turn an axis off);
- the pass threshold is fixed at 1 with the contrast criterion and must not be passed;
- the contrast criterion does not run in desensitize mode, and desensitize mode needs the paraxial compensator.

### Reviewer subagents

A layout reviewer reads a saved drawing. Two aberration reviewers read the ray fan, and the field curvature and
distortion plots. Their findings are advice; nothing a reviewer says edits the lens.

By the agent's report, every finding on the delivered lens was declined, each with a measured reason:

- a steep bend at surface 4 (a near index-matched cement, and no Precision build failed on contrast);
- a "too thick" call on element 4 (by the agent's thickness-to-diameter reads, the slimmest element);
- the aberration suggestions.

### The run clock

A run-clock hook showed the time used 22 times. It also checks each attempt to stop. In this run it had no yield bar to
hold the agent to, so it let the agent stop at the first attempt.

## What got worse, and what the agent left open

- **The Commercial round cost edge contrast.** From seq 7 to the delivered seq 8:
  - 60 lp/mm tangential at 5.50 mm fell from 0.678 to 0.643 (floor 0.35);
  - the nominal worst ratio rose from 0.441 to 0.491;
  - relative illumination at the edge fell from 93.2 % to 92.2 %;
  - the agent's Commercial count moved from 1 to 2 of 30, within noise; the median worst ratio fell from 1.37 to
    1.13.
- **The first tolerancing round (seq 5) cannot be scored:** it holds the run's first yield reading, so there is no
  reading before it. The agent's report calls its effect negligible and says it reverted; the files show the next round
  built on the seq 5 file.
- **The ray-fan reviewer called the edge-field tangential rim a stuck high-order term** (−19.7 µm, by the agent's
  report). The delivered lens keeps it.
- **The agent's report says it "stopped for time".** The run ended at 84 of 150 minutes, after four yield rounds; the
  brief's own stopping rule (two rounds in a row with no gain) had not fired.
- **The report's glass line says "all four" glasses are preferred.** The delivered lens has three; the fourth, S-TIH6,
  was replaced at seq 7.

## Limits

1. **n = 1.** One run.
2. **The Precision target is met:** 979 of 1000, interval 96.8 to 98.6 %, against 80 %.
3. **Commercial grade: 447 of 1000.** Under half. The brief set no Commercial target, and the agent's one Commercial
   round changed its own reading by one build in 30.
4. **Every Precision failure is a focus-travel failure.** 17 of the 21 failed builds met the image rule. A looser
   travel would read higher; the page does not compute how much.
5. **A yield is relative to its tolerance table.** The judge's table is the engine's preset for the shop's grade:
   radius, thickness, surface wedge, irregularity, index and Abbe number. It has no element decenter, no element tilt
   and no sensor tilt. The as-built floors (0.28 to 0.55) sit 0.07 to 0.13 under the nominal targets.
6. **The agent's own yields used a stand-in.** The brief told it to use the preset alone; the tool version it used refused a budget
   without element decenter and tilt greater than 0 (the released tool takes 0), so the agent passed 1e-6 mm and 1e-6°. Its refocus ran 3 cycles
   per build against the judge's 10. Its readings are 30 builds or fewer.
7. **The agent's Commercial reading and the judge's do not agree, and the cause was not found.** 2 of 30 (95 %
   interval 0.8 to 22 %, the tool's exact method) against 447 of 1000. At Precision the two agree more closely (27 of
   30 against 979 of 1000). Both tables hold the same 74 preset rows by type; the run adds 20 element rows at 1e-6. The
   only cause a file names is the tool's own note that a 3-cycle refocus "reads pessimistic". Not tested.
8. **Most nominal numbers are the run's own.** The judge re-read 60 lp/mm MTF, distortion and the back gap only.
   100 lp/mm MTF, working f-number, chief-ray angle, relative illumination, track, clear diameter and glass status were
   not re-read.
9. **The agent's report prints a wrong 60 lp/mm row** (see "Nominal results"). The page uses the tool returns.
10. **The spec.** Distortion at 0.3 % is looser than the 0.01 to 0.1 % most makers quote. No maker in the check
    publishes contrast at a stated frequency, or chief-ray angle, so those targets are the brief's own.
11. **Reviewers ran on a smaller model, and their advice on the delivered lens was declined.**
12. **Local optimization only**, by the brief. Simulation only: no lens was built or tested. No thermal target; nothing
    thermal was measured.

## Check it yourself

This folder holds:

- [brief-mv25-optimax.md](brief-mv25-optimax.md), the brief the agent was given (its top line lists the edits for
  publication);
- `result_mv25-optimax.zmx`, the delivered lens file;
- `mv25-optimax-layout.png`, its layout drawing.

A related brief, with SCHOTT and OHARA glass in place of the Optimax list, run by a smaller model served locally, is on
[the Qwen page](qwen-mv25.md). The judge's tolerance table and its result are in "As built" above. The tool-call
transcript is not included, as on the other demo pages.
