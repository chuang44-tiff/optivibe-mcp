---
name: design-athermal
description: Use when the brief gives an operating temperature range or the user asks the lens to hold over temperature - to keep its performance across that range, passively or with a refocus mechanism; usually on a lens whose form and glass are settled.
---

# Athermal: hold a lens over temperature

> **NOT EXPERT VERIFIED.** No thermal or opto-mechanical engineer has reviewed this skill or the `thermal` tool. The checks behind it test internal consistency only: OpticStudio's own thermal model against an engine-free hand calculation, and the restore proofs. **Put this line in every report from this skill:** "Thermal results are not expert verified; have a thermal or mechanical engineer review them before relying on them for hardware."

Start from a lens at rest whose form and glass are settled. `thermal(mode='analyze')` is the judge: it reads the lens over the range on a copy and leaves the design as found. Never judge on a merit value or on focus shift alone.

## Your rules (fill these in; the defaults hold when a slot is empty)
- **Range:** the brief's. Default -20..60 C, a common commercial range, not a standard.
- **Housing:** the user's. Default aluminium, `housing_tce=23.6` (unit 1e-6/K; never 23.6e-6). For comparison: carbon or 400-series steel is about 12, 303/304 stainless about 17, Invar about 1.2. A polymer housing or spacer (acetal about 122; PTFE about 160, usually a spacer) creeps, and its value depends on the grade.
- **Mechanism:** passive (nothing moves) unless the brief allows a focus mechanism.
- **Threshold:** the brief's worst RMS wavefront over temperature and field. Default: the as-built threshold the tolerance work will use, stated.
- **Glass policy:** the catalogs allowed (and any material to avoid: toxic, soft or hygroscopic).

## The model you are reading (state it in the report)
Every air gap takes the housing TCE and is held at its RIM (the semi-diameter), not the vertex. The model puts the detector on the same housing. A separately mounted detector, or a compensating (re-entrant) mount, goes in `tce_override` on that gap as an effective TCE = required displacement per K / that gap's rim length. A value worked out for another length does not transfer. A near-athermal lens built by balancing large terms can depend on this model: check it with an independent estimate and have a mechanical engineer say how each element is held.

## Steps
1. **Recipe.** Fix the range, the housing and the steps (`steps=3` while you try levers, `steps=5` for the final read). Every comparison holds them fixed. Save the start lens; it is the first parent.
2. **First read.** `analyze`. A verdict needs `ok:true`; any refusal or `thermal_incomplete` gives none, so report it and stop. Copy `housing.statement`.
   - If `nominal_check.ok` is false, judge against the table's own nominal row.
   - A glass in `glass_td_missing` moves by the air index only; never rank it as stable.
   - If done already holds, stop and say so. Otherwise name the cause: the sign of `focus_shift` at each end and the gap to the threshold.
3. **Housing sweep.** `analyze` at two other housing values (rigid 0, and a steel). `focus_shift` is a straight line in the TCE, and its sign flips where the TCE passes the lens's athermal value. Report the housing that would cancel it as a recommendation; it is the user's to accept. The cancelling TCE may be no real material (in one test lens it was about -340e-6/K); then say so and point to a compensating mount (`tce_override`, step 'The model').
4. **If a mechanism is allowed: refocus.** `analyze` with `refocus='best_rms'` (and `'paraxial'`) gives the refocused worst RMS and `travel_mm`, the stroke the mechanism needs, in lens units. `best_rms` minimises the field-weighted MEAN, not the worst field; read both. To design for the mechanism, `thermal(mode='optimize', refocus='per_temperature')`: the planes exist only in `focus_table`. Refocus removes defocus only, never the glass-driven aberration change.
5. **Passive: the glass and the power split.** A thin lens's power changes by `gamma = dn/dT/(n-1) - TCE`, and the shift cancels when the power-weighted gamma is near minus the housing TCE. That holds for thin lenses in contact; for spaced elements, weight each element by (y_i/y_1)^2 phi_i gamma_i, as for axial colour. The culprit element is the one with the largest |(y/y1)^2 phi gamma|. When two glasses cannot be both achromatic and athermal, use three. Rank by gamma, not by Schott's "athermal glass" figure G = alpha(n-1) + dn/dT, which is a path-length figure.
   - Rank glasses with `find_glasses(sort="gamma", thermal_wavelength=<band centre>)`, in um (the default is the d line, wrong for infrared). For infrared, also set `min_transmission` with `transmission_wavelength`.
   - A thin-lens athermal-achromat solve gives a target power split. It is a guide: spacing moves it.
   - **Swapping glass into a finished form is not enough.** The nominal optimiser pulls the lens back to its old power split. HOLD the split in the merit: pin one element's focal length (an `EFLY` row on that element) as a knob, step it on the measured `focus_shift`, and keep the nominal merit untouched.
   - Trial and judge swaps as design-glass-matching does: re-rested arms against a control rested the same way, with colour and the nominal spec re-read at every field.
6. **Thermal optimise (`thermal(mode='optimize')`).** It optimises over the range in one call and restores the lens with a proof (`restored: true`; anything else: read `error_family` and `recovery`, and stop).
   - Pass the whole nominal spec as `rows` at config 1: EFFL, track (TOTR), distortion, CT floors, AND image-quality rows at EVERY field. The spanning merit gives the nominal away otherwise.
   - Use `steps=2`. A grid point at the nominal is left out (configuration 1 already holds it; the return's `grid_note` says so). It carries radius, thickness and Even Asphere term variables (clear any other kind first; it refuses them). Without `optimize={...}` a call is optimize's default, 10 cycles and 1 pass; pass `optimize={"cycles": N, "max_passes": M}` (passes cap 10) for a longer rest per call.
   - Rest it by `merit_after`: stop when two consecutive calls change it by under 0.5 %. With `per_temperature`, `merit_before` is re-measured every call.
   - Keep the lens with `save_candidate`, never a trail file. Then `check_clearance` and `analyze`.
7. **Judge.** Compare child, parent and an equally rested control under the recipe. A change counts only when it beats both by more than the control moved, with no field worse and the nominal spec held.
   If not done, end with one of these:
   - **improved but target unmet**;
   - **no confirmed improvement**;
   - **budget exhausted with levers untried**.
   Each names every lever tried and not tried.
8. **Final read** at `steps=5`. The table is sampled: say so, and report an interior temperature worse than the ends. Some materials' dn/dT is non-linear in temperature (germanium), so a wide range can leave a quadratic residual: the worst may sit inside the range or at one end only.
9. **Report.**
   - The recipe and the model: range, steps, `housing.statement`, overrides, and passive or the mechanism.
   - The start and final tables side by side.
   - The nominal spec at every field, each lever with its reading, and the housing recommendation.
   - With refocus, the travel.
   - Every thermal number is copied from a `thermal` return. Hand the final lens and the recipe to the tolerance work (`design-tolerance-desensitize`).

`trial_glass_swaps` and `substitute_glass` may ask the user first. If a call is denied, report what you would trial and stop.
