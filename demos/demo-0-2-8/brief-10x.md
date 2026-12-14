<!-- Published copy. Edits to the text the agent received: a draft-status line removed; the seed path reads {SEED} (in the run, the full path of the run's own copy of demos/seeds/seed_BEST_apo60x.zmx). -->
# Design brief — Rework a dry 60x apochromat into a long-working-distance 10x / NA 0.45 objective, nominal spec at every field, then as-built yield

The seed is a finished 60x objective with a very short working distance. Scaling it to 10x leaves well under 1 mm of
working distance, so the front group has to be reworked to reach 5 mm while the lens holds its image quality over a
2 mm field. Done means every target below is met, the lens's as-built yield is as high as you can take it in the time, and the lens is measured, saved and promoted.

The order of work, the glass and where you spend margin are yours to decide.

## System purpose

- **Application:** a 10x infinity-corrected dry microscope objective for visible-light imaging of a flat specimen.
- **Before and after:** the specimen (dry, no cover glass) is in front of the lens; behind it, a 200 mm tube lens
  forms the image on a camera.
- **Stop or pupil:** the aperture stop is inside the objective; its place is your choice.
- **Conjugates:** the specimen sits at the objective's front focal plane and the image is at infinity; the 200 mm
  tube lens sets the 10x magnification. Keep the seed's waveband.
- **Priority:** working distance first, then the nominal performance spec at every field (a gate), then as-built yield (the score), then a shorter lens.

## Starting point

**From a seed (load this first).** Load this design with `load_design`:

    {SEED}

A finished infinity-corrected dry apochromatic objective, about 60x / NA 0.9. Read back what it actually is
(prescription, first-order values, field, waveband, element count, working distance) and report it as your BEFORE
state. If the load fails, say so and stop; do not build a replacement from scratch.

## Targets (the lens you deliver must meet every one)

- Effective focal length 20 mm +/- 1 % (10x on a 200 mm tube lens)
- Numerical aperture 0.45 +/- 0.02, by real marginal ray, object space air
- Field: object height 0 to 1.0 mm (a 2 mm diameter specimen field); field points at 0, 0.5, 0.7 and 1.0 of it
- Image quality: see the Performance spec below
- Working distance >= 5.0 mm, from the specimen to the RIM of the last surface (not only the vertex)
- Packaging: total track <= 90 mm; element count the same as the seed; glass centre thickness <= 8 mm; glass edge
  thickness >= 1.0 mm; air gaps >= 0.5 mm; field sag across the 2 mm field <= 5 um
- Form: spherical surfaces only; real catalog glass; cemented joins allowed; still infinity-corrected and dry

## Performance spec

- **Metric:** polychromatic RMS wavefront error to centroid (waves), at 0, 0.5, 0.7 and 1.0 field. Measure every field
  yourself and name the tool for each value.
- **Nominal (the lens you design):** <= 0.050 on axis, <= 0.0625 at 0.5, <= 0.0675 at 0.7, <= 0.075 at full field.
- **As built (the produced lens):** < 0.07 on axis, < 0.085 at 0.5, < 0.091 at 0.7, < 0.10 at full field. See "The
  as-built goal" below: this run designs the nominal lens AND works its yield.
- **Design effort:** standard (aim 10 % past the nominal figure; after 2 rounds in a row with no gain you may stop,
  once half the time is used).
- **How to push:** keep only changes that do not make the lens more sensitive; do not trade a stated limit for
  performance; do not move the stop once it is placed unless a measurement shows the placement is wrong.
- **Reviews outrank the stretch:** act on a review finding about the lens's form or proportions (too long, a long
  empty air space, a slab or a wafer element) and on a "hard to tolerance: yes". Decline one only when you have
  measured that the fix would miss the nominal spec itself; missing the effort's stretch target is not a reason.
  State that measurement beside the finding.

## The as-built goal

- **Gate:** every target above, the nominal spec at every field included. A lens that misses any of them fails,
  whatever its yield.
- **Score:** the share of builds that meet the as-built spec at EVERY field (each field's RWCE under its own as-built
  limit above).
- **Rule:** assembly with refocus plus ONE push, a lateral decenter of one element or cemented group of up to 0.05 mm
  each way. Which group is pushed is your choice; choose it on the lens you deliver and report it. Tolerance budget, on
  every call: `budget={"vendor": "Generic", "grade": "HighPrecision", "element_decenter": 0.010,
  "element_tilt": 0.0167}`.
- **Your instruments:** the `tolerance` tool in its sensitivity, gauge and push-picking modes (read its description
  for the contract). The gauge is your in-loop yield reading. Do not run the tool's Monte Carlo mode yourself: the grade
  is the bench's (below).
- **Your grade:** after you deliver, the bench runs 2000 simulated builds with refocus plus one push on the lens
  exactly as delivered, judged per field against the as-built spec, with the push group it finds best. Your gauge
  readings estimate this grade; they do not replace it.

**Yield target: 80 %** of builds within the as-built spec at every field. It is a target, not a gate: a lens under it
still counts. Once the lens passes the nominal gate, every round goes to yield until you reach the target or two rounds
in a row gain nothing on the gauge (say which).

## Required steps

1. On the first lens that passes the nominal gate, before your first yield reading: run both reviews,
   `design-vision-review` and `design-aberration-review`, and answer every finding.
2. Before `promote_best`: run both reviews on the lens you promote, and answer every finding.

## Time and autonomy

**Time: cap 150 minutes.** The run clock shows the time used and left. At about 140 minutes stop starting new work;
measure the lens you deliver, save and report.

**Decide and proceed.** If several paths are defensible, choose one, state the choice in one line, and continue. Do
not stop to ask: nobody is watching this run, and a question ends it with nothing delivered.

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
2. **MEASURED RESULTS**: each target, BEFORE and AFTER, the tool, PASS / FAIL / `not measured`.
3. **AS BUILT**: the push you chose and why, and every yield reading with the tool and mode that produced it.
4. **WHAT LIMITS THE LENS**: what you found, the evidence, what you changed, what you would try next, where the
   evidence was weak.
5. **ROUNDS**: each round: what limited the lens, what you changed, the readings, the decision.
6. **TIME**: the wall time of the whole session.

## Saving the result (required)

Save the design you report on and PROMOTE it (`save_candidate` then `promote_best`), so there is exactly one keeper
on disk, named after the design. State the file. If a gate refuses the promotion, report the refusal verbatim.

## No human is available during this run

Where a skill says it pauses for the human, treat what it returns as advice, decide yourself, and carry on.
