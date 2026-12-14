<!-- Published copy. Edits to the text the agent received: the status line drops its date; one bracketed note drops an approval remark. The other bracketed notes are the brief's own. -->
# Design brief — A 25 mm f/1.0 passive LWIR thermal-camera lens: image quality from 8 to 12 µm, held from -40 to 80 °C, then as-built yield

End-to-end run (form, thermal and yield in one session).

The lens images a scene onto an uncooled microbolometer across 8 to 12 µm. The barrel and the detector mount change
temperature, and the operator sets focus once at assembly. Infrared materials change index with temperature far more
than visible glass, so holding focus across -40 to 80 °C in an aluminium barrel with no refocus is the hard part. Done
means a lens that meets every target below, measured, saved and promoted.

The form, the materials, the stop position and the order of work are yours to decide.

## System purpose

- **Application:** a passive thermal-imaging lens for an uncooled 640 × 512 microbolometer with 17 µm pixels (active
  area 10.88 × 8.70 mm, diagonal 13.93 mm).
- **Before and after:** the object is at infinity. Behind the lens is a 1.0 mm germanium detector window, then the flat
  detector, both mounted on the same aluminium barrel as the lens.
- **Priority:** every nominal and thermal target (a gate), then as-built yield (the score), then everything else.

## Starting point

There is no seed file. Build your own starting lens from a documented form for this job: an LWIR thermal-camera
objective. Say which form you chose and why, in one line. Save the starting lens with `save_candidate` before you
optimize it, and report it as your BEFORE state.

## Targets at 20 °C (the lens you deliver must meet every one)

- **Conjugates:** object at infinity. Effective focal length 25.0 +/- 0.3 mm. Entrance pupil diameter 25.0 mm; working
  f-number 1.00 +/- 0.03.
- **Waveband:** 8, 10 and 12 µm, equal weights; primary 10 µm. Keep all three in every thermal state.
- **Field:** real image heights 0, 3.48, 4.88, 6.00 and 6.97 mm (0, 0.5, 0.7, 0.86 and 1.0 of the half diagonal) at
  nominal focus; freeze the matching field angles. Flat detector, the 1.0 mm germanium window in front of it.
- **Contrast at 29.4 lp/mm** (the detector's Nyquist; polychromatic FFT MTF, the lower of sagittal and tangential at
  each field): >= 0.40 at every field. Measure every field yourself.
- **Distortion:** absolute value <= 2.0 % [choice; the research found <= 1 % on a commercial reference], against
  EFL × tan(field angle) at 10 µm (the object is at infinity).
- **Relative illumination:** >= 85 % at the edge field, normalised to the axis [choice; the reference reads 93-96 %].
- **Envelope:** at most 4 elements, not counting the detector window, and at most 3 even aspheric surfaces (r^4, r^6,
  r^8) [choice; the closest published athermal fast-LWIR objective uses 3 aspheres in 4 elements]. No diffractive
  surfaces (the `thermal` tool does not model them). First vertex to detector <= 40 mm [choice; a catalog 25 mm f/1.0 LWIR lens is 27.3 mm
  long]. Rear lens vertex to window >= 8.5 mm [a catalog 25 mm f/1.0 lens has 9.0 mm].
  Clear diameter <= 40 mm [choice].
- **Material choice by this band's dispersion:** the visible Abbe number does not exist or means nothing for 8 to
  12 µm. Choose and pair materials on their dispersion across this band, computed from each material's index at 8, 10
  and 12 µm (`lookup_glass` with a wavelength): V = (n10 - 1) / (n8 - n12). Report V for every material you use.
  `find_glasses` finds infrared materials through its dn/dT window (`thermal_wavelength=10`), not its Abbe window.
- **Materials:** catalog infrared materials whose index data cover 8 to 12 µm and that carry thermal data (dn/dT and
  expansion). No catalog states dn/dT across the whole -40 to 80 °C range, so for each material name its catalog, the
  source of its thermal data, and the wavelength and temperature range that data covers; flag every thermal reading that
  rests on data extrapolated past that range as extrapolated (a material with no thermal data makes the thermal result
  unverified). No thallium-bearing materials (KRS-5) [choice: toxic, and not used in commercial thermal lenses].
- **Geometry:** centre thickness >= 1.5 mm, edge thickness >= 1.0 mm, air separation >= 0.5 mm across overlapping clear
  apertures [choice: IR elements are thicker than visible ones]. No masked or vignetted-away failed rays; do not change
  field weights to improve a score.

## Thermal targets (passive; no refocus away from 20 °C)

