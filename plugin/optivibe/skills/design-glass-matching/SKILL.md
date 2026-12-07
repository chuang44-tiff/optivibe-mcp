---
name: design-glass-matching
description: Use as the finishing step on a lens whose form is built and whose performance the optimizer has closed, when secondary colour (axial or lateral) or field curvature (Petzval) is what remains.
---

# Glass matching: the finishing step

Build the form and correct the third-order aberrations with optimize-loop first. Glass comes last, on a lens at rest
by optimize-loop's test (two calls of 50+ cycles each gain under ~0.5 % of the merit; a short call that reads `stable`
is not rest): a swap measured on a lens still moving tells you nothing. Glass is judged on the merit the form was
finished on: add, remove or re-weight no row here, since a changed merit starts a new form step. The goal is
performance, polychromatic RWCE at every field against a control given the same optimization; colour terms only point.

1. **Find the reason, then the lever.** At every stated field read the polychromatic RWCE (`get_operand`, ring 6,
   wave 0) and each single wave at the image plane (`analyze_wavefront` at that field, its `at_image_plane` rows).
   Name what the pattern shows: poly well above every single wave is primary colour, the lever is Abbe number; one
   band end far worse than the other is secondary colour, the lever is partial dispersion; every wave about as poor
   as poly is monochromatic, the lever is index at similar dispersion (Petzval when it is field sag with no colour
   spread). Several can hold at once (the 10x seed shows both colour patterns): say which fields show which. This
   names a property, not an element; the element comes from the screen. `explain_glass_swaps` shares locate carriers
   and never rank them (on 10x the largest share, S15, was never the lever).
2. **Screen every slot once, then go deep.** On the rested lens, one set per slot (each member of every cemented
   group, every single), four sets a call at the default budget, with `drop=false` so no arm is cut behind its control.
   Save the lens first, then dispatch `optivibe:glass-trial-runner` (by type) with that candidate's seq and `artifact_sha256` (its hand-back reports both), the sets you chose, the exact
   `trial_glass_swaps` options (`term` is required; `pair`, `drop`, `require_free_stop`, `time_budget_s`,
   `design_name` as you use them) and the minutes left: it guesses none of these, and it returns every arm beside its
   control and decides nothing. With no `Agent` tool, read the agent file and call `trial_glass_swaps` yourself.
   Each call returns `coverage` (slots at rest k of N, open, untried) and `open_arms` (every arm not measured, with the
   action that closes it): report that count, and every open or untried slot as still open. `coverage` resets on any
   non-glass change to the lens and does not see vignetting; it informs, it does not judge. The one-swap screen is what found the 10x lever: S1 −26.9 %, S2 −13.4 % with
   Hammer's glasses, the other measured singles −2.3 % or worse. Then go deep where a slot moved.
3. **Pick candidates by the lever.** Dispatch `optivibe:glass-search` (`subagent_type: optivibe:glass-search`) with the slot lines it
   expects: the reason and lever from step 1, any glass filter the brief or user sets (`catalog`, `status`,
   `max_relative_cost`, `max_climate`, `max_stain`, `min_transmission` with `transmission_wavelength`), and per slot the surface, the current glass and its nd, vd and anomaly. A slot
   it returns `partial` is still open; a reply with no receipt, or a malformed one, is dispatched once more, then
   search inline and say so. An optical value that decides a keep is read again with `lookup_glass` or the trial; a
   disclosure value that decides whether a glass is allowed (status, relative cost, climate, stain, acid, expansion
   `tce`, transmission) with one narrow `find_glasses` query (`catalog`, a tight nd and vd window, `transmission_wavelength`
   for transmission). Print the disclosure columns beside each kept glass, unknown as unknown, and filter on them only
   when the brief or user asks. With no `Agent` tool, read the agent file and run its queries yourself.
