<!-- Published copy. Edits to the text the agent received: the status line drops its date, its version and its place in our challenge list. -->
# Design brief — A 25 mm f/2.8 passive SWIR inspection lens at 500 mm: contrast from 900 to 1700 nm, held from -20 to 60 °C, then as-built yield

End-to-end run (form, thermal and yield in one session).

The lens images a conveyor 500 mm away onto an InGaAs camera across 900 to 1700 nm. The barrel and the detector mount
change temperature, and the operator sets focus once at assembly. Holding contrast across that wide band and that
temperature range at once, with no refocus, is the hard part. Done means a lens that meets every target below,
measured, saved and promoted.

The form, the glasses, the stop position and the order of work are yours to decide.

## System purpose

- **Application:** a passive SWIR machine-vision lens for inspecting a conveyor.
- **Before and after:** the object plane is 500 mm in front of the first vertex; behind the lens is a flat, bare InGaAs
  detector mounted on the same aluminium barrel.
- **Priority:** every nominal and thermal target (a gate), then as-built yield (the score), then everything else.

## Starting point

There is no seed file. Build your own starting lens from a documented form for this job: a SWIR objective or a
modified double-Gauss. Say which form you chose and why, in one line. Save the starting lens with `save_candidate`
before you optimize it, and report it as your BEFORE state.

## Targets at 20 °C (the lens you deliver must meet every one)

- **Conjugates:** object plane 500 mm in front of the first vertex. Effective focal length 25.0 +/- 0.3 mm. Entrance
  pupil diameter 8.929 mm; working f-number 2.80 +/- 0.05.
- **Waveband:** 900, 1100, 1300, 1500 and 1700 nm, equal weights; primary 1300 nm. Keep all five in every thermal state.
- **Field:** real image heights 0, 4.40, 6.60, 8.80 and 10.80 mm at nominal focus; freeze the matching object points.
  Flat detector.
- **Contrast at 30 lp/mm** (polychromatic FFT MTF, the lower of sagittal and tangential at each field), at 0 / 4.40 /
  6.60 / 8.80 / 10.80 mm: >= 0.46 / 0.42 / 0.40 / 0.38 / 0.35. Measure every field yourself.
- **Fine detail at 50 lp/mm** (same measure): >= 0.20 on axis, >= 0.12 at every other field. Report 12.8 mm
  separately as an optional full-circle reading; it is not a target.
