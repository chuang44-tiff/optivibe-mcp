# 10x / NA 0.45 objective

[← All 0.2.8 demos](README.md)

![The 10x / NA 0.45 objective the agent delivered, as OpticStudio draws it](objective-10x-layout.png)

## The brief

- **10x objective, from a seed.** Rework a finished 60x / NA 0.9 dry apochromat into a 10x objective: focal length 20 mm
  ± 1 %, NA 0.45 ± 0.02, working distance ≥ 5 mm to the rim of the last surface, track ≤ 90 mm, the seed's element
  count, spherical surfaces only. Nominal RMS wavefront error ≤ 0.050 / 0.0625 / 0.0675 / 0.075 waves at 0 / 0.5 / 0.7 /
  1.0 field. As built: < 0.07 / 0.085 / 0.091 / 0.10 at every field, with refocus plus one lateral push. Instrument: the
  tolerance tool's sensitivity, gauge and push-picking modes; no Monte Carlo by the agent. Grade: 2000 builds.

## Against lenses on sale

- **10x / NA 0.45 objective.** At the edge of what is sold: the closest catalog 10x objectives (Navitar's 10X HR, Evident's
  UPLXAPO10X) stop at NA 0.40, so NA 0.45 with ≥ 5 mm working distance on a spherical-only form is custom territory.
  Focal length, working distance, field and tube format match products. The 10x tolerance budget matches published
  high-precision shop grades where those exist.

## Results

Numbers carry one of two labels, defined on the [overview](README.md): "re-read by the judge" or "the run's own reading".

| | axis | 0.5 field | 0.7 field | 1.0 field |
|---|---|---|---|---|
| RMS wavefront error, waves (re-read by the judge) | 0.0435 | 0.0457 | 0.0510 | 0.0693 |
| nominal limit | 0.050 | 0.0625 | 0.0675 | 0.075 |
| as-built limit | 0.07 | 0.085 | 0.091 | 0.10 |

The agent's own reads of the four wavefront values agree with the judge's to 4 decimals.

| | measured | target | who measured |
|---|---|---|---|
| focal length | 20.0003 mm | 20 mm ± 1 % | re-read by the judge |
| working distance, at the vertex | 5.870 mm | — | re-read by the judge |
| clearance | passes | no violations | re-read by the judge |
| NA, real marginal ray | 0.4499 | 0.45 ± 0.02 | the run's own reading |
| working distance, at the rim | 5.15 mm | ≥ 5 mm | the run's own reading |
| total track | 78.02 mm | ≤ 90 mm | the run's own reading |
| thickest centre / thinnest glass edge / smallest air gap | 7.90 / 1.236 / 0.517 mm | ≤ 8 / ≥ 1.0 / ≥ 0.5 mm | the run's own reading |
| field sag, S / T | 0.42 / −0.32 µm | ≤ 5 µm | the run's own reading |

**As built.** 2000 builds, with refocus plus one push of up to 0.05 mm on the cemented group the judge picked, which is
the group the agent chose. The tolerance budget is as the brief stated. A build passes when every field meets its own
as-built limit.

| builds passing | yield | 95 % interval | mean worst ratio | 90th-percentile worst ratio | builds at the push limit | target |
|---|---|---|---|---|---|---|
| 1048 of 2000 | **52.4 %** | 50.2 to 54.6 % | 1.032 | 1.308 | 0 | 80 % |

A worst ratio is the largest of the four field values divided by its limit; a build passes at ≤ 1. The nominal lens has
a worst ratio of 0.693. **The target was missed by 27.6 points: about one build in two misses the as-built limits.**

## The instrument and the grade

The brief named a per-field as-built rule and the gauge as the in-loop instrument. The agent's first gauge call passed
the four limits as a list, and the tool refused: "threshold takes ONE number in mode='gauge', got a list; nothing was
opened". Every gauge read after that used one threshold, 0.085 waves, for all four fields. The last read was 6.73 %
over 10 000 model builds; by field, against 0.085: 75.9 / 68.4 / 54.5 / 9.8 %. The judge, at each field's own limit,
measured 52.4 %.

Two things differ between those numbers:

- **One threshold against four.** 0.085 is looser than the rule on axis (0.07) and tighter at full field (0.10), where
  the gauge read 9.8 %.
- **A linear model of the build against ray-traced builds.**

The gauge also used 10,000 model builds against the judge's 2,000. How much of the 45.7-point gap each difference
explains was not measured. The agent's report says so itself: "The gauge accepts
only one threshold, so these are not readings at the brief's per-field limits." The agent used the gauge 13 times (9
returned a yield), the sensitivity mode 6 times and one desensitize call; it did not use the push-picking mode.

## Shortcomings

- **10x / NA 0.45 objective.** Missed its yield target by 27.6 points (52.4 %), and passed nominal only narrowly at full
  field. The agent steered on a gauge number (6.7 %) that was not the brief's score. The brief was launched twice; this
  is the second launch. The 10x tolerance budget matches high-precision shop grades where those are published (power,
  irregularity, thickness, tilt); its decenter, index and Abbe values and its push adjustment have no published
  benchmark.

## What got worse, and what the agent left open

These are the agent's own reads and statements.

- **10x.**
  - Worse than the first passing lens: the delivered lens is worse at full field (0.0693 against 0.0580 waves) and
    longer (78.0 against 63.6 mm); the agent reported spending both on lowering sensitivity.
  - A finding declined: acting on a review finding, the agent tried a 32-degree ceiling on the steepest surface and
    declined it on gauge yield and track, which the agent's report calls a deviation from the brief's rule for declining
    a finding.
  - Left open: the agent ran six glass-swap trials aimed at lateral colour and never used the push-picking mode; its
    report lists as not tried the glass screen on six named surfaces and the rim-ray and spherochromatism rows. It also
    reported that the last optimizer run stopped at its 90 s budget, so the lens is not converged.

The tolerance table this lens was judged on: [10x / NA 0.45 microscope objective](tolerance-tables.md#10x--na-045-microscope-objective).

[← All 0.2.8 demos](README.md)
