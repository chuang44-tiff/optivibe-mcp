# 25 mm f/1.0 LWIR lens, passive athermal

[← All 0.2.8 demos](README.md)

![The 25 mm f/1.0 passive athermal LWIR lens the agent delivered, with the detector's germanium window](lwir-layout.png)

## The brief

- **25 mm f/1.0 passive athermal LWIR lens, no seed (our brief; the challenge sheet has no infrared lens).** An uncooled
  640 × 512, 17 µm bolometer behind a 1.0 mm germanium window; 8 / 10 / 12 µm; contrast at 29.4 lp/mm (the detector's
  limit) ≥ 0.40 at five fields to 6.97 mm; distortion ≤ 2 %, edge relative illumination ≥ 85 %, at most 4 elements and
  3 aspheres, no diffractive surface, first vertex to detector ≤ 40 mm. Thermal gate: in an aluminium barrel, focus set
  once at 20 °C, worst RMS wavefront ≤ 0.15 waves and focal length within 1 % at −40, −10, 20, 50 and 80 °C. As built,
  at 20 °C: contrast ≥ 0.30 at every field and distortion ≤ 2.5 %, one focus adjustment of up to ±0.10 mm. The brief was
  checked against sold lenses before the run, and the athermal skill was added for it; cap 180 minutes.

## Against lenses on sale

- **25 mm LWIR lens.** 25 mm f/1.0 athermalized LWIR lenses for 17 µm detectors are catalog products rated to −40 or
  −45 °C and +80 °C (operating ranges); no product in the check publishes contrast or focus drift over temperature. See
  the results below.

## Results

Numbers carry one of two labels, defined on the [overview](README.md): "re-read by the judge" or "the run's own reading".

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
the later values do not confirm the judge's 88.9 % (see [Limits](limits.md), item 6).

**Against lenses on sale.** Wavelength Optical Electronics lists a 25 mm f/1.0 athermalized family for 17 µm detectors
rated −45 to +80 °C; SAM's catalog has a focusable 25 mm f/1.0 athermalized lens (OP6413) rated −40 to +80 °C, detector
format not stated in our check. These are operating ranges, not fixed-focus test results. Separately, the literature check found a 4-element
120 mm f/1.1 passive design with 3 aspheres, a germanium element and a diffractive surface, studied to +65 °C; at five
times the focal length it is a different class, not a benchmark for this lens. The products in our check publish operating
ranges, not contrast or focus drift over temperature, and this run did not measure contrast over temperature either. The products are built hardware; this lens is a simulation on extrapolated
material data.

## Shortcomings

- **25 mm LWIR lens.** Our brief: the challenge sheet has no infrared lens, and its tolerance table is one we set. An
  athermal skill was added for this run. The thermal results are the run's own simulation (not re-read by the judge) on
  material data extrapolated from about 1 µm to 8 to 12 µm, contrast over temperature was not measured, and the yield is
  graded at 20 °C only (no build was carried through temperature). Its edge relative illumination passes by 0.6 points.
  The agent's own yield reads disagreed by 15 points on the same seed, for a reason it could not find. The products in our
  check publish operating ranges, not thermal contrast, to compare with.

The tolerance table this lens was judged on: [25 mm f/1.0 LWIR lens](tolerance-tables.md#25-mm-f10-lwir-lens-an-infrared-table-we-set).

[← All 0.2.8 demos](README.md)
