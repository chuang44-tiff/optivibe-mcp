---
name: design-tolerance-desensitize
description: Use when a lens meets its nominal spec with margin and the goal is an as-built spec - to find what is sensitive and make the lens less so. Works on any lens at rest, after form or glass work, or blended with optimize-loop in one session.
---

# Desensitize: the as-built finishing stage

Start from a lens at rest. The lens has a **nominal** spec it already beats and an **as-built** spec it must meet;
this skill spends the margin between them. If the brief gives no
as-built spec, ask for one or state the one you use. Judge on the as-built measure, never on the merit value.

**Required reviews.** Running them is required; what they say is advice. A checkpoint is a candidate going to a yield
read (a gauge pair or the closing Monte Carlo) and the lens after a large move (stop moved, element added or removed,
glass changed): `check_clearance`, `save_candidate(design_name=..., label=...)` with render on (`render=False` is only
for recording a judgment), then `design-vision-review` with its seq, giving the start lens's track, EFL and thickest
element in the design intent. Before each operand-targeted `optimize` (a row aimed at a named aberration), run
`design-aberration-review`. Delivery is `promote_best`, after both reviews on that lens. With no human present you are
the steer: act on each finding or decline it with a measured cost. A run hook's review hold is not a permission
denial: run the review it names, then go on.

