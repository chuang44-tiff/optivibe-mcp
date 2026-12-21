# Demo: the machine-vision lens task on a smaller local model, and why its brief carries a working-style section

![The 25 mm f/2.8 lens Qwen3.8-Flash-Next delivered with a named starting form and the working-style section, drawn to scale from its saved file: 8 elements in 6 groups, meridional rays at 587.6 nm for five fields. The object, 300 mm away, is not drawn.](qwen-mv25-layout.png)

**A smaller model served locally, Qwen3.8-Flash-Next, got the 25 mm f/2.8 machine-vision brief with SCHOTT and OHARA
glass. The brief named a starting form (a double Gauss) and ended with a short working-style section, the "sidecar".
The model delivered an 8-element lens in 76 minutes, against a 150-minute cap, that passes every nominal target by its
own readings.** An independent Monte Carlo judge then built the delivered lens 1000 times in simulation: 777 passed the
brief's as-built rule at the shop's Precision grade (95 % interval 75.0 to 80.2 %), just under the brief's 80 % target.

Three things to take from this page:

- **A smaller local model can do this task.** By the run's own readings the lens passes every nominal target. It does
  not meet the yield target.
- **The yield is just under the 80 % target, and at the looser grade no screened build of this lens passes.** 777 of
  1000 is 77.7 %; the 95 % interval reaches 80.2 %. At the shop's Commercial grade, neither Qwen lens that passes the
  nominal targets passes a meaningful share: 0 of 200 builds for this lens, 2 of 200 for the lens from the same brief
  without the sidecar (screens only).
- **Four Qwen runs show why the brief carries a named starting form and the sidecar.** The two runs whose brief named
  the starting form passed the nominal targets; the two that did not name it missed them. Between the two runs with the
  named form, the one with the sidecar screened higher. This is one run per arm. Five runs sit on this page: four Qwen
  runs, one per brief variant, and one Claude Opus run on the plain brief. Each comparison is one run against one run:
  a demonstration, not a measured effect.

One caution comes before the numbers: **the judge graded a copy of the delivered file with its fields converted** from
image heights to object heights. The image heights moved by at most 0.004 mm (see "Limits").

Terms used on this page:

- **MTF** is the modulation transfer function: the contrast the lens passes at a given line frequency, from 0 to 1.
- **lp/mm** is line pairs per millimetre on the sensor.
- **An axial focus adjustment** is a single move of the sensor along the axis, set once at assembly.
- **Precision and Commercial** are two tolerance grades of one optics shop, Optimax. The engine ships a tolerance preset
  for each.
- **The sidecar** is a working-style section appended after the brief. It changes no target.
- **A screen** is the judge's first 200 simulated builds, on one seed. **The judge** proper is 1000 further builds on four
  other seeds.

Two labels say who measured a number:

- "Re-read by the judge" means the judge measured it on a fresh load of the judged file (here the converted copy).
- "The run's own reading" means the agent measured it during the run and nobody re-read it.

| | result | target | who measured |
|---|---|---|---|
| as-built yield, Precision grade, 1000 builds | **777 of 1000 (77.7 %; 95 % interval 75.0 to 80.2 %)** | 80 % (a target, not a gate) | the judge |
| as-built yield, Commercial grade, 200 builds | 0 of 200 (95 % interval 0 to 1.9 %) | none set | the judge (screen only) |
| 60 lp/mm contrast, edge field (5.50 mm) | 0.452 (run) / 0.464 (judge) | ≥ 0.35 | both |
| 100 lp/mm contrast at 3.50 mm | 0.304 | ≥ 0.30 | the run's own reading |
| working f-number | 2.811 | 2.80 ± 0.05 | the run's own reading |
| run time | 76 min (4578 s) | cap 150 min | the run's log |

What to read from the table:

- **The lens passes every nominal target that was read**, by the run's own reads; the judge re-read 60 lp/mm contrast
  and distortion and both pass. One target passes by 0.004 (100 lp/mm at 3.50 mm), on one read at 64 × 64 sampling.
