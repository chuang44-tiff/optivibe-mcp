# Demo: one unattended agent, one SWIR lens, judged as built

![The 25 mm f/2.8 SWIR lens the agent delivered, drawn to scale from its saved file: 9 elements in 7 groups, meridional rays at 1.3 µm for five fields. The object, 500 mm away, is not drawn.](swir-layout.png)

**One agent got a written brief and no starting lens. It delivered a 25 mm f/2.8 lens for 0.9 to 1.7 µm in 108 minutes,
against a 180-minute cap. The brief told it that nobody was watching the run.** An independent Monte Carlo judge then
built the delivered lens 1000 times in simulation. 998 builds passed the brief's as-built rule (95 % interval 99.3 to
99.9 %), against a target of 75 %.

That yield is at 20 °C, on the brief's tolerance table. Two cautions come before the numbers:

- The lens was also asked to hold its contrast from −20 to 60 °C with one focus setting. The thermal result on this page
  is approximate and unverified (see "Thermal").
- Two reads of the nominal lens disagree, and the cause was not found (see "Nominal results").

Terms used on this page:

- **SWIR** is the short-wave infrared, here 900 to 1700 nm.
- **MTF** is the modulation transfer function: the contrast the lens passes at a given line frequency, from 0 to 1.
- **lp/mm** is line pairs per millimetre on the sensor.
- **dn/dT** is the change of a glass's refractive index with temperature.
- **An axial focus adjustment** is a single move of the detector along the axis, set once at assembly.

Two labels say who measured a number:

- "Re-read by the judge" means the judge measured it on a fresh load of the delivered file. That file's checksum equals
  the promoted file's.
- "The run's own reading" means the agent measured it during the run and nobody re-read it.

| | result | target | who measured |
|---|---|---|---|
| as-built yield, 20 °C | **998 of 1000 (99.8 %; 95 % interval 99.3 to 99.9 %)** | 75 % (a target, not a gate) | the judge |
| 30 lp/mm contrast, edge field (10.8 mm) | 0.394 (run) / 0.454 (judge) | ≥ 0.35 | both; the two reads differ |
| distortion | 1.645 % (judge) / 0.838 % (run, another definition) | ≤ 2.0 % | both |
| worst 30 lp/mm contrast over −20 to 60 °C | 0.331, approximate | ≥ 0.30 | the run's own reading, unverified |
| focal length change over −20 to 60 °C | within 0.21 % | within 1 % | the run's own reading, unverified |
| run time | 108 min (6464 s) | cap 180 min | the run's log |

What to read from the table:

- **The lens passed every nominal target that was read**, by the run's reads and by the judge's re-reads of contrast and
  distortion.
  - Not read on the delivered lens: the entrance pupil diameter and the chief-ray angle at 0, 4.40 and 6.60 mm (it was
    read at relative field 0.81, near 8.7 mm, and at 10.8 mm).
  - The geometry floors and asphere slope were read before the last field-point edit.
  - The two reads differ by up to 0.060 in the lower of sagittal and tangential contrast (0.076 in sagittal alone); all
    of them pass.
- **The judged yield is 998 of 1000**, on a tolerance table with no surface irregularity term. The 2 failed builds both
  needed more than the ±0.15 mm focus adjustment the brief allows.
- **The thermal numbers are the run's own**, some from an approximate method. The glass thermal data are fitted only up
  to 1.014 µm; whether the readings extrapolated past that was not shown. No tool in the run read MTF at temperature.
- **One run.** Nothing here says how often a run succeeds.

## The task

### The brief

The lens images a conveyor 500 mm away onto a flat InGaAs camera, across 900 to 1700 nm. The brief stacks three asks.

