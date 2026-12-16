# 16 mm f/2.8 camera lens, 1.1-inch sensor

[← All 0.2.8 demos](README.md)

![The 16 mm f/2.8 camera lens (one asphere allowed) the agent delivered](camera-asphere-layout.png)

## The briefs

- **16 mm f/2.8 camera lens, no seed, at most one asphere.** Object at 500 mm; 60 lp/mm contrast (lower of sagittal and
  tangential) ≥ 0.68 / 0.60 / 0.52 / 0.40 / 0.28 at image heights 0 / 2.75 / 5.50 / 7.00 / 8.80 mm, floors at 100 lp/mm
  too, distortion ≤ 3.5 %, track ≤ 70 mm, at most 11 elements. As built: 60 lp/mm contrast ≥ 0.55 / 0.48 / 0.42 /
  0.32 / 0.20 and distortion ≤ 4.0 %, at one focus adjustment of up to ±0.10 mm. Instrument: a merit function the
  agent builds itself, run through the tolerance tool. Grade: 200, then 1000 builds.
- **The same camera brief, spherical only.** The text is the same except "spherical surfaces only" in place of the
  asphere allowance.

## Against lenses on sale

- **16 mm camera, 1.1-inch.** The class is sold: 16 mm f/2.8 lenses for 1.1-inch sensors from Edmund Optics and Tamron,
  and a faster one from Kowa. The brief's 3.5 % distortion cap is far looser than those products publish (0.2 to
  0.5 %), and its ≥ 12 mm rear clearance is slightly tight (one product ships at 11.9 mm). A published tolerancing study
  found that one focus adjustment alone did not reach its yield target, which fits this lens's 60.1 % on the
  camera-grade table.

## One asphere allowed: results

Numbers carry one of two labels, defined on the [overview](README.md): "re-read by the judge" or "the run's own reading".

The delivered lens has 7 elements in 5 groups and one even asphere.

| 60 lp/mm contrast, lower of S and T | 0 mm | 2.75 mm | 5.50 mm | 7.00 mm | 8.80 mm |
|---|---|---|---|---|---|
| re-read by the judge | 0.802 | 0.765 | 0.765 | 0.758 | 0.742 |
| the run's own reading | 0.798 | 0.760 | 0.760 | 0.752 | 0.736 |
| nominal target | 0.68 | 0.60 | 0.52 | 0.40 | 0.28 |
| 100 lp/mm, the run's own reading | 0.640 | 0.576 | 0.574 | 0.574 | 0.582 |
| 100 lp/mm target | 0.45 | 0.28 | 0.28 | 0.10 | 0.10 |

| | measured | target | who measured |
|---|---|---|---|
| distortion | 3.10 % | ≤ 3.5 % | re-read by the judge |
| distortion | 3.000 % | ≤ 3.5 % | the run's own reading |
| focal length | 15.895 mm | 16.0 ± 0.2 mm | the run's own reading |
| working f-number | 2.817 | 2.80 ± 0.05 | the run's own reading |
| relative illumination, edge | 71.2 % | ≥ 45 % | the run's own reading |
| chief-ray angle, largest | 13.01° | ≤ 18° | the run's own reading |
| track | 66.000 mm | ≤ 70 mm | the run's own reading |
| rear vertex to sensor | 15.582 mm | ≥ 12 mm | the run's own reading |

The judge's and the agent's reads differ by 0.004 to 0.006 in contrast and 0.10 point in distortion. The judge switched
ray aiming to its robust mode; the cause of the difference is not established.

**As built.** Radius, thickness, spacing, group decenter and tilt, index and detector tilt, each a normal draw with
sigma = bound / 3. One axial focus adjustment within ±0.10 mm. A build passes when every field meets its own 60 lp/mm
floor and distortion is ≤ 4.0 %. The lens was graded twice, on the same judge seeds.

**Camera-grade table (the headline).** Radius ±0.20 %, centre thickness ±50 µm, air spacing ±30 µm, group decenter
±25 µm, group tilt ±3′, index ±0.0005, detector tilt ±3′. The agent did not design to this table.