- **The yield is just under the target**, and most failed builds fail the image rule, not the focus travel.
- **The comparison of the four Qwen runs**, one run per brief variant, is in "The five runs". One run per arm does not
  establish a cause.

## The task

### The brief

The task is the brief of [the Optimax demo](mv25-optimax.md) with one change, the glass rule: any SCHOTT or OHARA glass
of status standard or preferred, in place of the Optimax preferred list. The targets, the Optimax tolerance grades, the
80 % yield target and the 150-minute cap are the same. The glass differs, so it is a different task from that page's,
and the lenses are not compared as one task.

- **Nominal (a gate).**
  - Focal length 25.0 ± 0.3 mm, entrance pupil 8.929 mm, working f-number 2.80 ± 0.05, object 300 mm away.
  - 486.1 / 546.1 / 587.6 / 656.3 nm, weights 1 / 2 / 2 / 1.
  - Image heights 0 / 1.75 / 3.50 / 4.45 / 5.50 mm, with the matching object points frozen.
  - 60 lp/mm MTF ≥ 0.68 / 0.62 / 0.55 / 0.45 / 0.35 at those heights.
  - 100 lp/mm MTF ≥ 0.45 / 0.30 / 0.30 / 0.15 / 0.15.
  - Distortion ≤ 0.3 %; relative illumination ≥ 60 %; chief-ray angle ≤ 12°.
  - At most 9 elements, spherical only. First vertex to sensor ≤ 75 mm; rear vertex to sensor ≥ 11.5 mm; clear
    diameter ≤ 36 mm.
  - Centre and edge thickness ≥ 1.0 mm, air ≥ 0.15 mm.
- **As built (the score).** The share of simulated builds with 60 lp/mm MTF ≥ 0.55 / 0.50 / 0.44 / 0.36 / 0.28 and
  distortion ≤ 0.8 %, after one axial focus adjustment of up to ±0.10 mm, at Precision grade, then Commercial.

The brief allowed local optimization only. It required both reviews (layout, and aberration) on the first lens that
passed every target and on the lens to be promoted.

### The two additions

Each is a text change to the brief.

- **A named starting form.** In place of "Build your own starting lens from a documented form", the brief says: "Use a
  double Gauss as your seed: two meniscus groups facing each other across the stop. You may add elements to it, up to
  the element limit below." No lens file is given in any arm.
- **The sidecar.** About 55 lines in six short sections, appended after the brief:
  1. steer the quantity the brief names (a working-f-number row, not a paraxial-aperture row; a real-ray angle row for
     the chief-ray angle), and replace a merit row that disagrees with the measurement;
  2. after the second trade between the same targets, add a new air-spaced element instead of re-weighting;
  3. no "impossible" or "physical floor" from your own trials until two structural changes were tried;
  4. pass the gate before yield work, with checkpoints at one third, one half and three quarters of the time;
  5. for yield, use the brief's budget, act on what the sensitivity run names, and keep a change only if yield improves;
  6. keep a one-line log per round.