**This stage is ordinary optimization.** optimize-loop's rules hold: compare only
at rest, check clearance, look at the layout. Length and thickness are costs, as nominal is: a lens made less sensitive
by growing longer or thicker is not a finished lens. The merit you inherit may hold neither (a wizard ceiling of
1000 mm bounds nothing), so read it (`dump_merit_function`) and, before you free a thickness or an air gap, add what
the form step would have held: a ceiling on each one you free (the brief's limit, else near its start value) and on the
track (about the start lens's, unless the brief gives room). State the ceilings you set.

**The as-built measure** is the brief's. The default: the share of builds that meet the as-built threshold at EVERY
field after what assembly can adjust. That is refocus always, plus ONE push (lateral decenter of one element or
cemented group) where the lens is centred at assembly, as a microscope objective is. The threshold is an RMS
wavefront: 0.0714 waves for a diffraction-limited lens, otherwise the brief's, or one you state. A trial whose push
sits at its travel limit counts as a failure.

**The tolerance analyst is optional.** Steps 1, 3, 5 and 7 dispatch the `optivibe:tolerance-analyst` agent. If it is not
installed, make those reads yourself as each step's *No analyst* line says; the rules and the keep decision do not
change.

1. **Fix the judge before you move anything.**
   - First, dispatch `optivibe:tolerance-analyst` with `brief-fit only` and the brief text (the start lens is loaded). Answer
     each warning it returns before the first lever round: fix the plan, or say why the warning does not apply. The
     analyst is advice only and is not exempt from the park: dispatch it only when the session is not parked.
     *No analyst:* check the brief against the start lens yourself. Read its nominal the way the brief's cap is
     defined, usually `get_operand` RWCE, wave 0, ring 6, at each stated field, and name the read. Then warn on each
     of these, quoting the brief line and the measured number (the thresholds are proposed, not measured):
     - R1: a nominal or headroom cap is at or below the worst-field nominal, or room (cap minus worst-field nominal)
       is under 15 % of the cap;
     - R2: the brief claims a margin ("far inside", "well inside", "plenty of margin") and R1 fires, or room is
       under 30 % of the cap;
     - R3: the brief bans or limits something because of a margin, and R1 or R2 fires;
     - R4: the lens is within about 5 % of a brief limit (track, thickness, working distance, edge).
     Answer each warning the same way.
   - Budget: the brief's, else the wizard preset for the lens type (microscope `{"vendor": "Generic", "grade":
     "HighPrecision", "element_decenter": 0.010, "element_tilt": 0.0167}`; camera `{"vendor": "Generic", "grade":
     "Precision", "element_decenter": 0.02, "element_tilt": 0.017}`). One push travel for the whole session, from the brief.
   - The judge merit reads the worst field and is separate from the merit you optimize on. Build it as one RWCE row
     at weight 0 for each field's point and its mirrored points (0,-h), (h,0), (-h,0) (one row for an on-axis
     field), then one MAXX row over them at weight 1 and target 0, and no other weighted rows, or the merit is not
     the worst field. Decenter and tilt break the symmetry, so the +y points alone read the yield high. Use the
     brief's judge, else build and save it. `pick_push` and `criterion="merit"` read the LOADED
     merit, so load the judge merit to measure and your working merit to optimize. The picker refuses the wizard's own
     merit (`merit_layout_mismatch`); that is expected.
   - When the as-built spec is contrast (MTF floors per field at one frequency, as for a camera), the closing and
     delivery Monte Carlo use `criterion="contrast", contrast={"frequency": ..., "floors": [one per field],
     "distortion_max_pct": ..., "focus_travel_mm": ...}` and no threshold. The tool builds that judge merit itself,
     and you build no RWCE merit for those reads. It takes `compensator="dls"` or the default paraxial focus only, so
     a push group is not measured on that route. Pick and screen on the RWCE judge as above.
   - Save the start lens as a candidate. It is the first parent: every keep in step 5 is judged against its parent,
     the last kept lens. Its as-built BEFORE is the brief's figure, else a Monte Carlo on the start lens with the
     same trials and criterion as the closing one (step 6), not the picker's reading, which is the best of three
     noisy reads.
2. **Pick the push first, as at assembly.** Skip this step for a refocus-only lens, or when the brief names the push
   group. Otherwise which element to push is your design decision. On the start lens, with the judge merit loaded:
   `tolerance(mode="pick_push", budget=..., cb_group={"decenter_mm": <travel>})`. It shortlists the three top
   decenter/tilt groups, runs a capped MC200 on each (up to 25 min in all) and returns the winner, a near-tie flag
   and a `judge_call`. A near tie means the picker cannot separate the groups at n = 200 (a gap of up to about 10 points can hide in
   that noise), not that they are equal: take the one ranked first, or judge both with `judge_call`. Use this group for every
   measurement in the session. Re-run the picker only at the end, if the top decenter hotspot has moved to another
   group.
3. **Find the hotspots.** Dispatch `optivibe:tolerance-analyst` with `baseline` (the candidate name, the brief text, budget,
   threshold and push group) and read its reply instead of the envelope. Its hotspots come from one `sensitivity` read,
   which resets the lens's review facts just as an inline one does. It reads `hotspots[]` only when `hotspots_withheld`
   is null, and gives you `rss_estimated_change` for the screen below. The ranking is refocus-only; how much of each row a push
   absorbs is unmeasured, so treat the ranking as the list to try and let the confirm decide.
   *No analyst:* call `tolerance(mode="sensitivity", criterion="wavefront", budget=...)` on the saved candidate, after
   any gauge read on that lens. Read `hotspots[]` only when `hotspots_withheld` is null: the top 3 to 5, each with its
   key, absolute `contribution` and variance `share`, and `rss_estimated_change`.
4. **One lever per round, chosen by cause.** Say the cause and the lever in one line.
   - **Steep surface, high angle of incidence** (the top row is a tilt or decenter of an element with a strong
     curve): an angle-of-incidence ceiling (`RAID`, first at about 0.8x the current value) on the surface the top row
     names. It is two rows in one `add_math_constraint` call: `RAID` with `relationship="derived"` at weight 0,
     then an `OPLT` with `refs=[<that row's label>]`, `relationship="le"` at your limit.
   - **Thicknesses and air gaps, inside their ceilings,** to win back the nominal a ceiling cost at the edge of the
     field. Keep the refocus gap and any gap the brief fixes as they are.
   - **Glass, only when the brief allows it:** a higher index at a similar Abbe number gives the same power with
     shallower curves. Make the change through `design-glass-matching`. Re-read colour after a keep. It must earn its keep at the confirm like any other lever.
   Do not set a radius by hand: pull it with a row and let the optimizer rebalance.
5. **The worst field decides.** A build passes only when EVERY field passes, so a change that lowers the sensitivity
   by spending the edge field's nominal can cost yield, however good the average looks; the paired worst-field gauge read decides, not the nominal alone.
   - **Screen cheaply.** After each lever, optimize to rest on the working merit, then read the nominal RMS wavefront
     at every field, `check_clearance` with your ceilings (`max_glass`, `max_air`), the track, and step 3 again (dispatch
     `optivibe:tolerance-analyst` with `hotspots only` for the RSS: one sensitivity read, no gauge; *no analyst:* step 3's
     sensitivity call yourself). The
     candidate is out before any yield read if a field's nominal is above the headroom cap (the brief's; else set and
     state your own before the first lever, well short of the nominal spec: the worst field's nominal is the margin
     the tolerances need) or a thickness, a gap or the track is over its ceiling: win it back inside the bounds or revert.
     A lever is worth a yield read when the RSS falls by more than a control optimize (no lever) moves it. The RSS does not decide a keep.
   - **Look before you pay for a yield read.** A candidate that goes to the confirm is a checkpoint: save it and run
     `design-vision-review` with its seq, giving the start lens's track, EFL and thickest element in the design intent.
     The review is advice and the readings decide, but answer each finding it records. If you act on one, screen
     again.
   - **Confirm with a paired gauge read** when the screened changes add up (or after about three rounds). Reload the
     lens first (the analyst has no load tool), then dispatch `optivibe:tolerance-analyst`: `baseline` for the parent, and
     `after <lever>` for the candidate with the parent's gauge id in the dispatch. You apply the keep rule below to its
     paired numbers. The call it makes for the parent (the last kept lens, reloaded from its candidate file) is
     `tolerance(mode="gauge", budget=..., threshold=<the as-built
     threshold>, compensator="dls_cb_group", cb_group={"group": <the step 2 group>, "decenter_mm": <travel>})`
     (a refocus-only lens: `compensator="dls"`, no `cb_group`). It
     returns the Monte Carlo key set plus `per_field` (each field's `yield`, `p90` and `n_trials`, and the
     `worst_field`; then `images`, the same for each field's -y and ±x mirror points, and `worst_image`); `yield` is
     the per-trial worst over every field and image, the judge's statistic. The analyst's reply gives
     `run_summary.gauge.id`. Then reload the candidate and dispatch `after <lever>` with that id. *No analyst:* make
     the parent call yourself, with `detail="summary"`, and note its `run_summary.gauge.id`; then reload the candidate
     and repeat the call, adding `baseline=` that id. The `paired` block gives candidate minus
     parent: `verdict` (`gain`, `loss` or `tie`, on the worst-field yield, else P90, else the mean), `d_yield`,
     `d_p90`, and per field `fields[].d_yield` and per mirror point `images[].d_yield`, each with an SE and `resolved`.
     A `pairing` of `independent` names its `reason` (for example `"fields"`, a different field table, or
     `"model_rev"`, a read from an older gauge): measure the parent again on the same fields and gauge.
   - **Read the parent once.** The server holds the last 16 gauge results, so several candidates pair against the same
     parent read. Measure the parent again only when `baseline` is refused as not held.
   - The gauge reads like the closing Monte Carlo, push included; the closing Monte Carlo is the judge. It may read
     above or below the judge (the net direction is not measured), and comparing a candidate against its parent
     cancels that only when the bias is the same for both, so compare it only candidate against parent, never with a
     Monte Carlo number or with the target.
     It is a first-order model, least accurate where sensitivities are small, which is a lens this skill has
     already desensitized: the closing Monte Carlo decides whether the cumulative gain held.
   - **Keep** when `paired.pairing` is `"paired"` and `d_yield.value - 2 * d_yield.se >= -0.003` (a loss beyond
     0.3 points is ruled out), and no field or mirror point has shown a loss: an entry of `fields[]` or `images[]`
     whose `d_yield.value + 2 * se` is below -0.003 lost (a low-power screen: a real field loss can go unflagged; the closing Monte Carlo, which reads the worst
     field, is the check). Otherwise reload the parent. Track the running total of the `d_yield` values you kept since the start
     lens. After two rounds in a row with no keep, reload the kept lens with the highest running total and take the
     next round from there. A lens that is not kept is **not confirmed**: you may keep screening from it, but report
     it as unconfirmed and do not make it the parent. Save every kept lens as a candidate.
   - **Deliver** from the top 2 or 3 kept lenses by running total. The running total is a screen, biased upward by
     selection: never report it as the gain. Re-read each with `tolerance(mode="monte_carlo", ..., seed=<one seed,
     the same for each>, trials=500, threshold=<the as-built threshold>)` with the judge merit loaded (same
     compensator as step 6), and deliver the best read. With one kept lens,
     skip the re-read.
6. **Closing Monte Carlo.** Run it unless the brief says an outside judge measures the delivered lens; then report
   AFTER as `not measured` and name that judge. When you stop starting rounds: release the engine, reload the lens
   you deliver, load the judge merit and run `tolerance(mode="monte_carlo", compensator="dls_cb_group",
   cb_group={"group": <the step 2 group>, "decenter_mm": <travel>}, criterion="merit", budget=..., trials=1000,
   threshold=<the as-built threshold>, full=true)`; for a refocus-only lens use `compensator="dls"` and no `cb_group`
   (the default paraxial focus differs from the gauge's). Take the yield and its P90 interval from the `yield` block,
   and check it by counting the trials at or under the threshold and not at the push limit. It is AFTER. Use a different `seed` from the delivery re-read, so AFTER carries no selection bias. At 1000
   trials the yield SE is about 1 to 1.6 points. An AFTER within 2 SE of the target, or a gain over BEFORE within 2 SE of AFTER minus BEFORE (SE = sqrt(SE_a^2 + SE_b^2),
   independent runs), is unresolved: report the interval or rerun at `trials=2000`.
   - A Monte Carlo call stops at its time cap (10 s per trial plus 60 s; 30 s plus 300 s with `criterion="contrast"`; or `cap_s`) and is then refused as capped,
     with no statistics, so keep that much time for it. If a call fails or returns fewer trials than asked, rerun
     it; do not count a partial run.
7. **Find the hotspots again after every keep** (the analyst's `after <lever>` reply carries them; *no analyst:* step
   3's sensitivity call on the kept lens, after its gauge read). Desensitizing one element often moves the sensitivity to its
   neighbour. Join the new list to the old by `key` only when `run_summary.topology_digest` is unchanged.
8. **Measure time; do not estimate it.** Note the wall time of every tolerancing call and plan the next round from
   those times and the clock time used, not from a count of calls. Stop when the as-built target is met (AFTER above it by
   more than 2 SE), when every hotspot's levers have been tried, or when the brief's time is spent (less step 6's);
   then report AFTER with its interval. Until then take the next hotspot or the next lever.
9. **Report.** The start lens and the final lens side by side: the push group, the yield with its exact 95 % interval (`yield_interval`)
   (or SE), the P90 with its trial count and its interval from the closing `yield` block, the SE of AFTER minus BEFORE,
   the nominal at every field, the track and the thickest element, each with the trials it rests on. Then each round:
   hotspot, cause, lever, the nominal at every field, the track, the paired gauge readings (the worst field and its
   `d_yield`, `d_p90` with their SEs, and any field that lost), the reviews run (kind and candidate seq) and
   decision (kept, rejected, screened out, not confirmed). Name the hotspots left untried.

If a glass-clock stop block arrives here, it is the glass step's budget: this skill runs with
`OPTIVIBE_GLASS_CLOCK_MODE=off`. Say so to the user and ask them to set it; do not work around the hook.
