<!-- Published copy. Edits to the text the agent received: the status line drops its date; the status line names the challenge generically. -->
# Design brief — A 16 mm f/2.8 machine-vision lens for PCB inspection at 500 mm: corner contrast on a 2/3-inch sensor, then as-built yield

End-to-end run (form + yield), 2/3-inch sensor, spherical-only variant (challenge 01 of a written lens-design challenge).

The lens images a printed circuit board 500 mm away onto a 2/3-inch sensor (11.0 mm image circle). Holding the full
field, f/2.8 and the 500 mm working distance at once is the hard part: contrast falls off in the corners. Done means a
lens that meets every target below, measured, saved and promoted.

The form, the glasses, the stop position and the order of work are yours to decide.

## Starting point

There is no seed file. Build your own starting lens from a documented form for this job: a wide-angle industrial lens
or a reverse-telephoto (retrofocus) form. Say which form you chose and why, in one line. Save the starting lens with
`save_candidate` before you optimize it, and report it as your BEFORE state.

## Targets (the lens you deliver must meet every one)

- **Conjugates:** object plane 500 mm in front of the first vertex. Effective focal length 16.0 +/- 0.2 mm. Entrance
  pupil diameter 5.714 mm; working f-number 2.80 +/- 0.05.
- **Waveband:** 486.1, 546.1, 587.6 and 656.3 nm, weights 1, 2, 2, 1; primary 587.6 nm.
- **Field:** real image heights 0, 1.72, 3.44, 4.38 and 5.50 mm at nominal focus; freeze the matching object points.
  Flat detector.
- **Contrast at 60 lp/mm** (polychromatic FFT MTF, the lower of sagittal and tangential at each field), at 0 / 1.72 /
  3.44 / 4.38 / 5.50 mm: >= 0.68 / 0.60 / 0.52 / 0.40 / 0.28. Measure every field yourself.
- **Fine detail at 100 lp/mm** (same measure): >= 0.45 on axis, >= 0.28 at 1.72 and 3.44 mm, >= 0.10 at 4.38 and 5.50
  mm.
- **Distortion:** absolute value <= 3.5 %, against paraxial magnification at 587.6 nm.
- **Relative illumination:** >= 45 % at the edge field, normalised to the axis.
- **Chief-ray angle at the detector:** <= 18 degrees at every field.
- **Envelope:** at most 11 elements, spherical surfaces only (no aspheres, conic 0). First vertex to sensor <= 70 mm. Rear vertex to
  sensor >= 12 mm. Clear diameter <= 40 mm.
- **Glass and geometry:** catalog glasses only. Centre thickness >= 1.0 mm, edge thickness >= 0.7 mm, air separation
  >= 0.15 mm across overlapping clear apertures (bonded interfaces excepted). No masked or vignetted-away failed rays;
  do not change field weights to improve a score.

## The as-built goal

- **Gate:** every target above. A lens that misses any of them fails, whatever its yield.
- **Score first:** the share of builds that pass the as-built rule: 60 lp/mm MTF (the lower of sagittal and tangential)
  >= 0.55 / 0.48 / 0.42 / 0.32 / 0.20 at 0 / 1.72 / 3.44 / 4.38 / 5.50 mm, each field against its own floor, and
  absolute distortion <= 4.0 %, at a single axial focus adjustment of up to +-0.10 mm set at assembly. Then, among lenses with the same yield, the lowest nominal 60 lp/mm MTF across all
  fields and both orientations (higher is better); report the field that sets it.
- **Rule (the grade's tolerances, camera grade):** radius +-0.20 % per curved surface; glass centre thickness
  +-50 um; air spacing between groups +-30 um; group decenter X and Y +-25 um; group tilt X and Y +-3 arcmin; index
  +-0.0005 per element; detector tilt X and Y +-3 arcmin; each singlet or cemented group is one rigid mount; normal
  draws, sigma one third of each bound.
- **Your instruments:** the `tolerance` tool (read its description for the contract). It has no MTF criterion: build a
  merit whose value tracks the as-built rule (for example MTF and distortion rows at every field, mirrored fields
  included, since decenters break symmetry), load it, and run the tool with `criterion="merit"`. Its budget takes a
  vendor preset plus element decenter and tilt, not the table above: use
  `budget={"vendor": "Generic", "grade": "Precision", "element_decenter": 0.025, "element_tilt": 0.05}`, the
  closest it offers, and say so beside every reading. Restore the design merit before you optimize the lens again.
- **Your grade:** after you deliver, the bench screens 200 and then judges 1000 simulated builds of the lens exactly as
  delivered under the rule above, with the focus adjustment, and reports passes out of 1000 with a 95 % interval. Your
  readings estimate this grade; they do not replace it.

**Yield target: 80 %.** It is a target, not a gate: a lens under it still counts. Once the lens passes every target,
every round goes to yield until you reach the target or two rounds in a row gain nothing (say which).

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

1. **FINAL PRESCRIPTION**: the output of a final `describe_surfaces` call.
2. **MEASURED RESULTS**: each target, BEFORE and AFTER, the tool, PASS / FAIL / `not measured`; the score and its
   field.
3. **AS BUILT**: every yield reading with the tool, the mode, the merit and the budget that produced it.
4. **WHAT LIMITS THE LENS**: what you found, the evidence, what you changed, what you would try next, where the evidence
   was weak.
5. **ROUNDS**: each round: what limited the lens, what you changed, the readings, the decision.
6. **TIME**: the wall time of the whole session.

## Saving the result (required)

Save the design you report on and PROMOTE it (`save_candidate` then `promote_best`), so there is exactly one keeper
on disk, named after the design. State the file. If a gate refuses the promotion, report the refusal verbatim.

## No human is available during this run

Where a skill says it pauses for the human, treat what it returns as advice, decide yourself, and carry on.
