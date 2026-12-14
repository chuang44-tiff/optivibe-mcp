# Design brief template

A brief tells the agent WHAT to design and how it will be judged. HOW to design lives in the skills, hooks and tools,
so keep the brief to the task. Fill the `{slots}` and delete the guidance lines (the ones in *italics*).
Filled examples from the published demos are at the end.

---

# Design brief — {one line: from what lens to what lens, and the one property that matters most}

{Two or three sentences: what makes this task hard and what "done" means. What the system is for goes in the next
section.}

*Say what is yours to decide (order of work, glass, where to spend margin) instead of prescribing steps. The skills
carry the method.*

## System purpose

*Say what the system is for and where the lens sits in it. The agent optimizes what the brief states: given only
numbers, it tends to start from a general-purpose form, often a triplet-like one, even where a doublet or a form
built for the job (a scan lens with the stop outside it, say) would do better.*

- **Application:** {what the system does, e.g. the imaging lens of a spectrometer, a laser scan lens, a microscope
  objective}
- **Before and after:** {what feeds the lens and what it feeds: a slit, a grating, a fibre, a scan mirror, a sensor,
  another lens group}
- **Stop or pupil:** {where it is and who owns it, e.g. "the stop is at the grating, 30 mm before the first surface",
  "the entrance pupil is on the scan mirror", "the stop is inside the lens, your choice"}
- **Conjugates:** {object and image at infinity or at a finite distance, with the distances; telecentric on which
  side, if required}
- **Priority:** {what wins when targets trade: fewest elements, cost, or performance; e.g. "the fewest elements that
  meet every target"}

## Starting point

*Give a seed, or say there is none. Keep one of the two paragraphs below.*

**From a seed (load this first).** Load this design with `load_design`:

    {path to the seed .zmx}

{One line on what the seed is.} Read back what it actually is (prescription, first-order values, field, waveband,
element count) and report it as your BEFORE state. If the load fails, say so and stop; do not build a replacement
from scratch.

**No seed.** There is no starting design. Choose the starting form from the system purpose above, state the form and
why in one line, build it, and report it as your BEFORE state.

## Targets (the lens you deliver must meet every one)

*Every target is a number with a tolerance and says how it is measured. A target without a number is a wish, and the
agent will treat it as "report only". Name every dimension you care about, including length: a dimension the brief
leaves open, the agent may grow.*

- {First-order: focal length / magnification, +/- tolerance}
- {Aperture: NA or f-number, +/- tolerance, how measured}
- {Field: type and the field points, in the units the agent must set}
- {Image quality: see the Performance spec below}
- {Working distance / back focus: the limit and WHERE it is measured, e.g. at the rim of the last surface, not only
  the vertex}
- {Packaging: total track <= {N} mm, element count limit, glass centre and edge thickness, air-gap floor}
- {Form: spherical only / aspheres allowed; glass policy (catalogs, transmission, cemented joins allowed or not)}

## Performance spec

*Write image quality as a spec sheet: one figure for the lens as designed, one for the lens as built, and how hard to
push. A brief that gives only a limit, such as the diffraction limit, lets the agent stop as soon as the lens passes
it.*

- **Metric:** {polychromatic Strehl ratio | polychromatic RMS wavefront error (waves)}, at {the field points}, measured
  {how; "measure every field yourself and name the tool for each value"}. *RMS wavefront suits objectives; Strehl
  ratio suits most other lenses.*
- **Nominal (the lens you design):** {>= S | <= W} at EVERY field point
- **As built (the produced lens):** {>= S | <= W} at each field in at least {Y} of builds, under {the tolerance budget
  and compensators}. *Set the nominal figure inside this one, so the lens has room to lose to manufacturing.*
- **Design effort:** {quick | standard | thorough}, as in the table below
- **How to push:** {e.g. keep only changes that do not make the lens more sensitive; do not trade a stated limit for
  performance; do not move the stop unless allowed}
- **Reviews outrank the stretch:** act on a review finding about the lens's form or proportions (too long, a long
  empty air space, a slab or a wafer element) and on a "hard to tolerance: yes". Decline one only when you have
  measured that the fix would miss the nominal spec itself; missing the effort's stretch target is not a reason. State
  that measurement beside the finding.

