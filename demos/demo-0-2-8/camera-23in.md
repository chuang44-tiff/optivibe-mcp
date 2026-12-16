# 16 mm f/2.8 camera lens, 2/3-inch sensor, spherical only

[← All 0.2.8 demos](README.md)

![The 16 mm f/2.8 camera lens on a 2/3-inch sensor, spherical only; the lens is small because the 500 mm object is drawn](camera-23in-spherical-layout.png)

## The brief

- **The same spherical camera on a 2/3-inch sensor (our variant, not from the challenge).** Image heights 0 / 1.72 /
  3.44 / 4.38 / 5.50 mm with the same contrast targets and as-built floors per field; the brief named the camera-grade
  table, and its in-loop budget the closest preset to it.

## Against lenses on sale

- **16 mm camera, 2/3-inch.** Sold by Kowa, Basler (a 16 mm f/2.8) and Navitar. Distortion and the 100 lp/mm floors are
  looser than products publish, and f/2.8 is slower than most stocked lenses. The check also notes that the brief's
  draw rule (sigma one third of each bound) is stricter than the tolerancing tool's default (a bound of two sigma).

## Results

Numbers carry one of two labels, defined on the [overview](README.md): "re-read by the judge" or "the run's own reading".

**Our smaller-format variant of the camera brief, not part of the challenge.** The same 16 mm f/2.8 at 500 mm, spherical
surfaces only, on a 2/3-inch sensor: image heights 0 / 1.72 / 3.44 / 4.38 / 5.50 mm with the same per-field contrast
targets and as-built floors as the 1.1-inch brief. The agent delivered 7 elements, all spherical, in 63 minutes.

| 60 lp/mm contrast, lower of S and T | 0 mm | 1.72 mm | 3.44 mm | 4.38 mm | 5.50 mm |
|---|---|---|---|---|---|
| re-read by the judge | 0.779 | 0.778 | 0.793 | 0.806 | 0.667 |
| the run's own reading | 0.775 | 0.774 | 0.788 | 0.802 | 0.663 |
| nominal target | 0.68 | 0.60 | 0.52 | 0.40 | 0.28 |
| 100 lp/mm, the run's own reading | 0.610 | 0.610 | 0.658 | 0.662 | 0.489 |
| 100 lp/mm target | 0.45 | 0.28 | 0.28 | 0.10 | 0.10 |

| | measured | target | who measured |
|---|---|---|---|
| distortion | 2.98 % | ≤ 3.5 % | re-read by the judge |
| distortion | 2.83 % | ≤ 3.5 % | the run's own reading |
| focal length | 15.961 mm | 16.0 ± 0.2 mm | the run's own reading |
| working f-number | 2.837 | 2.80 ± 0.05 | the run's own reading |
| relative illumination, edge | 94.0 % | ≥ 45 % | the run's own reading |
| chief-ray angle, largest | 11.2° | ≤ 18° | the run's own reading |
| track | 57.19 mm | ≤ 70 mm | the run's own reading |
| rear vertex to sensor | 12.4995 mm | ≥ 12 mm | the run's own reading |

**As built.** The same draw rule, floors and ±0.10 mm focus adjustment as the 1.1-inch lens, graded on both tables with
the same judge rule (the travel row included) and the same seeds, so the two grades differ only by the table.

| | camera-grade table | higher-precision camera-grade table |
|---|---|---|
| screen | 172 of 200 (86.0 %; 80.5 to 90.1 %) | 200 of 200 (100 %; 98.1 to 100 %) |
| judge | **839 of 1000 (83.9 %; 81.5 to 86.0 %)** | **987 of 1000 (98.7 %; 97.8 to 99.2 %)** |
| builds at the ±0.10 mm travel limit | 128 | 9 |
| over a limit with focus inside travel | 33 | 4 |
| untraceable | 0 | 0 |

No build passed the camera-grade table and failed the higher-precision one. A near-zero-tolerance check (one millionth
of the table) passed 50 of 50. Only 33 of the 1000 builds (3.3 %) failed with focus inside the ±0.10 mm travel.

**Most failed builds on the camera-grade table reached the focus limit.** 128 of the 161 failed builds reached the
±0.10 mm travel limit; 33 were over a limit with focus inside travel. How many of the 128 would pass with more travel
was not measured, so the judged yield stays 83.9 % under the brief's rule. The ±0.10 mm is the challenge's assembly
allowance, not a property of the glass: the tolerances move this lens's focus further than it allows. The judge's
travel guide reads up to about 0.15 low in ratio on negative focus moves (cause not found), and which field fails most
was not measured.

The agent's own estimate was 165 of 200 (82.5 %), on the closest preset to the camera-grade table and with a focus
compensator of about ±0.5 mm, not ±0.10 mm.

## Shortcomings

- **16 mm camera, 2/3-inch, spherical.** Our smaller-format variant, not part of the challenge, and an easier format: it
  does not show the 1.1-inch problem solved. It met the 80 % target with an interval of 81.5 to 86.0 %. Of its 161
  failed builds, 128 reached the ±0.10 mm focus limit; how many more travel would recover was not measured, and the
  judge's travel guide reads up to about 0.15 low in ratio on negative focus moves (cause not found).

The tolerance table this lens was judged on: [16 mm camera lenses](tolerance-tables.md#16-mm-camera-lenses-11-inch-and-23-inch-sensors).

[← All 0.2.8 demos](README.md)
