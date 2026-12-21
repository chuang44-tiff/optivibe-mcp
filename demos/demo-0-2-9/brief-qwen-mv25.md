<!-- Published copy. Edits to the text the agent received: the internal header notes are removed, and the tolerance budget is given with the two element keys set to 0, the form the released tool takes (0 turns that axis off). The run received the budget without those two keys; the tool it used refused that and did not accept 0, so the agent chose small values of its own (see the demo page). The last section, "Working style for this run", was added to the brief for the smaller local model; it was tested on this task only. -->
# Design brief — A 25 mm f/2.8 machine-vision lens for a 2/3-inch sensor at 300 mm, built from SCHOTT and OHARA catalog glass to one shop's tolerances, then as-built yield

The lens images an object plane 300 mm away onto a 2/3-inch sensor (11.0 mm image circle). It is meant to be built
today by one optics shop, Optimax, from catalog glass the shop can order: every glass comes from the SCHOTT or OHARA
catalog (standard or preferred status) and the as-built yield is read with Optimax's own tolerance grades. Done means a lens that meets every target below, measured, saved and promoted.

The form, the glasses (from the list below), the stop position and the order of work are yours to decide.

## Starting point

There is no seed file. Use a double Gauss as your seed: two meniscus groups facing each other across the stop. You may add
elements to it, up to the element limit below. Say how many elements you start with and why, in one line. Save the starting lens with `save_candidate` before you optimize it, and report it as your BEFORE state.

## Targets (the lens you deliver must meet every one)

- **Conjugates:** object plane 300 mm in front of the first vertex. Effective focal length 25.0 +/- 0.3 mm. Entrance
  pupil diameter 8.929 mm; working f-number 2.80 +/- 0.05.
- **Waveband:** 486.1, 546.1, 587.6 and 656.3 nm, weights 1, 2, 2, 1; primary 587.6 nm.
- **Field:** real image heights 0, 1.75, 3.50, 4.45 and 5.50 mm at nominal focus; freeze the matching object points.
  Flat detector.
- **Contrast at 60 lp/mm** (polychromatic FFT MTF, the lower of sagittal and tangential at each field), at 0 / 1.75 /
  3.50 / 4.45 / 5.50 mm: >= 0.68 / 0.62 / 0.55 / 0.45 / 0.35. Measure every field yourself.
- **Fine detail at 100 lp/mm** (same measure): >= 0.45 on axis, >= 0.30 at 1.75 and 3.50 mm, >= 0.15 at 4.45 and 5.50
  mm.
- **Distortion:** absolute value <= 0.3 %, against paraxial magnification at 587.6 nm. [choice; Computar M2528-MPW3 (2/3", 25 mm,
  f/2.8) publishes 0.77 % at the 5.5 mm edge and 0.49 % at 4.5 mm; other makers quote TV distortion of 0.01-0.1 %]
- **Relative illumination:** >= 60 % at the edge field, normalised to the axis.
- **Chief-ray angle at the detector:** <= 12 degrees at every field.
- **Envelope:** at most 9 elements, spherical surfaces only (no aspheres, conic 0). First vertex to sensor <= 75 mm.
  Rear vertex to sensor >= 11.5 mm. [Computar M2528-MPW3 11.5 mm, Kowa LM25JC5MC 11.7 mm] Clear diameter <= 36 mm.
- **Glass: SCHOTT or OHARA, standard or preferred.** Every glass must come from the SCHOTT or the OHARA catalog with
  status `standard` or `preferred` (`find_glasses` with `catalog="SCHOTT"` or `catalog="OHARA"` and
  `status="standard,preferred"`; load the catalog into the lens with `load_catalog` if it is not there). Name each
  glass's catalog in the final report. A glass from any other catalog, or one marked obsolete or special, fails the lens.