| | builds | passing | yield | 95 % interval |
|---|---|---|---|---|
| screen | 200 | 127 | 63.5 % | 56.6 to 69.9 % |
| judge | 1000 | **601** | **60.1 %** | 57.0 to 63.1 % |

None of the 399 failed builds was untraceable. All 72 builds that reached the 0.10 mm travel limit also exceeded the
combined ratio limit (which includes a travel term). A variant with only the contrast rows in the merit also passed 127
of the same 200 screen builds, but with eight verdicts changing between the two, so the shares of contrast and
distortion in the full grade were not isolated. Which field fails most was not measured. Median worst ratio 0.942,
90th percentile 1.187. A near-zero-tolerance check (one millionth of the table) passed 50 of 50 first.

**The higher-precision camera-grade table (the challenge's table; what the agent designed to).** Radius ±0.10 %, centre thickness ±30 µm, air spacing ±25 µm,
group decenter ±15 µm, group tilt ±2′, index ±0.0002, detector tilt ±3′.

| | builds | passing | yield | 95 % interval |
|---|---|---|---|---|
| screen | 200 | 197 | 98.5 % | 95.7 to 99.5 % |
| judge | 1000 | **972** | **97.2 %** | 96.0 to 98.1 % |

In this judge, 974 builds met every optical ratio and 2 of them reached the 0.10 mm travel limit, so the yield is 972 by
the rule and 974 without the travel limit. Median worst ratio 0.780, 90th percentile 0.888.

The two grades differ in more than the table. The camera-grade judge carries a row that steers the focus adjustment
inside its travel, and it assigns thickness errors in the last group to the detector position, so the back gap carries
only the adjustment. The earlier judge had neither. How much of the drop from 97.2 % to 60.1 % comes from the judge
rule rather than the table was not measured.

## Spherical only (not judged)

**The lens failed the gate, so it was not judged.** All of this section is the run's own reading; nothing here was
re-read. The tool return does not label its five series by image height, so the columns are in the order the run
reported them (fields 1 to 5).

| | field 1 | field 2 | field 3 | field 4 | field 5 |
|---|---|---|---|---|---|
| 60 lp/mm contrast | 0.577 | 0.640 | 0.398 | 0.224 | 0.074 |
| 60 lp/mm target (0 / 2.75 / 5.50 / 7.00 / 8.80 mm) | 0.68 | 0.60 | 0.52 | 0.40 | 0.28 |
| 100 lp/mm contrast | 0.366 | 0.416 | 0.287 | 0.036 | 0.018 |
| 100 lp/mm target | 0.45 | 0.28 | 0.28 | 0.10 | 0.10 |

Four of five fields miss at 60 lp/mm and three of five at 100 lp/mm. Distortion 3.34 %, edge relative illumination
89.8 %, track 63.99 mm and 11 elements all pass.

## Shortcomings

- **16 mm camera, 1.1-inch, one asphere.** Missed its yield target on the camera-grade table (60.1 % against 80 %);
  its 97.2 % is on the tighter higher-precision table it designed to, and the two grades also differ in judge rule.
  Which rule and field fail the builds was not isolated. Its last layout review returned no findings after failing to
  read 7 surface labels and making 24 failed tool calls. Its spherical-only sibling missed the nominal gate and was not judged.

## What got worse, and what the agent left open

These are the agent's own reads and statements.

- **Camera, one asphere.** Distortion and edge relative illumination got worse from the start lens and stayed in spec
  (2.98 to 3.000 %, 84 to 71.2 %).
- **Camera, spherical.** Acting on a review moved the on-axis contrast from 0.705 (pass) to 0.577 (fail), while the
  outer two fields rose. The agent reported that a form change the reviewers suggested (split an element, move the stop)
  was not tried.

The tolerance table this lens was judged on: [16 mm camera lenses](tolerance-tables.md#16-mm-camera-lenses-11-inch-and-23-inch-sensors).

[← All 0.2.8 demos](README.md)