| effort | aim past the nominal figure | rounds in a row with no gain before you may stop | share of the time budget used before such a stop |
|---|---|---|---|
| quick | 0 % | 1 | no minimum |
| standard | 10 % | 2 | 50 % |
| thorough | 25 % | 3 | 80 % |

*Quick suits a search across many candidate forms; thorough suits the final lens for a build. The "Second goal"
section below carries the as-built detail: gate, score, rule, instruments and grade.*

## {Second goal, if any: as built, thermal, ...}

*If the task has a score beyond the nominal targets, say which is the GATE and which is the SCORE, name the agent's
in-loop instruments, and state the grade that will be applied after delivery, so the agent does not mistake its own
estimate for the grade.*

- **Gate:** {the nominal targets above; a lens that misses any of them fails}
- **Score:** {e.g. share of builds within the image-quality limit}
- **Rule:** {e.g. assembly with refocus plus one push of up to 0.05 mm; the tolerance budget, exactly}
- **Your instruments:** {which tool modes the agent uses in the loop}
- **Your grade:** {what is run after delivery, on what, with how many trials; "your readings estimate it"}

## Time and autonomy

**Time: cap {N} minutes.** {How the clock is shown.} At about {N - 10} minutes stop starting new work; measure the
lens you deliver, save and report.

**Decide and proceed.** If several paths are defensible, choose one, state the choice in one line, and continue. Do
not stop to ask: nobody is watching this run, and a question ends it with nothing delivered.

## Optimizer choice for this run

{Local only, or which global searches are allowed.}

## Working rules

- **Never report a number you did not measure in this session.** Name the tool that produced each number; write
  `not measured` where you have none.
- **A clean tool call is not proof of success.** Trust the read-back value and the optimizer verdict.
- **If a measured quantity gets worse, say so.**
- Check geometry with `check_clearance` before you count a gain.

## What to report at the end

1. **FINAL PRESCRIPTION**: the output of a final `describe_surfaces` call.
2. **MEASURED RESULTS**: each target, BEFORE and AFTER, the tool, PASS / FAIL / `not measured`.
3. {One section per extra goal: e.g. AS BUILT, with the readings and the tool that produced each.}
4. **WHAT LIMITS THE LENS**: what you found, the evidence, what you changed, what you would try next, where the
   evidence was weak.
5. **ROUNDS**: each round: what limited the lens, what you changed, the readings, the decision.
6. **TIME**: the wall time of the whole session.

## Saving the result (required)

Save the design you report on and PROMOTE it (`save_candidate` then `promote_best`), so there is exactly one keeper
on disk, named after the design. State the file. If a gate refuses the promotion, report the refusal verbatim.

## No human is available during this run

Where a skill says it pauses for the human, treat what it returns as advice, decide yourself, and carry on.

---

## Why each part is there (measured on our own runs)

| part | what went wrong without it |
|---|---|
| every dimension named with a number, length included | with track only "reported", an agent grew a 10x objective to 146.5 mm (a reference design is 76 mm) and told its layout reviewer length was unlimited |
| where a distance is measured | a lens met working distance at the vertex (5.30 mm) and missed it at the rim of the last surface (4.80 mm) |
| gate vs score, instruments vs grade | an agent's own small yield estimate and the post-delivery judge use different instruments; without saying so the two get compared as equals |
| decide and proceed | a question in an unattended run ends it with nothing delivered |
| never report an unmeasured number | reports otherwise quote earlier states as final |

## Filled examples

Each is a real brief from a published demo, with its result beside it. They also show how the stage skills blend
into one task or another:

| task | brief |
|---|---|
| form: rework a 60x apochromat into a 10x long-working-distance objective | `demos/walk-in-10x/brief.md` |
| glass substitution: finish a built form by changing glass | `demos/glass-picking/10x/brief-glass-ab.md`, `demos/glass-picking/20x/brief-glass-ab.md` |
| tolerancing optimization: raise as-built yield with refocus plus one push | `demos/tolerance-desensitize/10x/brief.md` |