The sidecar was written after the first Qwen run on the plain brief, against what that run did (see "What the four Qwen
arms show").

### The runs

| arm | starting form named | sidecar |
|---|---|---|
| plain brief | no | no |
| sidecar only | no | yes |
| seed named | yes | no |
| seed named and sidecar (this page's lens) | yes | yes |
| Claude Opus 5.5, plain brief (a reference) | no | no |

All five runs used the same tool build, the same six skills and the same four hook scripts. The models and one subagent definition differ:

- **The models.** In the four Qwen runs, Qwen3.8-Flash-Next ran both the agent and the reviewer subagents, at effort
  setting xhigh, served locally: the network log of each Qwen run lists only loopback and private addresses. In the
  Opus run, Claude Opus 5.5 designed and Claude Sonnet 5.5 ran the reviewers.
- **One subagent definition.** The Qwen runs carry one more than the Opus run (a general-purpose agent: four
  definitions against three).

## Nominal results of this page's lens

The delivered lens has 8 elements in 6 groups, all spherical, in three SCHOTT glasses, each `preferred` by the run's
glass search: N-LAK9, N-SF11 and N-BK7. In order: a positive N-LAK9 meniscus; a cemented N-SF11 / N-BK7 doublet; the
stop; a cemented N-BK7 / N-SF11 doublet; an N-LAK9 singlet; two N-BK7 singlets. The last two came from splitting the
starting lens's rear element in two.

| 60 lp/mm contrast, lower of S and T | 0 mm | 1.75 mm | 3.50 mm | 4.45 mm | 5.50 mm |
|---|---|---|---|---|---|
| re-read by the judge (converted copy) | 0.761 | 0.686 | 0.581 | 0.518 | 0.464 |
| the run's own reading | 0.756 | 0.679 | 0.575 | 0.509 | 0.452 |
| nominal target | 0.68 | 0.62 | 0.55 | 0.45 | 0.35 |
| 100 lp/mm, the run's own reading | 0.565 | 0.458 | **0.304** | 0.231 | 0.212 |
| 100 lp/mm target | 0.45 | 0.30 | 0.30 | 0.15 | 0.15 |

The judge reads 0.005 to 0.012 higher than the run at 60 lp/mm; both pass. The run read at 64 × 64 sampling.

| | measured | target | who measured |
|---|---|---|---|
| distortion, against paraxial magnification | 0.0215 % | ≤ 0.3 % | re-read by the judge (converted copy) |
| distortion, the tool's per-field definition | 0.0218 % | ≤ 0.3 % | the run's own reading |
| back clearance, rear vertex to sensor | 11.80 mm | ≥ 11.5 mm | both |
| focal length | 24.999 mm | 25.0 ± 0.3 mm | the run's own reading |
| working f-number | 2.811 | 2.80 ± 0.05 | the run's own reading |
| relative illumination, edge | 94.4 % | ≥ 60 % | the run's own reading |
| chief-ray angle at the sensor, edge field | 0.52° | ≤ 12° | the run's own reading (edge field only) |
| first vertex to sensor | 45.0 mm | ≤ 75 mm | the run's own reading |
| clear diameter | 16.83 mm | ≤ 36 mm | the run's own reading |
| thickness and air clearances | 0 violations | 1.0 mm glass, 0.15 mm air | the run's own reading |

These reads were taken on candidate seq 7. The delivered file is seq 10, seq 7 reloaded and saved again (see "What the
harness did in this run" and "Limits").

## As built

**The rule** is the one on [the Optimax page](mv25-optimax.md#as-built), from the same judge code: the engine's own
Optimax preset rows for the grade (radius, thickness, surface wedge, irregularity, index, Abbe number), normal draws
with sigma = bound / 3, one axial focus adjustment within ±0.10 mm, and a build passes when 60 lp/mm MTF meets its floor
at all 17 field points and distortion ≤ 0.8 %, every ray traced and the adjustment inside travel. No element decenter,
no element tilt, no sensor tilt. The judge works on its copy with ray aiming switched to its robust mode.

| grade | | builds | passing | yield | 95 % interval |
|---|---|---|---|---|---|
| Precision | judge | 1000 | **777** | **77.7 %** | 75.0 to 80.2 % |
| Commercial | screen | 200 | 0 | 0 % | 0 to 1.9 % |

**Precision.**

- The judge ran in four chunks of 250 builds: 188, 188, 200 and 201 passed.
- Median worst ratio 0.902, 90th percentile 1.066, worst 1.612.
- The judged copy has a worst ratio of 0.753 at its delivered focus.
- **Of the 223 failed builds, 192 failed the image rule and 31 failed on focus travel alone.** Most failures are on the
  image rule: the nominal worst ratio is 0.75, so a quarter of the floor's margin is left for build errors.
- The judge's 200-build screen on its first seed is used only for the arm comparison (see "The five runs").

**Commercial.** 0 of 200; median worst ratio 1.380. No 1000-build Commercial judge was run.

The judge took about 12 to 14 s per build, 4.4 hours for the Precision screen and judge.

**The agent's own readings** (50 builds each, seed 42, the run's tolerance tool):

| lens | grade | passed |
|---|---|---|
| seq 7, the measured lens | Precision | 13 / 50 |
| seq 7 after a desensitize round | Precision | 13 / 50 |
| a further round, rolled back | Precision | 12 / 50 |
| seq 7 | Commercial | 0 / 50 |

Its budget added element decenter and tilt of its own choosing (0.02 mm and 0.02° at Precision, 0.05 at Commercial),
which the judge's table does not have, and dropped the distortion term (see "Typed-tool refusals"). Its refocus ran 3
cycles against the judge's 10. These are readings on a different table from the judge's; the page reports both and
does not reconcile them.

## The five runs

The screen columns are the judge's first 200 builds at seed 1000000 for each lens.

| arm | min | elements | nominal targets (run's own reads) | Precision screen | Commercial screen | own Precision reading |
|---|---|---|---|---|---|---|
| plain brief | 115 | 6 | **miss**: working f-number 3.152, chief-ray angle 15.2° | 158 / 200, does not count | 1 / 200 | 14 / 50 |
| sidecar only | 147 | 9 | **miss**: working f-number 3.047, distortion 0.320 %, 60 lp/mm at two fields, more | not judged | not judged | 1 / 20 |
| seed named | 104 | 9 | pass | 125 / 200 | 2 / 200 | 9 / 50, then 7 / 50 |
| seed named and sidecar | 76 | 8 | pass | **165 / 200** | 0 / 200 | 13 / 50 |
| Claude Opus 5.5, plain brief | 76 | 7 | pass | 200 / 200 | 50 / 200 | 48 / 50 |

- Screen intervals (95 %): plain brief 72.8 to 84.1 %; seed named 55.6 to 68.9 %; seed named and sidecar 76.6 to
  87.1 %; Opus 98.1 to 100 %.
- The plain-brief lens's 158 / 200 does not count: the brief says a lens that misses a nominal target fails whatever its
  yield.
- The two seeded Qwen lenses were screened as converted copies with fields as object heights: the chief-ray image
  heights moved by at most 0.004 mm for this page's lens and 0.012 mm for the seed-only lens (see "Limits"). The
  plain-brief Qwen lens and the Opus lens were screened as delivered.
- "Own Precision reading" is each agent's Monte Carlo on a budget it chose in part; it is not the judge's table (see
  "Limits").
- Only this page's lens has a 1000-build judge: 777 / 1000.

## What the four Qwen arms show, and what they do not

**Plain brief.** The model chose a double Gauss on its own ("6-element symmetric double Gauss", its report), kept six
elements, and delivered a lens that misses two targets. It steered the working f-number with a paraxial-aperture row:
six of its merit-row edits name that row, and none of its edits or merit read-backs name a working-f-number row. It
tried seven-element variants and went back to six (its report). The report then calls f/2.80 out of reach: "a WFNO
floor ≈3.03" for the form. Its own closest reading at the 25 mm focal length was 3.012; it delivered 3.152. The Opus run
on the same brief delivered seven elements at 2.807 (its own read, just before it saved the lens it delivered). The
sidecar's first three sections were written against this behaviour.

**Sidecar only.** The behaviour changed; the outcome did not. The model put a working-f-number row in the merit
function (six edits name it) and grew the lens from 6 to 9 elements. It still missed the gate, on more targets than the
plain-brief run, and used 147 of 150 minutes:

- working f-number 3.047 and distortion 0.320 % (the run's own reads);
- 60 lp/mm at 1.75 mm and 5.50 mm: 0.550 and 0.332 against 0.62 and 0.35 (the judge's nominal read, taken before
  that judge stopped; it graded no builds);
- by the agent's report, 100 lp/mm at the edge and a chief-ray angle of about 14.2°.

**Seed named, no sidecar.** Every nominal target passed by its own reads, with 9 elements, in 104 minutes. The first lens
it saved as passing came at 43 minutes. It also used a working-f-number row (two edits) without being told to.

**Seed named and sidecar.** Every nominal target passed by its own reads, with 8 elements, in 76 minutes. The first lens
it saved as passing came at 29 minutes. Its merit function carried chief-ray angle rows (13 edits name them) and a
working-f-number row.

**So, in these four runs:**

- The two runs whose brief named the starting form passed the nominal targets; the two that did not missed them. With
  one run per arm, this shows a pattern, not a cause.
- The sidecar's visible difference is between the two seeded runs: a Precision screen of 165 against 125 of 200 (same
  seed, 200 builds each), one element fewer, 28 minutes less. That is one run against one run.
- The sidecar alone did not rescue the run without a named form.
- **Some things went the other way.** The seed-only lens has the better nominal contrast: the judge reads 60 lp/mm
  0.795 / 0.789 / 0.765 / 0.741 / 0.664 against 0.761 / 0.686 / 0.581 / 0.518 / 0.464 for this page's lens, and its
  nominal worst ratio is 0.466 against 0.753. It still screened lower. Its own report names steep front surfaces (63.5°
  incidence at surface 3) among its sensitivities.
- **What the arms do not separate.** The plain-brief run already started from a double Gauss, so the named-form text
  differs from it mainly in its permission ("You may add elements to it"); the arms do not separate the form's name from
  that permission. Nor do they separate the sidecar's six sections from each other, or any of it from the model's
  run-to-run variation.

![The 9-element lens from the run with the named starting form and no sidecar, drawn to scale from its saved file, rays at 587.6 nm for five fields.](qwen-mv25-nosidecar-layout.png)

*Seed named, no sidecar: 9 elements in 6 groups.*

## The same-brief Opus run, as a reference

One Claude Opus 5.5 run on the plain brief, no form named and no sidecar:

- 76 minutes, 463 tool calls, 7 elements in N-LAK9 and N-SF5; every nominal target passed by its own reads.
- 60 lp/mm, re-read by the judge: 0.783 / 0.735 / 0.725 / 0.742 / 0.571 against 0.68 / 0.62 / 0.55 / 0.45 / 0.35. Its
  report prints a row shifted by the diffraction-limit series; the page uses the judge's.
- Screens only: Precision 200 / 200 (98.1 to 100 %), Commercial 50 / 200 (19.5 to 31.4 %). **No 1000-build judge was
  run on this lens.** Its own readings: 48 / 50 at Precision, 3 / 50 at Commercial.
- It was judged as delivered (fields as object heights). The two seeded Qwen lenses were judged as converted copies.

## The design path of this page's lens

Minutes from the start of the run, from the run clock's log.

| time | what happened |
|---|---|
| 2 | Seq 1 saved: the starting double Gauss, 7 elements by the agent's report (focal length 16.3 mm and f-number 1.93 before optimizing). |
| 2 to 10 | The review hold refused four calls on the unreviewed starting lens, then reached its limit (see "The review hold gave way"). |
| 29 | Seq 5: the first lens the agent saved as passing, 8 elements, after the rear element was split in two. |
| 32 and 39 | Seq 6 and seq 7: two refinements. Seq 7 is the lens that was measured and reviewed; the delivered file is seq 10 (checksum 0a61852d…), a re-save of seq 7. |
| 41 to 75 | Yield work: 13, 13 and 12 builds of 50; the last state rolled back to seq 7. Reviews answered. |
| 76 | Seq 7 reloaded, saved again as seq 10 with the review answers, and promoted. The run stopped at 4576 s. |

Counts: 697 tool calls; 17 optimizer runs executed of 22 called; 10 `tolerance` calls, 4 refused by the tool; 16
subagent dispatches.

## What the harness did in this run

### The review hold gave way

The hook that holds work on an unreviewed checkpoint refused four calls on the starting lens (two `optimize`, two
ray-aiming changes). It allows four such refusals per run; after that it lets calls through. It let 35 later calls
through, from 12 to 29 minutes. The model optimized and grew the lens while the hook still counted the starting lens's
review as incomplete (its last refusal, at 10 minutes, still listed the layout read and the aberration figures as
missing). This is a limit of the mechanism.

### Read the merit function back first

The hook that refuses `optimize` after an unread merit change logged 5 refusals of `optimize`. Two of them are the two
`optimize` refusals of the review hold above, which carried this rule too; the other three were this rule alone.

### Promotion took three steps

The agent reloaded seq 7 and called `promote_best`:

1. The review gate refused once: an aberration figure's data had not been checked. The agent checked one quoted value,
   and the gate then passed seq 7.
2. The tool then refused seq 7 for four unanswered findings: "record the response and promote again".
3. The agent saved seq 7 again with its answers, as seq 10, and promoted seq 10. The promotion confirmed 24 of 24
   findings answered and 0 clearance violations.

Seq 10's bytes differ from seq 7's (the re-save records the answers). The gate logged seq 10 as reviewed; how it matched
the two files was not read.

### Typed-tool refusals

Around the yield reading, the `tolerance` tool refused 4 calls and said why:

- the focus-travel rule needs a Monte Carlo run;
- the budget needs element decenter and element tilt keys (in the tool version the runs used, greater than 0; the released tool takes 0 to turn an axis off);
- the distortion term "supports Angle or ObjectHeight fields, not 'RealImageHeight'": the agent dropped the term rather
  than change the fields;
- the contrast criterion does not run in desensitize mode.

### Reviewers

Both review skills ran, with Qwen3.8-Flash-Next as the reviewer. By the agent's report, the layout reviewer could not
read 7 of 15 surface labels on the earlier figures and 4 of 15 on the final one, and three steep-bend findings on the
delivered lens were declined because relaxing those surfaces cost edge contrast.

## What got worse, and what was left open

- **No yield gain from the run's own tolerancing optimization:** 13, 13, then 12 of 50; the third state was rolled
  back. The seed-only run is the same: 9 of 50, then 7 of 50 after a desensitize round (those two readings did not
  share a seed).
- **One nominal target is thin:** 100 lp/mm at 3.50 mm passes by 0.004, on one read at 64 × 64 sampling.
- **The seed-only lens is the better nominal lens and screened lower** (see "What the four Qwen arms show").
- **The plain-brief and sidecar-only lenses miss the gate**, and each report says so in its own table. The plain-brief
  report gives a physical-floor reason for f/2.80 that the Opus run on the same brief contradicts.
- **The agent's report misstates three things:** it says the yield runs used the "whole preset budget (no added rows)"
  (each carries 0.02 mm / 0.02° element rows); it says the delivered file is "bytes identical" to seq 7 (the checksums
  differ); and it gives "≈80 min wall total" (the log says 76.3 min).

## Limits

1. **n = 1 per arm.** Five runs, five lenses. Every comparison of arms is one run against one run: a demonstration, not
   a measured effect of the named form or the sidecar. Each arm has one completed run; the other launches (one Qwen,
   three Opus) stopped before any design work.
2. **Against the 80 % Precision target:** this page's lens reads 77.7 % on the 1000-build judge (interval 75.0 to
   80.2 %): just under. The seed-only lens reads 62.5 % and the Opus lens 100 %, on 200-build screens only. The
   plain-brief Qwen lens's 79 % does not count; it misses the nominal gate.
3. **Commercial grade:** 0 / 200 and 2 / 200 for the two Qwen lenses that pass the gate; 50 / 200 for the Opus lens.
   Screens only.
4. **The judge graded a converted copy, and the measured file is not byte-identical to the delivered one.** There are
   three files:
   - seq 7, which the run measured and reviewed;
   - seq 10, seq 7 reloaded and saved again with the review answers, which was promoted and ships here;
   - the judged copy, the delivered file with its fields converted from real image heights to object heights by the
     engine's field-type conversion.

   The copy was needed because the bench judge mis-reads real-image-height fields: on the unconverted file it read a
   nominal distortion ratio of 1414 and hit its time cap with no builds graded. The copy is the same lens to within
   0.004 mm of chief-ray image height (largest shift 0.0042 mm, at the edge field). The nominal worst ratio reads
   0.7535 in the run's own tolerance tool on seq 7 and 0.7532 on the converted copy. The seed-only lens's copy moved by
   up to 0.0117 mm. The plain-brief Qwen lens and the Opus lens were judged as delivered.
5. **The field definition.** The brief says to freeze the object points that match the image heights. Both seeded Qwen
   lenses (and the sidecar-only lens) were delivered with fields defined as real image heights; the image heights are
   met. The tool told both seeded runs it could not run the distortion term on that field type; neither changed it.
6. **The agents' own yields used budgets they chose in part, and are not the judge's table.**
   - The tool version these runs used required element decenter and tilt greater than 0 (the released tool takes 0 to turn
     an axis off); the brief gave none. Values chosen: plain brief
     0.02 mm / 0.02°; sidecar only 0.02 / 0.017; seed named 0.03 / 0.03 (Commercial 0.05 / 0.05); this page's run
     0.02 / 0.02 (Commercial 0.05 / 0.05); Opus 0.001 / 0.001. The judge's table has no such rows.
   - The three Qwen runs that delivered real-image-height fields also ran without the distortion term. The plain-brief
     Qwen run, which delivered object heights, is not among them; its tool refused the distortion term once on
     real-image-height fields before it changed them.
   - All used 3 refocus cycles against the judge's 10, and 50 builds or fewer.

   So 13 / 50 (run) beside 777 / 1000 (judge) are readings on different tables.
7. **Screen against judge.** A screen is 200 builds on one seed; the judge is 1000 on four others. Arms are compared
   screen with screen only. Only this page's lens has a 1000-build judge, and its headline figure is that judge.
8. **The nominal gate for the Qwen lenses rests on the run's own readings.** The judge re-read 60 lp/mm MTF, distortion
   and the back gap. Working f-number (2.811; seed-only 2.839, 0.011 inside the limit), chief-ray angle (read at the
   edge field only), 100 lp/mm MTF (margin 0.004 at one field, 64 × 64 sampling), relative illumination and glass status
   were not re-read.
9. **The arms do not separate** the form name from the permission to add elements, the sidecar's sections from each
   other, or either from the model's run-to-run variation. The seed-only run also used a working-f-number row. The
   text each agent received also opened with internal comment lines that differ by arm (removed for publication); the
   comment in this page's run mentioned that an earlier run had missed the working f-number and the chief-ray angle,
   and the seed-only run's comment did not.
10. **The sidecar did not fix the run without a named form.** The runs' own tolerancing rounds, per run: plain brief 9
    then 14 of 50 (it rose, on a lens that misses the gate); seed named 9 then 7 of 50; this page's run 13, 13, then 12
    of 50; the sidecar-only run took one reading.
11. **One review mechanism gave way** in this page's run: the review hold reached its refusal limit.
12. **Reviewers ran on the same local model** in the Qwen runs; findings on the delivered lens were declined.
13. **Not measured:** a 1000-build judge for any lens but this page's; any judge result for the sidecar-only lens; a
    1000-build Commercial judge; any repeat run. The brief sets no thermal target; nothing thermal was measured.
14. **Local optimization only**, by the brief. Simulation only: no lens was built or tested.

## Check it yourself

This folder holds:

- [brief-qwen-mv25.md](brief-qwen-mv25.md), the brief this page's run was given, with the named starting form and the
  sidecar section at its end (its top line lists the edits for publication);
- `result_qwen-mv25.zmx`, the delivered lens file (seq 10, fields as real image heights). The judge graded a copy with
  the fields converted to object heights; the chief-ray image heights moved by at most 0.004 mm;
- `qwen-mv25-layout.png` and `qwen-mv25-nosidecar-layout.png`, the layouts of this page's lens and of the seed-only lens.

A related brief with the Optimax glass rule, run by Claude Opus 5.5, is on [the Optimax page](mv25-optimax.md). The
tool-call transcripts are not included, as on the other demo pages.
