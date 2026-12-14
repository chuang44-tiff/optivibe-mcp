<!-- Published copy. Edits to the text the agent received: the status line drops its date, drops its draft marker and names the challenge generically; one published note added below the Bands item. -->
# Design brief — A dual-band (850 / 1050 nm) telecentric scan lens: one pivot, one flat target, one scan law, then as-built yield

End-to-end run (form + yield) (challenge 02 of a written lens-design challenge).

A scanner alternates between an 850 nm and a 1050 nm source and steers the beam about one pivot point. The lens must
put both bands on the same flat target, with the same scan law and near-normal incidence, so one angular calibration
serves both. The diagonal corner, where both scan axes reach full deflection, is the hardest point. Done means a lens
that meets every target below, measured, saved and promoted.

The form, the glasses and the order of work are yours to decide.

## Starting point

There is no seed file. Build your own starting lens from a documented form: a scan (f-theta) lens or an inverted
finite-field objective. Say which form you chose and why, in one line. Save the starting lens with `save_candidate`
before you optimize it, and report it as your BEFORE state.

## Targets (the lens you deliver must meet every one)

- **System:** centred sequential lens, collimated input in air, the stop external to the lens at the common scan
  pivot. Flat target, fixed for both bands.
- **Bands:** band A at 810, 850, 890 nm; band B at 1000, 1050, 1100 nm; weights 1, 2, 1 within each band. Set the two
  bands up so each can be measured on its own (for example as two configurations).
  *(Published note, not in the brief the agent received: the tolerance tool refuses a lens with two configurations
  when criterion="merit"; the agent tolerance-checked a single-configuration stand-in, as the demo page says.)*
- **Focal length:** 35.8 +/- 0.5 mm at each band centre.
- **Scan grid:** independent optical X and Y beam angles of -7.5, -3.75, 0, +3.75 and +7.5 degrees: all 25 pairs,
  including the four corners. These are beam angles, not mirror rotations.
- **Scan law:** ideal target position = 35.8 mm times each angle in radians. At both band centres, the largest radial
  position error over the grid <= 70 um, with no fitted rescaling.
- **Telecentricity:** chief-ray incidence on the target <= 1.0 degree at every grid point and wavelength.
- **Focus quality:** uniform 4 mm pupil. At every grid point, polychromatic geometric RMS spot radius about the band's
  own centroid <= 6 um in band A and <= 8 um in band B. The two band centroids within 15 um of each other.
- **Envelope:** pivot to first vertex 10 to 22 mm. Last vertex to target >= 23 mm. Pivot to target <= 95 mm. At most 8
  elements and at most 2 aspheric surfaces. Clear diameter <= 36 mm.
- **Glass and geometry:** catalog glasses with transmission data covering 810 to 1100 nm. Centre thickness >= 1.0 mm,
  edge thickness >= 0.7 mm, air separation >= 0.15 mm across overlapping clear apertures (bonded interfaces excepted).
  No masked failed rays.

Measure every grid point yourself; a symmetric quadrant is acceptable only if you show the lens is rotationally
symmetric and name the points you skipped.

## The as-built goal

- **Gate:** every target above. A lens that misses any of them fails, whatever its yield.
- **Score first:** the share of builds that pass the as-built rule at every grid point: RMS spot radius <= 9 um in band
  A and <= 11 um in band B, radial position error <= 100 um at both band centres, chief-ray incidence <= 1.5 degrees,
  band centroid separation <= 25 um, at a single axial target adjustment of up to +-0.15 mm set at assembly. Then the
  worst position error, then the worst band separation (lower is better).
- **Rule (the grade's tolerances):** radius +-0.08 % per curved surface; glass centre thickness +-25 um; air spacing
  between groups +-20 um; group decenter X and Y +-12 um; group tilt X and Y +-1.5 arcmin; index +-0.0002 per element;
  target tilt X and Y +-2 arcmin; each singlet or cemented group is one rigid mount; normal draws, sigma one third of
  each bound.
- **Your instruments:** the `tolerance` tool (read its description for the contract). Its RMS spot criterion is a
  start; for the whole rule, build a merit whose value tracks it (spot, position, incidence and separation rows over
  the grid, both bands; decenters break symmetry, so do not rely on a quadrant), load it, and run the tool with
  `criterion="merit"`. Its budget takes a vendor preset plus element decenter and tilt, not the table above: use
  `budget={"vendor": "Generic", "grade": "HighPrecision", "element_decenter": 0.012, "element_tilt": 0.025}`, the
  closest it offers, and say so beside every reading. Restore the design merit before you optimize the lens again.
- **Your grade:** after you deliver, the bench screens 200 and then judges 1000 simulated builds of the lens exactly as
  delivered under the rule above, with the target adjustment, and reports passes out of 1000 with a 95 % interval. Your
  readings estimate this grade; they do not replace it.

**Yield target: 80 %.** It is a target, not a gate: a lens under it still counts. Once the lens passes every target,
every round goes to yield until you reach the target or two rounds in a row gain nothing (say which). More elements
than the minimum are allowed (up to 8) where they make the lens easier to build.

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
2. **MEASURED RESULTS**: each target, BEFORE and AFTER, the tool, PASS / FAIL / `not measured`; the score.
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
