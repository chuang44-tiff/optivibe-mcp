# Demo: one unattended agent per lens, from brief to judged as-built yield

**Six briefs, six reported runs, no human during the run (the 10x brief was launched twice; the first launch ended
with no lens promoted, see [Limits](limits.md)). Five of the six started from no seed lens, and every run used local optimization
only. In each run one designing agent worked inside the harness: its
reviewer subagents, skills, hooks and typed tools. Five lenses passed their nominal targets (by the agents' reads, with
the main ones re-read by the judge) and were judged; the sixth missed and was not.** An independent Monte Carlo judge
then built each judged lens many times in simulation.

Two labels say who measured a number. "Re-read by the judge" means the judge measured it on a fresh load of the
delivered file (its checksum equals the promoted file's in all five judged runs). "The run's own reading" means the
agent measured it during the run and nobody re-read it.

The camera and scan-lens briefs come from a written lens-design challenge: a set of target sheets with a tolerance table
for each lens. "The challenge's tolerance rules" means that table as the brief states it. For the camera lenses this
page calls the challenge's table the **higher-precision camera-grade table**: it is tight for a camera, so every judged
camera lens was also graded, after its run, on a looser **camera-grade table** (radius ±0.20 %, centre thickness
±50 µm, air spacing ±30 µm, group decenter ±25 µm, group tilt ±3′, index ±0.0005, detector tilt ±3′). The 1.1-inch
camera agent designed to the higher-precision table and never saw the camera-grade one; the 2/3-inch agent's brief
named the camera-grade table. The camera-grade result is each camera's headline below.

**A yield is relative to its tolerance table.** The same lens passes more builds on a tighter table and fewer on a
looser one; for a lens with nominal margin, tight enough tolerances make nearly every build pass. So each yield below is read with its table, and
yields on different tables are not compared. Every table is listed on the [tolerance tables](tolerance-tables.md) page.

| lens | judged yield | what was judged | target in the brief |
|---|---|---|---|
| [10x / NA 0.45 microscope objective](objective-10x.md) | **52.4 %** (1048 of 2000 builds) | 2000 builds; refocus plus one lateral push of up to 0.05 mm; each field against its own as-built wavefront limit | 80 % |
| [16 mm f/2.8 camera lens, one asphere allowed (1.1-inch sensor, the challenge)](camera-1in.md) | **60.1 %** (601 of 1000; 95 % interval 57.0 to 63.1 %) | the camera-grade table; 1000 builds after a 200-build screen; normal draws, sigma = bound / 3; one axial focus adjustment within ±0.10 mm. On the higher-precision camera-grade table it designed to: 97.2 % (972 of 1000) | 80 % |
| [16 mm f/2.8 camera lens, spherical only, 2/3-inch sensor (our smaller-format variant)](camera-23in.md) | **83.9 %** (839 of 1000; 95 % interval 81.5 to 86.0 %) | the camera-grade table, as for the 1.1-inch lens. On the higher-precision camera-grade table: 98.7 % (987 of 1000) | 80 % |
| [dual-band telecentric scan lens](scan-lens.md) | **100 %** (1000 of 1000; 95 % interval 99.6 to 100 %) | the challenge's tolerance rules; 1000 builds after a 200-build screen; normal draws, sigma = bound / 3; one axial target adjustment within ±0.15 mm | 80 % |
| [25 mm f/1.0 LWIR thermal lens, passive athermal, −40 to +80 °C](lwir.md) | **88.9 %** (889 of 1000; 95 % interval 86.8 to 90.7 %) | an infrared table we set (the camera-grade values with index ±0.0010); 1000 builds after a 200-build screen; one axial focus adjustment within ±0.10 mm; graded at 20 °C | 75 % |
| [16 mm f/2.8 camera lens, spherical only (1.1-inch sensor)](camera-1in.md#spherical-only-not-judged) | not judged | missed four of five 60 lp/mm contrast targets nominally | 80 % |

What to read from the table:

- **The 1.1-inch camera lens beat its brief's 80 % target on the table the brief named** (the higher-precision
  camera-grade table, 97.2 %) **and missed it on the looser camera-grade table** (60.1 %), which the agent never saw and
  which this page uses as its headline. The two grades also differ in judge rule. [The 1.1-inch camera page](camera-1in.md) gives both grades.
- **On a 2/3-inch sensor, the spherical camera lens met its target on the camera-grade table** (83.9 %), with the same
  per-field contrast targets on a smaller image circle. Of its 161 failed builds, 128 reached the ±0.10 mm focus
  limit and 33 failed with focus inside it. [The 2/3-inch camera page](camera-23in.md) gives both grades.
- **The LWIR lens met every nominal and thermal target and its yield target** (88.9 % against 75 %). With focus fixed at
  20 °C, the model passed all five temperature checks; the agent chose its materials (chalcogenide, ZnSe and germanium)
  to offset the thermal focus shift and used the thermal tool only to measure. The thermal numbers are the run's own,
  on extrapolated material data, and the 88.9 % is graded at 20 °C only. [The LWIR page](lwir.md).
- **The 10x missed its yield target.** The agent's own yield instrument read 6.7 % at one threshold for all fields
  where the judge measured 52.4 % at each field's own limit. [The 10x page](objective-10x.md#the-instrument-and-the-grade) says why the two differ.
- **The spherical-only camera lens failed its nominal gate,** so it has no judged yield. The camera brief that allows
  one asphere gave a lens that passed and was judged. That is one run each: a hint, not an effect (see [Limits](limits.md)).
- **Run time.** The runs took 122 minutes (10x), 93 (camera, one asphere), 82 (camera, spherical), 63 (camera,
  2/3-inch) and 33 (scan lens) against a 150-minute cap, and 48 (LWIR) against a 180-minute cap.
- **One run each.** Each claim here rests on one reported run per brief; the 10x brief was launched twice, and this page
  reports the second launch (see [Limits](limits.md)).

## The demos

Each page has the lens's brief, how the brief compares with lenses on sale, the results, and what the result does
not show.

- [10x / NA 0.45 microscope objective, from a 60x seed](objective-10x.md)
- [16 mm f/2.8 camera lens, 1.1-inch sensor: one asphere allowed, and spherical only](camera-1in.md)
- [16 mm f/2.8 camera lens, 2/3-inch sensor, spherical only](camera-23in.md)
- [25 mm f/1.0 passive athermal LWIR lens](lwir.md)
- [Dual-band telecentric scan lens](scan-lens.md)

Shared by all six runs:

- [How the runs were set up, run and graded](how-it-ran.md): the task, the harness, and the judge
- [Limits and shortcomings](limits.md)
- [Tolerance tables](tolerance-tables.md)

## Check it yourself

This folder has the six briefs and the six delivered lens files:

| lens | brief | delivered lens | layout drawing |
|---|---|---|---|
| 10x / NA 0.45 objective | [brief-10x.md](brief-10x.md) | `result_10x.zmx` | `objective-10x-layout.png` |
| 16 mm camera, one asphere, 1.1-inch | [brief-camera-asphere.md](brief-camera-asphere.md) | `result_camera-asphere.zmx` | `camera-asphere-layout.png` |
| 16 mm camera, spherical, 1.1-inch (not judged) | [brief-camera-spherical.md](brief-camera-spherical.md) | `result_camera-spherical.zmx` | not included |
| 16 mm camera, spherical, 2/3-inch | [brief-camera-23in.md](brief-camera-23in.md) | `result_camera-23in.zmx` | `camera-23in-spherical-layout.png` |
| dual-band scan lens | [brief-scan.md](brief-scan.md) | `result_scan.zmx` | `scan-lens-layout.png` |
| 25 mm f/1.0 LWIR lens | [brief-lwir.md](brief-lwir.md) | `result_lwir.zmx` | `lwir-layout.png` |

The 10x started from the 60x seed, `demos/seeds/seed_BEST_apo60x.zmx` (described in [demos/](../README.md)); the
other five started from no lens. Each lens file is the file the run promoted; for the five judged lenses its checksum equals the
file the judge loaded. Each brief is the text the agent received, with the edits listed at its top.

The judge results are the tables on the demo pages. The judges' merit files, the spec-check reports and the tool-call
transcripts are not included. A script that re-measures lens files (it does not read every figure on every page) is in
[demos/](../README.md).