- **Distortion:** absolute value <= 2.0 %, against paraxial magnification at 1300 nm. [choice; the spec check cites
  -0.50 % for a 25 mm SWIR lens and -3.03 % for Edmund's at f/2.1 full open]
- **Relative illumination:** >= 50 % at the edge field, normalised to the axis.
- **Chief-ray angle at the detector:** <= 18 degrees at every field.
- **Envelope:** at most 10 elements [choice; the commercial reference has 9 in 6 groups; the sheet allows 12] and at most
  2 aspheric surfaces. First vertex to sensor <= 85 mm. Rear vertex to sensor >= 8 mm. Clear diameter <= 48 mm.
- **Aspheres:** each aspheric surface departs at most 0.30 mm from its best-fit sphere over its clear aperture, and its
  departure slope stays under 0.05 [choice: a polished glass asphere a shop can make and test; v1 delivered 1.9 mm].
  Report each asphere's departure and how you measured it.
- **Surface steepness:** no refracting surface with an angle of incidence above 45 degrees for any traced ray at any
  field and wavelength [choice: v1 delivered 66 degrees at one surface]. Report the worst surface and its angle.
- **Glass choice by this band's dispersion:** the visible Abbe number and partial dispersion (`vd`, `Pg,F`) do not
  describe 900 to 1700 nm: dense flints are far less dispersive here than their visible numbers say. Choose and pair
  glasses on their dispersion across this band: give `band_short=0.9`, `band_center=1.3`, `band_long=1.7` (µm) to
  `find_glasses`, `find_glass_pair` and `lookup_glass`, which then serve `v_band` = (n1.3 - 1) / (n0.9 - n1.7) and
  `p_band` = (n0.9 - n1.3) / (n0.9 - n1.7) and can window, sort and pair on them. Report `v_band` and `p_band` for every
  glass you use.
- **Glass data:** catalog glasses whose transmission data cover 900 to 1700 nm (internal transmission >= 0.95 at
  1.7 µm, 10 mm) and whose thermal data cover -20 to 60 °C. Name each glass, and give the wavelength range its dn/dT
  fit covers. A thermal result that rests on a dn/dT fit extrapolated past its stated wavelength range is **unverified**:
  report it as such beside each thermal reading, and prefer glasses whose fit covers the band where the choice costs
  you no target.
- **Geometry:** centre thickness >= 1.0 mm, edge thickness >= 0.7 mm, air separation >= 0.15 mm across overlapping clear
  apertures (bonded interfaces excepted). No masked or vignetted-away failed rays; do not change field weights to
  improve a score.

## Thermal targets (passive; no refocus away from 20 °C)

- **Model:** reference 20 °C, 1 atm; uniform temperature at -20, 0, 20, 40 and 60 °C. Aluminium housing, 23.6e-6/K,
  rim-supported gaps, the detector on the same barrel. The object stays 500 mm from the first vertex. One focus setting
  at 20 °C; at the other temperatures only passive expansion moves the detector. No focus solves.
- **At every one of the five temperatures:** 30 lp/mm MTF >= 0.30 at every field, absolute distortion <= 4.0 %, and
  EFL within 1 % of its 20 °C value.
- For diagnosis only, report how far a freely refocused detector would move from the fixed plane at each temperature.

## The as-built goal

- **Gate:** every target above, 20 °C and thermal. A lens that misses any of them fails, whatever its yield.
- **Score first:** the share of builds that pass at 20 °C: 30 lp/mm MTF (the lower of sagittal and tangential) >= 0.24
  at every field and absolute distortion <= 4.5 %, at a single axial focus adjustment of up to +-0.15 mm set at
  assembly. Then, among lenses with the same yield, the worst 30 lp/mm MTF over the five temperatures (higher is
  better); report the temperature and field that set it.
- **Rule (the grade's tolerances, the sheet's SWIR column):** radius +-0.10 % per curved surface; glass centre
  thickness +-40 um; air spacing between groups +-30 um; group decenter X and Y +-20 um; group tilt X and Y +-2 arcmin;
  index +-0.0003 per element; detector tilt X and Y +-3 arcmin; each singlet or cemented group is one rigid mount;
  normal draws, sigma one third of each bound.
- **Not graded in this run:** the sheet's joint thermal yield (each build carried through -20, 20 and 60 °C). No
  instrument here reads it; write `not measured`.
- **Your instruments:** the `thermal` tool for every thermal target, and the `tolerance` tool for yield (read each
  description for the contract), with `criterion="contrast"` and `contrast={"frequency": 30, "floors": 0.24,
  "distortion_max_pct": 4.5, "focus_travel_mm": 0.15}` and `compensator="dls"`. Its budget takes a vendor preset plus
  element decenter and tilt, not the table above: use `budget={"vendor": "Generic", "grade": "HighPrecision",
  "element_decenter": 0.020, "element_tilt": 0.0333}`, the closest it offers, and say so beside every reading. The tool
  cannot apply the detector tilt: say so beside every reading. Use `sensitivity` mode to find what limits the yield;
  keep any `monte_carlo` reading to 50 trials or fewer (a trial takes several seconds) and give the trial count beside
  it.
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

1. **FINAL PRESCRIPTION**: the output of a final `describe_surfaces` call, with each glass and the source of its
   transmission and thermal data.
2. **MEASURED RESULTS**: each 20 °C target, BEFORE and AFTER, the tool, PASS / FAIL / `not measured`; the score and its
   field.
3. **THERMAL**: each thermal target at each of the five temperatures, the tool, PASS / FAIL; the free-refocus distance
   per temperature.
4. **AS BUILT**: every yield reading with the tool, the mode, the criterion, the trial count and the budget.
5. **WHAT LIMITS THE LENS**: what you found, the evidence, what you changed, what you would try next, where the evidence
   was weak.
6. **ROUNDS**: each round: what limited the lens, what you changed, the readings, the decision.
7. **TIME**: the wall time of the whole session.

## Saving the result (required)

Save the design you report on and PROMOTE it (`save_candidate` then `promote_best`), so there is exactly one keeper
on disk, named after the design. State the file. If a gate refuses the promotion, report the refusal verbatim.

## No human is available during this run

Where a skill says it pauses for the human, treat what it returns as advice, decide yourself, and carry on.