4. **Trial and judge at rest.** `glass-trial-runner` (step 2's dispatch) runs `trial_glass_swaps`, up to four sets a
   call, (sets + 1) × `time_budget_s` ≤ 1800 s; load an arm with the `candidate_path` it returned, verbatim. After a
   hand-back with `restored: false`, or a runner that died mid-call, `release_engine` (it must succeed), then reload
   your saved screening lens and require `ok` and `load_verified` before any other engine call; a refusal that
   touched nothing, or a `restored: true` fault, needs neither, and a denied call is reported and stops. You re-rest the leading arms and decide. An
   arm in `open_arms` (dropped, `time_budget`, a first-order value it could not read, or a control that hit
   `time_budget`, when no arm is measured) is unfinished: report it so, never as rejected, and take its `action` if it
   matters. A row's `first_order_warning` names a focal length, f-number or NA more than 1 % off the control: the arm is
   measured and judged as usual, and its report carries the warning beside the decision. An arm that stopped by itself had one or more
   50-cycle calls and can sit 1–6 % above rest, so judge only re-rested arms: `load_design` the arm's `candidate_path` and the
   control's and run each to rest by the test above, the arms that lead or sit within ~6 % of their control first; an
   arm never re-rested is unconfirmed, not rejected. A decision is one of four words: kept; rejected (re-rested and
   behind its control, or a target lost); screened (measured once, never re-rested); not measured (in `open_arms`).
   Reload the screening lens before the next trial call. Keep a swap
   that improves the failing fields (when all pass: the worst field, and the merit) while every passing field still
   passes and no other target is lost: track and largest glass thickness, which the trial's layout block reports but
   does not judge, and working distance, which it does not read, so check them on the re-rested arm (`check_clearance`, the track and the thickest element against the start lens).
   `trial_glass_swaps` (which edits the lens while it runs, then restores it) and `substitute_glass` may be held behind a
   permission rule that asks the user first. If a call is denied, do not work around it: report the sets you would trial,
   or the swap you would keep, and stop. A run hook's review hold is not a permission denial: run the review it names,
   then go on.
5. **After every keep**, a keep from a re-try included, look before you search on: the keep is a stage end, so save
   it and run `design-vision-review` with its seq, giving the start lens's track, EFL and thickest element in the design
   intent (about a minute). The review is advice and the readings decide, but answer each finding it records: here
   by declining with a measurement or by handing the form back, never by adding a merit row. Then
   the next trial call re-tries the kept slot's cemented partner
   on the new lens, then the kept slot, then pairs from the screen's leading slots. This is a loop, not one step: each
   keep starts it again, so a keep that came from a partner re-try needs its own partner re-try (in one test both 10x
   runs re-tried once, kept that re-try, and stopped with its partner and 10-12 slots untried). A deep round of one or
   two sets is not a search: keep going. The search is done only when the last keep's partner re-try kept nothing and
   the last trial's `coverage` reads `sweep_done` true on the current lens; until then keep going
   while time allows, judged only on measured time: `search_wall_s` plus the optimizer's `wall_time_s` spent before
   the first trial, never on a sense of the clock (in an earlier test both 20x runs stopped at 32 and 37 of 60 minutes, believing
   the hour was gone). A form-limit or exhausted verdict quotes the last `coverage` summary line, which must read sweep
   done and never tried none; otherwise the verdict is "stopped with N open: S…"
   (both 20x runs so far claimed a form limit with the open slots printed in front of them). If, with the screen measured, the best rested swap moved the worst field only a
   small part of what the target needs, hand the form back to optimize-loop for one attempt within what the brief
   allows, run to rest, re-screen the slots that moved, and judge again: a target met, a search exhausted within the
   brief, and a form limit are three different reports; say which, and why. Run the final lens to rest. Delivery is `promote_best`, after both reviews (vision and
   aberration) on that lens.
6. **Clock and report.** No tool tells the full time: report `search_wall_s` as the measured glass-search time and
   the optimizer's `wall_time_s` before it (each `optimize` envelope) as the measured form-rest subtotal, total elapsed
   time as unavailable, never a guess. Report per slot the reason, lever, candidates, and each trial beside its control at every field where
   measured, else "not measured"; every unfinished arm by name; the decision; and for a keep the on-axis wavefront
   and field sag before and after. Report the track and the thickest element, start lens beside final lens.
