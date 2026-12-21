# Demo: one unattended agent per lens, from brief to judged as-built yield

**Four briefs, four reported runs, no human during the run (the 10x brief was launched twice; the first launch ended
with no lens promoted, see [Limits](limits.md)). Three of the four started from no seed lens, and every run used local optimization
only. In each run one designing agent worked inside the harness: its
reviewer subagents, skills, hooks and typed tools. Three lenses passed their nominal targets (by the agents' reads, with
the main ones re-read by the judge) and were judged; the fourth missed and was not.** An independent Monte Carlo judge
then built each judged lens many times in simulation.

Two labels say who measured a number. "Re-read by the judge" means the judge measured it on a fresh load of the
delivered file (its checksum equals the promoted file's in all three judged runs). "The run's own reading" means the
agent measured it during the run and nobody re-read it.

The camera and scan-lens briefs come from a written lens-design challenge: a set of target sheets with a tolerance table
for each lens. "The challenge's tolerance rules" means that table as the brief states it. The **camera-grade table**
(radius ±0.20 %, centre thickness ±50 µm, air spacing ±30 µm, group decenter ±25 µm, group tilt ±3′, index ±0.0005,
detector tilt ±3′) is a looser table we set for camera lenses; the LWIR table is built from it.

**A yield is relative to its tolerance table.** The same lens passes more builds on a tighter table and fewer on a
looser one; for a lens with nominal margin, tight enough tolerances make nearly every build pass. So each yield below is read with its table, and
yields on different tables are not compared. Every table is listed on the [tolerance tables](tolerance-tables.md) page.

| lens | judged yield | what was judged | target in the brief |
|---|---|---|---|
| [10x / NA 0.45 microscope objective](objective-10x.md) | **52.4 %** (1048 of 2000 builds) | 2000 builds; refocus plus one lateral push of up to 0.05 mm; each field against its own as-built wavefront limit | 80 % |
| [dual-band telecentric scan lens](scan-lens.md) | **100 %** (1000 of 1000; 95 % interval 99.6 to 100 %) | the challenge's tolerance rules; 1000 builds after a 200-build screen; normal draws, sigma = bound / 3; one axial target adjustment within ±0.15 mm | 80 % |
| [25 mm f/1.0 LWIR thermal lens, passive athermal, −40 to +80 °C](lwir.md) | **88.9 %** (889 of 1000; 95 % interval 86.8 to 90.7 %) | an infrared table we set (the camera-grade values with index ±0.0010); 1000 builds after a 200-build screen; one axial focus adjustment within ±0.10 mm; graded at 20 °C | 75 % |
| [16 mm f/2.8 camera lens, spherical only (1.1-inch sensor)](camera-1in.md#spherical-only-not-judged) | not judged | missed four of five 60 lp/mm contrast targets nominally | 80 % |

What to read from the table:

- **The LWIR lens met every nominal and thermal target and its yield target** (88.9 % against 75 %). With focus fixed at
  20 °C, the model passed all five temperature checks; the agent chose its materials (chalcogenide, ZnSe and germanium)
  to offset the thermal focus shift and used the thermal tool only to measure. The thermal numbers are the run's own,
  on extrapolated material data, and the 88.9 % is graded at 20 °C only. [The LWIR page](lwir.md).
- **The 10x missed its yield target.** The agent's own yield instrument read 6.7 % at one threshold for all fields
  where the judge measured 52.4 % at each field's own limit. [The 10x page](objective-10x.md#the-instrument-and-the-grade) says why the two differ.
- **The spherical-only camera lens failed its nominal gate,** so it has no judged yield. [The camera page](camera-1in.md).
- **Run time.** The runs took 122 minutes (10x), 82 (camera, spherical) and 33 (scan lens) against a 150-minute cap,
  and 48 (LWIR) against a 180-minute cap.
- **One run each.** Each claim here rests on one reported run per brief; the 10x brief was launched twice, and this page
  reports the second launch (see [Limits](limits.md)).

## The demos

Each page has the lens's brief, how the brief compares with lenses on sale, the results, and what the result does
not show.

- [10x / NA 0.45 microscope objective, from a 60x seed](objective-10x.md)
- [16 mm f/2.8 camera lens, 1.1-inch sensor, spherical only (not judged)](camera-1in.md)
- [25 mm f/1.0 passive athermal LWIR lens](lwir.md)
- [Dual-band telecentric scan lens](scan-lens.md)

Shared by all four runs:

- [How the runs were set up, run and graded](how-it-ran.md): the task, the harness, and the judge
- [Limits and shortcomings](limits.md)
- [Tolerance tables](tolerance-tables.md)

## Check it yourself

This folder has the four briefs and the four delivered lens files:

| lens | brief | delivered lens | layout drawing |
|---|---|---|---|
| 10x / NA 0.45 objective | [brief-10x.md](brief-10x.md) | `result_10x.zmx` | `objective-10x-layout.png` |
| 16 mm camera, spherical, 1.1-inch (not judged) | [brief-camera-spherical.md](brief-camera-spherical.md) | `result_camera-spherical.zmx` | not included |
| dual-band scan lens | [brief-scan.md](brief-scan.md) | `result_scan.zmx` | `scan-lens-layout.png` |
| 25 mm f/1.0 LWIR lens | [brief-lwir.md](brief-lwir.md) | `result_lwir.zmx` | `lwir-layout.png` |

The 10x started from the 60x seed, `demos/seeds/seed_BEST_apo60x.zmx` (described in [demos/](../README.md)); the
other three started from no lens. Each lens file is the file the run promoted; for the three judged lenses its checksum equals the
file the judge loaded. Each brief is the text the agent received, with the edits listed at its top.

The judge results are the tables on the demo pages. The judges' merit files, the spec-check reports and the tool-call
transcripts are not included. A script that re-measures lens files (it does not read every figure on every page) is in
[demos/](../README.md).