- **Model:** reference 20 °C, 1 atm; uniform temperature at -40, -10, 20, 50 and 80 °C. Aluminium housing,
  23.6e-6/K, rim-supported gaps, the window and detector on the same barrel. One focus setting at 20 °C; at the other
  temperatures only passive expansion moves the detector. No focus solves.
- **At every one of the five temperatures:** worst RMS wavefront (the `thermal` tool's measure) <= 0.15 waves at every
  field at the fixed detector plane [choice: the tool reads wavefront, not MTF], and EFL within 1 % of its 20 °C value.
  If you can read MTF at each temperature, report 29.4 lp/mm MTF per field beside it; it is not a gate.
- For diagnosis only, report how far a freely refocused detector would move from the fixed plane at each temperature.

## The as-built goal

- **Gate:** every target above, 20 °C and thermal. A lens that misses any of them fails, whatever its yield.
- **Score first:** the share of builds that pass at 20 °C: 29.4 lp/mm MTF (the lower of sagittal and tangential)
  >= 0.30 at every field and absolute distortion <= 2.5 %, at a single axial focus adjustment of up to +-0.10 mm set at
  assembly. Then, among lenses with the same yield, the worst RMS wavefront over the five temperatures (lower is
  better); report the temperature and field that set it.
- **Rule (the grade's tolerances) [choice: a commercial thermal-lens table]:** radius +-0.20 %
  per curved surface; centre thickness +-50 µm; air spacing between groups +-30 µm; element decenter X and Y +-25 µm;
  element tilt X and Y +-3 arcmin; index +-0.0010 per element; detector tilt X and Y +-3 arcmin; each element is one
  rigid mount; asphere coefficients fixed; normal draws, sigma one third of each bound.
- **Not graded in this run:** joint thermal yield (each build carried through the temperature range). No instrument here
  reads it; write `not measured`.
- **Your instruments:** the `thermal` tool for every thermal target, and the `tolerance` tool for yield (read each
  description for the contract). The tolerance tool has no MTF criterion: build a merit whose value tracks the as-built
  rule (MTF and distortion rows at every field, mirrored fields included, since decenters break symmetry), load it,
  and run the tool with `criterion="merit"`. Its budget takes a vendor preset plus element decenter and tilt, not the
  table above: use `budget={"vendor": "Generic", "grade": "Precision", "element_decenter": 0.025,
  "element_tilt": 0.05}`, the closest it offers, and say so beside every reading. Restore the design merit before you
  optimize the lens again.
- **Your grade:** after you deliver, the bench screens 200 and then judges 1000 simulated builds of the lens exactly as
  delivered under the rule above, at 20 °C with the focus adjustment, and reports passes out of 1000 with a 95 %
  interval. Your readings estimate this grade; they do not replace it.

**Yield target: 75 %.** It is a target, not a gate: a lens under it still counts. Once the lens passes every target,
every round goes to yield until you reach the target or two rounds in a row gain nothing (say which). Re-check the
thermal targets on the lens you deliver.

## Required steps

1. On the first lens that passes every target, before your first yield reading: run both reviews,
   `design-vision-review` and `design-aberration-review`, and answer every finding.
2. Before `promote_best`: run both reviews, `design-vision-review` and `design-aberration-review`, on the lens you
   promote, and answer every finding.

## Time and autonomy

**Time: cap 180 minutes.** The run clock shows the time used and left. At about 170 minutes stop starting new work;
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

1. **FINAL PRESCRIPTION**: the output of a final `describe_surfaces` call, with each material, its catalog and the
   source of its thermal data.
2. **MEASURED RESULTS**: each 20 °C target, BEFORE and AFTER, the tool, PASS / FAIL / `not measured`; the score and its
   field.
3. **THERMAL**: each thermal target at each of the five temperatures, the tool, PASS / FAIL; the free-refocus distance
   per temperature.
4. **AS BUILT**: every yield reading with the tool, the mode, the merit and the budget that produced it.
5. **WHAT LIMITS THE LENS**: what you found, the evidence, what you changed, what you would try next, where the evidence
   was weak.
6. **ROUNDS**: each round: what limited the lens, what you changed, the readings, the decision.
7. **TIME**: the wall time of the whole session.

## Saving the result (required)

Save the design you report on and PROMOTE it (`save_candidate` then `promote_best`), so there is exactly one keeper
on disk, named after the design. State the file. If a gate refuses the promotion, report the refusal verbatim.

## No human is available during this run

Where a skill says it pauses for the human, treat what it returns as advice, decide yourself, and carry on.