- **Nominal, at 20 °C (a gate).**
  - Focal length 25.0 ± 0.3 mm, working f-number 2.80 ± 0.05, object 500 mm in front of the first vertex.
  - Five wavelengths, 900 / 1100 / 1300 / 1500 / 1700 nm, primary 1300 nm.
  - Image heights 0 / 4.40 / 6.60 / 8.80 / 10.80 mm.
  - 30 lp/mm MTF (lower of sagittal and tangential) ≥ 0.46 / 0.42 / 0.40 / 0.38 / 0.35 at those heights.
  - 50 lp/mm MTF ≥ 0.20 on axis and ≥ 0.12 elsewhere.
  - Distortion ≤ 2.0 %, against paraxial magnification at 1300 nm.
  - At most 10 elements and 2 aspheric surfaces, first vertex to sensor ≤ 85 mm, no surface with an angle of incidence
    above 45°.
- **Thermal, passive (a gate).** An aluminium barrel (23.6e-6/K) carries the lenses and the detector. Focus is set once
  at 20 °C. At −20, 0, 20, 40 and 60 °C: 30 lp/mm MTF ≥ 0.30 at every field, distortion ≤ 4.0 %, and focal length within
  1 % of its 20 °C value.
- **As built (the score).** The share of simulated builds with 30 lp/mm MTF ≥ 0.24 at every field and distortion
  ≤ 4.5 %, at 20 °C, after one axial focus adjustment of up to ±0.15 mm. Target 75 %.

The brief allowed local optimization only. It required both reviews (layout, and aberration) on the first lens that
passed every target and again on the lens to be promoted.

**The grade.** After delivery, an independent judge screens 200 simulated builds and then grades 1000 more on different
seeds. It works on a copy of the delivered file, with ray aiming switched to its robust mode and a tilt break in front
of the image for the detector tilt. Section "As built" gives the rule.

### Why glass choice is different in this band

The visible Abbe number (`vd`) overstates how far apart glasses are in dispersion between 900 and 1700 nm. The brief
asks the agent to choose glasses by their dispersion across this band, `v_band` = (n1.3 − 1) / (n0.9 − n1.7), and to
pair them by `p_band`. The glass tool serves both. From the agent's first two glass queries:

| glass | `vd` (visible) | `v_band` (0.9 to 1.7 µm) |
|---|---|---|
| N-SF57 | 23.78 | 38.63 |
| N-KZFS11 | 42.41 | 41.77 |
| N-PK52A | 81.61 | 76.61 |

In the visible, N-KZFS11's Abbe number is 1.78 times N-SF57's. In this band the ratio is 1.08 (41.77 against 38.63). The
pair the agent cemented, N-PK52A with N-KZFS11, has `p_band` 0.5419 against 0.5424.

### How the brief compares with lenses on sale

Before the run, a research pass checked every spec item against sold lenses. It found four 25 mm SWIR lenses; three
state 900 to 1700 nm, and Navitar's band edges are not stated:

- Edmund Optics TECHSPEC #83-160, f/2.1 to f/16, 9 elements in 6 groups, 25.60 mm image circle;
- Navitar SWIR-25, f/1.4 to f/16;
- ToupTek TPL-2518SWIR, F1.8 to F16, a 1-inch series;
- Bioimager BPL-NV2514SWIR, F1.4 to F22, a 1-inch series.

Its verdicts:

- **f-number: too loose.** Every product found opens wider than f/2.8.
- **About right:** focal length, band, image format, envelope, element count, asphere departure and slope limits.
- **Not publicly benchmarked:** contrast at 30 and 50 lp/mm, thermal hold, yield, and the asphere count. No maker in the
  check publishes them, so those targets are the brief's own.

The check saw a draft with distortion ≤ 3.5 %. It cited Edmund's −3.03 % at f/2.1 and a ToupTek −0.50 % figure quoted in
the Edmund source note. The brief was then tightened to 2.0 %. The check ran 25 claims: 17 supported, 8 unclear, none
refuted.

## What the agent had

OptiVibe is an agent harness: the agent drives OpticStudio through typed tools, with reviewer subagents, skills and
hooks around it. Claude Opus 5.5 designed the lens through the OptiVibe MCP server; Claude Sonnet 5.5 ran the reviewer
subagents. The agent had:

- the server's tools, plus Read, Write, Glob, Grep, Skill and Agent;
- six skills (`optimize-loop`, `design-vision-review`, `design-aberration-review`, `design-athermal`,
  `design-glass-matching`, `design-tolerance-desensitize`); it invoked two of them with the Skill tool, the two review
  skills;
