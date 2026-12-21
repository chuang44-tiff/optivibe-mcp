# Demos: what is here, and how to check it

Each demo folder has a page (`README.md`), the brief the agent was given, and the lens file the run
produced; the stage log the agent wrote is included where the run wrote one (the table says where
not). This folder also has the starting
lens and the script that measures a lens file the way the pages do. The opus-chains-0-2-6 demo is a results page only: its briefs and lens files are not included.

| Demo | Brief | Stage log | Starting lens | Result |
|---|---|---|---|---|
| [walk-in-10x](walk-in-10x/README.md) | [brief.md](walk-in-10x/brief.md) | [stage-log.md](walk-in-10x/stage-log.md) | 60× seed | `walk-in-10x/result_walk-in-10x.zmx` |
| [vision-ab](vision-ab/README.md) | [brief-vision.md](vision-ab/brief-vision.md), [brief-numbers-only.md](vision-ab/brief-numbers-only.md) | none was written | 60× seed | `vision-ab/result_lens-a.zmx` to `result_lens-f.zmx` |
| [glass-picking](glass-picking/README.md), 10× | [brief-glass-ab.md](glass-picking/10x/brief-glass-ab.md) | not included | `glass-picking/10x/result_10x-form-step.zmx` | `glass-picking/10x/result_10x-agent-run1.zmx`, `result_10x-agent-run2.zmx`, `result_10x-agent-run3.zmx`; Hammer: `result_10x-hammer.zmx` |
| [glass-picking](glass-picking/README.md), 20× | [brief-glass-ab.md](glass-picking/20x/brief-glass-ab.md) | not included | `glass-picking/20x/result_20x-start.zmx` | `glass-picking/20x/result_20x-agent-run1.zmx`, `result_20x-agent-run2.zmx`; Hammer: `result_20x-hammer.zmx` |
| [tolerance-desensitize](tolerance-desensitize/README.md), 10× | [brief.md](tolerance-desensitize/10x/brief.md) | not included | `tolerance-desensitize/10x/result_10x-start.zmx` | `tolerance-desensitize/10x/result_10x-agent-run1.zmx`, `result_10x-agent-run2.zmx`, `result_10x-agent-run3.zmx`, `result_10x-agent-run4.zmx`; judge merit: `judge_worstfield.MF` |
| [demo-0-2-8](demo-0-2-8/README.md), four lenses, three judged as built | [brief-10x.md](demo-0-2-8/brief-10x.md), [brief-camera-spherical.md](demo-0-2-8/brief-camera-spherical.md), [brief-scan.md](demo-0-2-8/brief-scan.md), [brief-lwir.md](demo-0-2-8/brief-lwir.md) | not included | 60× seed (10×); none (the other three) | `demo-0-2-8/result_10x.zmx`, `result_camera-spherical.zmx`, `result_scan.zmx`, `result_lwir.zmx` |
| [demo-0-2-9](demo-0-2-9/swir.md), 25 mm f/2.8 SWIR lens, judged as built | [brief-swir.md](demo-0-2-9/brief-swir.md) | not included | none | `demo-0-2-9/result_swir.zmx` |
| [demo-0-2-9](demo-0-2-9/mv25-optimax.md), 25 mm f/2.8 machine-vision lens, one shop's glass list, judged as built | [brief-mv25-optimax.md](demo-0-2-9/brief-mv25-optimax.md) | not included | none | `demo-0-2-9/result_mv25-optimax.zmx` |
| [demo-0-2-9](demo-0-2-9/qwen-mv25.md), the same lens task on a smaller local model, judged as built | [brief-qwen-mv25.md](demo-0-2-9/brief-qwen-mv25.md) | not included | none | `demo-0-2-9/result_qwen-mv25.zmx` |
| [opus-chains-0-2-6](opus-chains-0-2-6/README.md), 10× and 266 nm | not included | not included | 60× seed (chain 1); the chain 1 form lens (chain 2) | not included: this demo is the results page only |

The 60× seed is `seeds/seed_BEST_apo60x.zmx`.

To write a brief of your own, start from [BRIEF-TEMPLATE.md](BRIEF-TEMPLATE.md): the parts a brief needs, why each
is there, and these demos' briefs as filled examples.

## The briefs

Each brief is the text the agent received, with one difference: the line that named the lens file
reads `{SEED}` here. In each run it was the full path of that run's own copy of the starting lens.
The tolerance-desensitize, demo-0-2-8 and demo-0-2-9 briefs have further edits, which each lists at its top.

## The stage logs

Each stage log is the file the agent wrote during its run, unedited. Its figures are the agent's own
readings at the time. Where a log and a page differ, the page's figure is the later re-measure:

- The logs name review replies and candidate files from the run folders. Those are not included; the
  result files here are the ones the pages describe.

## The starting lenses

- **`seeds/seed_BEST_apo60x.zmx`** is a 60× / NA 0.90 dry apochromat with 14 elements. It is derived
  from US 7,982,961 B2, Example 1, and was re-optimized with OptiVibe.

It is not an OpticStudio sample. The file name is the one the runs used.

## Measuring a lens file

`measure_design.py` loads a lens file fresh and prints the quantities the pages report. It needs the
two packages installed and a ZOS-API licence, and it opens one OpticStudio session.

```bash
python demos/measure_design.py demos/walk-in-10x/result_walk-in-10x.zmx
```

It works on a copy, so the file you name is not changed. The top of the script lists every quantity
and the operand or tool it comes from.

Run on the result files here, with the 0.1.14 packages, it gives these figures from the pages:

- **walk-in-10x:** Strehl 0.990 / 0.964 / 0.960 / 0.935, RMS wavefront 0.017 / 0.039 / 0.040 / 0.043
  waves, focal length 20.001 mm, working distance 5.87 mm on axis and 5.05 mm at the rim, field
  curvature 2.2 µm, total track 85.7 mm, no clearance violations.
- **vision-ab:** total track 79.9 / 70.0 / 100.0 mm for lenses A, B and D and 221.3 / 140.3 / 185.0 mm
  for C, E and F; focal lengths 20.00 to 20.02 mm; no clearance violations on any of the six.

## What is not here

- **The script does not read every figure on every page.** It does not compute the per-wavelength on-axis
  Strehl and the thickness-to-diameter figures on the vision A/B page.
- **Tool-call transcripts.** The stage logs are the agent's own summaries.
- **A repeat will not give the same lens.** Running a brief again gives a different result; the
  pages say how many runs each claim rests on.