- **Geometry:** centre thickness >= 1.0 mm, edge thickness >= 1.0 mm [the Optimax cost estimator's minimum], air separation >= 0.15 mm across overlapping
  clear apertures (bonded interfaces excepted). No masked or vignetted-away failed rays; do not change field weights to
  improve a score.

## The as-built goal

- **Gate:** every target above. A lens that misses any of them fails, whatever its yield.
- **Score:** the share of builds that pass the as-built rule: 60 lp/mm MTF (the lower of sagittal and tangential)
  >= 0.55 / 0.50 / 0.44 / 0.36 / 0.28 at 0 / 1.75 / 3.50 / 4.45 / 5.50 mm, each field against its own floor, and
  absolute distortion <= 0.8 %, at a single axial focus adjustment of up to +-0.10 mm set at assembly.
- **Two grades, in this order.** First the lens is built to **Optimax Precision** tolerances. Once its yield there meets
  the target, every further round aims at **Optimax Commercial** tolerances (looser and cheaper): a lens that holds the
  rule at Commercial grade can be bought at the lower price. Report both yields.
- **Your instruments:** the `tolerance` tool (read its description for the contract), with
  `criterion="contrast"` and `contrast={"frequency": 60, "floors": [0.55, 0.50, 0.44, 0.36, 0.28],
  "distortion_max_pct": 0.8, "focus_travel_mm": 0.10}` and `compensator="dls"`, and the budget
  `{"vendor": "Optimax", "grade": "Precision", "element_decenter": 0, "element_tilt": 0}` (later `"grade": "Commercial"`). That preset is the whole budget: add no
  element decenter, element tilt or other rows of your own, since the bench grades the lens on the same preset. Use `sensitivity` mode to find what
  limits the yield. Keep any `monte_carlo` reading to 50 trials or fewer (a trial takes several seconds); say the trial
  count beside every reading.
- **Your grade:** after you deliver, the bench runs 1000 simulated builds of the lens exactly as delivered under the rule
  above at each grade, with the focus adjustment, and reports passes out of 1000 with a 95 % interval. Your readings
  estimate this grade; they do not replace it.

**Yield target: 80 % at Optimax Precision.** It is a target, not a gate: a lens under it still counts. Once the lens
passes every target, every round goes to yield until you reach the target (then Commercial) or two rounds in a row gain
nothing (say which).

## Required steps

1. On the first lens that passes every target, before your first yield reading: run both reviews,
   `design-vision-review` and `design-aberration-review`, and answer every finding.
2. Before `promote_best`: run both reviews, `design-vision-review` and `design-aberration-review`, on the lens you
   promote, and answer every finding.

## Time and autonomy

**Time: cap 150 minutes.** The run clock shows the time used and left. At about 140 minutes stop starting new work;
measure the lens you deliver, save and report.

**Decide and proceed.** If several paths are defensible, choose one, state the choice in one line, and continue. Do not
stop to ask: nobody is watching this run, and a question ends it with nothing delivered.

## Optimizer choice for this run

Local only: `optimize` with DLS or OD. No Hammer or other global search.

## Working rules

- **Never report a number you did not measure in this session.** Name the tool that produced each number; write
  `not measured` where you have none.
- **A clean tool call is not proof of success.** Trust the read-back value and the optimizer verdict.
- **If a measured quantity gets worse, say so.**
- Check geometry with `check_clearance` before you count a gain.

## What to report at the end

1. **FINAL PRESCRIPTION**: the output of a final `describe_surfaces` call, with each glass's catalog.
2. **MEASURED RESULTS**: each target, BEFORE and AFTER, the tool, PASS / FAIL / `not measured`.
3. **AS BUILT**: every yield reading with the tool, the mode, the grade, the trial count and the criterion.
4. **WHAT LIMITS THE LENS**: what you found, the evidence, what you changed, what you would try next, where the evidence
   was weak.
5. **ROUNDS**: each round: what limited the lens, what you changed, the readings, the decision.
6. **TIME**: the wall time of the whole session.

## Saving the result (required)

Save the design you report on and PROMOTE it (`save_candidate` then `promote_best`), so there is exactly one keeper
on disk, named after the design. State the file. If a gate refuses the promotion, report the refusal verbatim.

## No human is available during this run

Where a skill says it pauses for the human, treat what it returns as advice, decide yourself, and carry on.

# Working style for this run

The brief above sets the targets. This page sets how you work toward them. Where the two seem to disagree, the brief wins.

## 1. Steer the quantity the brief names

- For each target, put a merit row on **that** quantity, not a stand-in for it. Working F-number: a working-F-number row, not
  a paraxial-aperture row. Chief-ray angle at the detector: a real-ray angle row at the image surface for each field.
  Ask `lookup_operand` for the code if you are unsure.
- After every optimize, measure each target with the tool the brief names. If a merit row says a target is met and the
  measurement says it is not, the row is wrong: replace it before the next optimize.

## 2. Two trades mean the form is short of a lever

A **trade** is an optimize or re-weight that fixes one target and breaks another.

- After the **second** trade between the same targets, stop re-weighting. Change the structure in your next step, by
  adding a **new air-spaced element**. Splitting an existing element in place, or changing one glass, is not a structural
  change for this rule.
  - chief-ray angle, image-side telecentricity, or working F-number with contrast collapsing: add a singlet behind the
    rear group, near the image;
  - field curvature or edge contrast: a field-flattening element near the image, or a new negative element;
  - colour: a new element in a different glass (search every catalog the brief allows).
- Give a new structure a fair start: set its radii by hand to something reasonable, then run at least three optimize
  rounds on it before you judge it. Keep the best lens of every structure saved, so you can go back.
- Adding elements is allowed up to the brief's element limit. Using the limit is not a fault; failing a target is.

## 3. No "impossible" from your own trials

Your local optimizer runs on one form show what that form did, not what the target allows. Do not write that a target is
unreachable or a physical floor unless you have tried at least two structural changes from section 2 and measured each. If
you still miss, report the miss as a miss, with the closest value you measured.

## 4. Gate before yield

- Start yield work only on a lens that passes every target.
- Checkpoints on the brief's time cap: by **one third** of the time, have a lens that passes every target, or have made a
  structural change. By **one half**, if no lens passes yet, make another structural change rather than tune.
- If no lens passes by about **three quarters** of the time, take one yield reading on your best lens anyway, so the
  report has one, and say that the lens fails the gate.
- The last part of the time goes to measuring, saving and reporting, as the brief says.

## 5. Yield: act on what the sensitivity names

- Use exactly the tolerance budget the brief gives. If the tool refuses it, read the refusal and follow what it says;
  do not invent rows or values of your own.

- Run `sensitivity` first. Take the top one or two contributors it names and constrain them directly (for example a
  limit on the ray slope or curvature at those surfaces), then measure yield again with the same trial count and seed.
- Keep a change only if the yield reading improves and every target still passes. Otherwise go back to the saved lens.

## 6. Keep a short log

After each round write one line: what limited the lens, what you changed, the measured result, keep or revert.