- three subagent definitions;
- four hook scripts.

No seed lens was given.

## Nominal results (20 °C)

The delivered lens has 9 elements in 7 groups and 2 aspheric surfaces, in three catalogue glasses. The element list
below is the judge's read of the delivered file. The sign of each element's power is from its surface radii.

| element | glass | power | note |
|---|---|---|---|
| 1 | N-LAK12 | positive | meniscus, front |
| 2 | N-LAK12 | positive | meniscus |
| 3 | N-PK52A | positive | cemented to 4 |
| 4 | N-KZFS11 | negative | cemented to 3; the stop follows |
| 5 | N-KZFS11 | negative | aspheric front surface; cemented to 6 |
| 6 | N-PK52A | positive | cemented to 5 |
| 7 | N-PK52A | positive | biconvex |
| 8 | N-PK52A | positive | meniscus |
| 9 | N-LAK12 | negative | meniscus, aspheric rear surface, last before the detector |

| glass (the run's own reading, glass tool) | `vd` | `v_band` | `p_band` | internal transmission at 1.7 µm, 10 mm |
|---|---|---|---|---|
| N-PK52A | 81.61 | 76.61 | 0.5419 | 0.997 |
| N-KZFS11 | 42.41 | 41.77 | 0.5424 | 0.981 |
| N-LAK12 | 55.2 | 56.14 | 0.5503 | 0.97 |

| 30 lp/mm contrast, lower of S and T | 0 mm | 4.40 mm | 6.60 mm | 8.80 mm | 10.80 mm |
|---|---|---|---|---|---|
| re-read by the judge | 0.697 | 0.671 | 0.647 | 0.519 | 0.454 |
| the run's own reading | 0.671 | 0.651 | 0.622 | 0.508 | 0.394 |
| nominal target | 0.46 | 0.42 | 0.40 | 0.38 | 0.35 |
| 50 lp/mm, the run's own reading | 0.528 | 0.471 | 0.445 | 0.366 | 0.323 |
| 50 lp/mm target | 0.20 | 0.12 | 0.12 | 0.12 | 0.12 |

| | measured | target | who measured |
|---|---|---|---|
| distortion, against paraxial magnification at 1300 nm (the brief's definition) | 1.645 % | ≤ 2.0 % | re-read by the judge |
| distortion, the tool's per-field definition | 0.838 % | ≤ 2.0 % | the run's own reading |
| back clearance, rear vertex to sensor | 10.088 mm | ≥ 8 mm | re-read by the judge |
| focal length at 1300 nm | 24.843 mm | 25.0 ± 0.3 mm | the run's own reading (the thermal read gives the same) |
| working f-number (read at 0.9 µm) | 2.811 | 2.80 ± 0.05 | the run's own reading |
| relative illumination, edge (read at 0.9 µm) | 83.8 % | ≥ 50 % | the run's own reading |
| chief-ray angle at the detector | 15.26° | ≤ 18° | the run's own reading |
| worst angle of incidence | 42.92° | ≤ 45° | the run's own reading |
| asphere departure from best-fit sphere | 0.0078 and 0.0158 mm | ≤ 0.30 mm | the run's own reading |
| first vertex to sensor | 56.47 mm | ≤ 85 mm | the run's own reading |
| clear diameter | 36.4 mm | ≤ 48 mm | the run's own reading |

The working f-number, track and asphere departures were read before the last field-point edit; the field edit does not
change the focal length, which the later thermal read confirms.

**The two contrast reads differ.** In the lower of sagittal and tangential, the judge reads:

- 0.020 to 0.026 higher at the three inner fields;
- 0.011 higher at 8.8 mm;
- 0.060 higher at 10.8 mm (sagittal alone at 10.8 mm: 0.076).

At the edge field the run reads tangential 0.477 and sagittal 0.394; the judge reads tangential 0.454 and sagittal
0.470.

The methods differ:

- the run used its MTF read (64 × 64 sampling);
- the judge uses MTF rows in a merit function, and it switched ray aiming to its robust mode.

The run's own tolerance tool also uses merit-function rows, and its nominal worst ratio agrees with the judge's to 8
digits (0.71816405). So the gap lies between the two MTF methods, not between the run and the judge.

Distortion is read by two definitions. No new engine read was made for this page, so the cause is not settled. Every
read passes its target.

## Thermal

This section keeps two kinds of number apart: what the `thermal` tool read, and what the agent approximated.

One caveat first. The thermal glass data are fitted for 0.365 to 1.014 µm; the lens works at 0.9 to 1.7 µm. No return in
the run shows whether the thermal readings extrapolated past the fit. The agent's report marks every thermal reading
unverified on this ground. The brief marks a thermal result that rests on an extrapolated fit unverified.

**Read by the `thermal` tool on the delivered lens** (aluminium 23.6e-6/K, detector on the barrel, no refocus; the brief
sets focus once at 20 °C):

| | −20 °C | 0 °C | 20 °C | 40 °C | 60 °C |
|---|---|---|---|---|---|
| focal length, mm | 24.796 | 24.819 | 24.843 | 24.869 | 24.894 |
| focus shift, mm | −0.0511 | −0.0260 | 0 | +0.0268 | +0.0544 |
| worst RMS wavefront, no refocus, waves | 0.388 | 0.355 | 0.425 | 0.508 | 0.600 |

- The focal length stays within 0.21 % of its 20 °C value (limit 1 %).
- A freely refocused detector would travel 0.105 mm over the range (diagnosis only; the brief allows no refocus).
- The worst wavefront, 0.600 waves, is at 60 °C at the edge field. Refocused, it would be 0.451.

**Approximated by the agent:** 30 lp/mm MTF and distortion at temperature. The agent moved the detector gap by each
temperature's focus shift and read the 20 °C lens there. This captures defocus only, not the change of aberrations with
temperature.

| | −20 °C | 0 °C | 20 °C | 40 °C | 60 °C |
|---|---|---|---|---|---|
| worst 30 lp/mm contrast, approximate | 0.416 | 0.410 | 0.394 | 0.370 | 0.331 |
| target | 0.30 | 0.30 | 0.30 | 0.30 | 0.30 |

- Distortion by the same method, in the tool's per-field definition: 0.82 to 0.85 % (limit 4.0 %).
- The temperature labels are the agent's, from its report's thermal table. The read labelled −20 °C moved the gap by
  +0.0508 mm and the one labelled 60 °C by −0.0541 mm, from an earlier thermal read, not the final 0.0511 and 0.0544 mm.
  Whether those signs match the tool's focus-shift convention was not confirmed. The two reads are 0.416 and 0.331. The
  case with each gap move's sign flipped was not run.
- No tool in the run read MTF at temperature.

## As built

**The rule** (the judge's table, equal to the brief's):

- radius ±0.10 %, glass centre thickness ±40 µm, air spacing ±30 µm;
- group decenter ±20 µm, group tilt ±2′, index ±0.0003, detector tilt ±3′;
- each singlet or cemented group one rigid mount;
- normal draws, sigma = bound / 3;
- one axial focus adjustment within ±0.15 mm.

A build passes when 30 lp/mm MTF ≥ 0.24 at every one of 17 field points and distortion ≤ 4.5 %, every ray traced, and
the adjustment stayed inside its travel. Each rule is a ratio that passes at ≤ 1; the worst ratio is the build's score.
The judge traces each build in OpticStudio.

| | builds | passing | yield | 95 % interval |
|---|---|---|---|---|
| screen | 200 | 200 | 100 % | 98.1 to 100 % |
| judge | 1000 | **998** | **99.8 %** | 99.3 to 99.9 % |

- The judge ran in four chunks of 250 builds: 250, 248, 250 and 250 passed.
- Median worst ratio 0.724, 90th percentile 0.748.
- The delivered lens has a worst ratio of 0.718 at its delivered focus. The engine's tolerance run reports a nominal of
  0.7007, with the back gap at 10.109 mm against the delivered 10.088 mm. Reading 0.7007 as the nominal after the focus
  adjustment is an inference.
- No build was untraceable.
- The judge took about 17 s per build, 4.8 hours in all.

**The two failed builds.** Both were in the second chunk, and both needed more than the ±0.15 mm adjustment. The engine
does not hold the adjustment inside its travel while it refocuses; the judge fails a build afterwards when the
adjustment is past travel.

- One build passed the image rule (worst ratio 0.710) and needed about 0.0007 mm more travel, at the report's five-digit
  print.
- The other needed 0.031 mm more travel and also failed the image rule, with a worst ratio of 1.220 at that focus.

So 999 of 1000 builds met the image rule, and 998 met it inside travel.

**The agent's own estimate:** 50 of 50 builds passed (worst ratio 0.756). That run used a vendor preset plus element
decenter and tilt, the closest table the tool offers, and no detector tilt, as the brief directed. Its sensitivity run
put the largest share, 36 %, on the element at surfaces 14 and 15 (element 8); that element's decenter rows are its
largest.

## The design path

Times are minutes from the start of the run, from the run clock's log. "Seq" is the save number of a candidate.

| time | what happened |
|---|---|
| 2 | Seq 1 saved: a double-Gauss starting lens the agent built itself. Only two first-order reads of it exist. |
| 3 | The first `optimize` was held until seq 1 had a review (see "What the harness did"). |
| 3 to 55 | Glass by band: 14 `substitute_glass` calls, including a trial of N-SF66 flints (one optimization in it diverged) and then N-KZFS11. The lens grew to 9 elements and took two aspheres. |
| 55 | Seq 3 saved: the first lens the agent read as passing every target. |
| 55 to 56 | Both reviews of seq 3. By the agent's report it acted on two suggestions (primary wavelength to 1.3 µm, one more asphere term) and declined the rest. |
| 56 to 70 | By the agent's report, a check with the detector moved by the −20 °C focus shift failed: 30 lp/mm 0.280 at 8.8 mm, against 0.30. Two passive-athermal optimizations with the `thermal` tool followed. The field points were re-matched to the 10.80 mm image height. |
| 70 | Seq 5 saved: the lens that was delivered. |
| 70 to 71 | Both reviews of seq 5. The agent declined every suggestion and saved its answers as seq 6. |
| 71 to 107 | As-built readings: a sensitivity run (1189 s) and a 50-build Monte Carlo (811 s), then a thermal re-check. |
| 107 | `promote_best` refused once, then passed. The stop check let the run end at 6463 s. |

Counts over the run:

- 463 tool calls, 4 of them refused by hooks;
- 18 optimizer runs executed, of 21 called, plus 2 optimizations inside the `thermal` tool;
- 7 reviewer dispatches, plus one dispatch to a file-reading helper that summarised the sensitivity output;
- 6 saves: 3 lenses (seq 1, 3, 5) and 3 records of answers to reviews (seq 2, 4, 6).

## What the harness did

### A review hold before optimizing a saved lens

The layout reviewer had read the seq 1 drawing, but its result was not yet recorded. The first `optimize` was held:

> "Review hold, not a permission denial: checkpoint seq 1 … has no complete review yet. Finish one of these reviews
> (your pick), then go on …"

The agent recorded the layout review of seq 1 and went on.

### Read the merit function back first

A hook refuses `optimize` when the merit function has changed since the agent last read its rows back:

> "… the merit function changed since it was last read back. Missing: a read of the operand rows. Call
> serialize_merit, check the rows, then optimize again."

This text was shown twice, on the two `optimize` calls after the hold. The hook's log counts three refusals, because the
hold above also carried this rule.

### The review gate at promotion

The first `promote_best` was refused:

> "Review incomplete: seq 5 … is not fully reviewed. vision: no record_findings for this candidate: call record_findings
> (an empty array if there are none). seq 4 is fully reviewed: promote it, or review seq 5."

The layout review of seq 5 had run and found nothing, but the agent had not recorded the empty result. It recorded it (0
findings), and the next `promote_best` passed about 4 seconds after the refusal. That call also confirmed that the file
on disk was the reviewed file and that its clearances passed (0 violations).

The gate checks that the reviews ran on this exact file and that their outcome was recorded. It does not check that a
reviewer was right.

### Reviewer subagents

A layout reviewer reads a saved drawing. Two aberration reviewers read the ray fan, and the field curvature and
distortion plots. Their findings are advice; nothing a reviewer says edits the lens.

- **Layout reviews (seq 1, 3, 5).** 0 findings each time. The reviewer could not read 2, 7 and 6 of the surface labels.
  Each time it marked the lens "hard to tolerance", for steep ray angles at several surfaces.
- **Aberration reviews (seq 3 and 5).** 4 + 5 suggestions on seq 3, 4 + 4 on seq 5. The agent looked up a quoted value
  in a reviewer's data file once per review.
- **A review that changed the lens.** Both seq 3 reviewers reported that the lens's primary wavelength was 0.9 µm, not
  the brief's 1.3 µm. The agent changed it. The judge's distortion read uses the primary wavelength.
- **Most advice was declined.** All seq 5 suggestions were declined, including the ray-fan reviewer's call for a change
  of structure or a deliberate cut of the rim (see "What got worse").

### Typed-tool refusals

Typed tools refused 8 calls and said why: 3 `add_operand`, 1 `add_math_constraint`, 1 `thermal` and 3 `tolerance`. The
three `tolerance` refusals came just before the yield reading:

- the focus-travel rule needs a Monte Carlo run, which prints a back-gap value per build; a sensitivity run prints none;
- the contrast criterion refused the lens as multi-configuration; the agent removed one merit-function row and the
  sensitivity run then went through (why that row caused the refusal was not read);
- the pass threshold is fixed at 1 with the contrast criterion and must not be passed.

Then the Monte Carlo ran: 50 builds.

### The run clock

A run-clock hook showed the time used 23 times. It also checks each attempt to stop. In this run it had no yield bar to
hold the agent to, so it let the agent stop at the first attempt.

## What got worse, and what the agent left open

- **The athermal step cost the edge of the field.** 30 lp/mm contrast at 10.8 mm (lower of S and T) read 0.524 before
  the two thermal optimizations, 0.490 after the first and 0.397 after the second. On axis it read 0.603, 0.556 and
  0.671.
- **From the first passing lens (seq 3) to the delivered lens (seq 5)**, with the primary-wavelength change and a
  re-optimization also in between:
  - 30 lp/mm at 8.8 and 10.8 mm fell from 0.567 / 0.561 to 0.508 / 0.394;
  - the three inner fields rose from 0.513 / 0.489 / 0.516 to 0.671 / 0.651 / 0.622;
  - distortion (the tool's definition) rose to 0.838 %, from 0.451 % before the seq 3 save and 0.366 % after its review;
    both earlier reads carry the tool's flag that its per-field maximum disagrees with the engine's own distortion
    figure;
  - worst incidence rose from 42.04° to 42.92°; edge illumination went from 84.1 % to 83.8 %.

  The agent's report flags only the distortion as worse.
- **The ray-fan reviewer called the form "Stuck" in both of its reviews.** Its reason was an error at the rim of the
  pupil: at seq 5, 81.03 µm on axis at the pupil edge against a body of about 7.6 µm. It asked for a change to the
  structure or a deliberate cut of the rim. The agent declined, and the delivered lens still has the rim error. The
  field-curvature reviewer gave no form verdict.
- **The layout reviewer marked the lens "hard to tolerance" at every review**, for steep ray angles, and raised no
  finding. The judge then passed 998 of 1000. The judge's table perturbs each group as a whole and has no per-surface
  tilt or irregularity term (see "Limits", item 6), so the two facts do not test each other.

## Limits

1. **n = 1.** One run. Nothing here says how often a run succeeds.
2. **The thermal table is approximate and unverified.** MTF and distortion at temperature are 20 °C reads with the
   detector moved by the thermal focus shift: defocus only, not the change of aberrations with temperature. The glass
   thermal data are fitted for 0.365 to 1.014 µm and the lens works at 0.9 to 1.7 µm; no return shows whether the
   thermal readings extrapolated past the fit. The brief marks a result on an extrapolated fit unverified, and the
   agent's report marks every thermal reading unverified. The 1.014 µm figure is the glass tool's stated range for the
   catalogue fit, not a per-glass reading, and the dn/dT values the agent reported are at the visible d line.
3. **The smallest thermal margin is 0.031.** 0.331 against 0.30 at one end of the range, by the approximate method. The
   full-model wavefront at the edge field worsens when hot (0.425 to 0.600 waves without refocus), which the
   defocus-only MTF may understate.
4. **Joint thermal and as-built yield was not measured.** The judge ran at 20 °C only. No instrument in the run reads
   it, and the agent reported it as not measured.
5. **Two of 1000 judge builds failed.** One needed about 0.0007 mm more than the ±0.15 mm focus adjustment and passed
   the image rule. The other needed 0.031 mm more and failed the image rule (worst ratio 1.220). Which rule row set
   1.220, and whether it is a real image loss or a refocus that did not converge, was not read.
6. **A yield is relative to its tolerance table and pass rule.** This table is tighter than the camera-grade table on
   [the 0.2.8 demo pages](../demo-0-2-8/README.md): radius ±0.10 % against 0.20 %, centre thickness 40 against 50 µm, decenter 20 against 25 µm,
   tilt 2′ against 3′, index 0.0003 against 0.0005. It has no surface irregularity, no asphere form error and no
   per-surface tilt. The as-built floor, 0.24, is 0.11 to 0.22 below the nominal targets (0.35 to 0.46).
7. **The agent met the 75 % target on its first yield reading**, so the run shows no redesign driven by tolerancing. Its
   own reading was 50 builds on a different, preset table: no detector tilt, but with surface irregularity and surface
   tilt rows that the judge's table lacks.
8. **Two reads of the delivered lens disagree.** At 10.8 mm the run reads sagittal 0.394 and the judge 0.470 (tangential
   0.477 against 0.454). At the other fields the judge reads 0.011 to 0.026 higher. Distortion reads 0.838 % in the
   tool's definition and 1.645 % in the brief's. The methods differ (the run's MTF read at 64 × 64 sampling against
   merit-function MTF rows with robust ray aiming), and the run's own tolerance tool agrees with the judge to 8 digits.
   Not reconciled. All reads pass.
9. **What the agent's report says it lost or did not measure.** The report says the starting lens's readings were lost
   when the agent's context was compacted, so its "before" is seq 3, not the starting lens as the brief asked. The tool
   returns show only two first-order reads of the starting lens and no contrast or distortion read of it. The report's
   glass table was written from earlier tool returns, which exist. The optional 12.8 mm reading and the joint thermal
   yield were not measured.
10. **Most nominal numbers are the run's own.** The judge re-read only 30 lp/mm MTF, distortion and the back gap.
11. **Reviewers ran on a smaller model, and their advice was mostly declined.** All seq 5 suggestions were declined. The
    ray-fan reviewer called the form "Stuck" twice, on a pupil-rim error the delivered lens still has. The layout
    reviewer could not read 6 of 17 surface labels on the final figure and returned no findings. Both field-curvature
    replies note that their plotted numbers were not cross-checked against the engine.
12. **The spec is slower than the products.** The brief asks f/2.8; the four lenses the check found open to f/2.1, f/1.8
    and f/1.4. Of those, only the f/2.1 Edmund lens is listed for an image circle as large as the brief's (25.60 mm
    against about 21.6 mm); ToupTek's and Bioimager's are 1-inch series, and the check gives no image format for
    Navitar's. No product publishes contrast numbers, thermal hold or yield, so those targets are the brief's own.
13. **Local optimization only**, by the brief. Simulation only: no lens was built or tested.

## Check it yourself

This folder holds:

- [brief-swir.md](brief-swir.md), the brief the agent was given (its top line lists the edits for publication);
- `result_swir.zmx`, the delivered lens file;
- `swir-layout.png`, its layout drawing.

The judge's tolerance table and its result are in "As built" above. The tool-call transcript is not included, as on
the other demo pages.
