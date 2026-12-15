# Limits and shortcomings

[← All 0.2.8 demos](README.md)

Each demo page lists that lens's own shortcomings. These hold across all six runs.

- **Across all runs.** One reported run per brief, so nothing here says how often a run succeeds. The judges' tolerance tables
  hold aspheric coefficients fixed and do not tolerance surface irregularity, which flatters the aspheric lenses (the
  1.1-inch camera and the LWIR lens) somewhat. The harness sections, "what got worse" and the reviewer-error limits cover
  the first four runs only; the 2/3-inch and LWIR runs were not audited for those. Reviewers ran on a
  smaller model than the designer. The yields use different tables and judge rules, so they are not a ranking.

## Limits

1. **One reported run per brief.** The camera has two briefs (one asphere allowed, spherical only), one run each; the
   10x brief was launched twice (limit 2). With one run per brief, nothing here says how often a run succeeds.
2. **This page's 10x is the second launch of the same brief.** The first launch ended after 69 minutes with nothing
   promoted. Its last act was to resume a glass-trial helper subagent, which runs in the background; the agent's last
   text says it will wait for that result, and the headless client stopped the helper 10 minutes later and the run
   ended. The bench now waits for background helpers, and did for this page's 10x run: the setting was in place before
   that launch started. Seven more scan-lens launches never started (no transcript, no candidates).
3. **The 10x missed its yield target: 52.4 % against 80 %.** Nominal passed at every field, narrowly at full field
   (0.0693 against 0.075).
4. **The 10x agent's instrument did not measure the brief's score.** The gauge takes one threshold, so the agent steered
   on a single-threshold number (6.7 %) far from the grade (52.4 %).
   - Two candidates read 6.9 % and 6.6 % and were not promoted (the agent reported dropping them on those reads);
     the delivered one read 6.7 % and, by the agent's report, was kept on a paired comparison. None of the dropped
     candidates was judged, so whether those calls were right is unknown.
   - The stop check that held the run used the same gauge number.
   - On three more reads the gauge refused: twice because the lens's nominal was outside its model, once because the
     folded rows carried too large a share of the change.
5. **Camera pair: a hint, not an effect.** With one asphere the lens passed and the judge measured 60.1 % on the
   camera-grade table (97.2 % on the higher-precision camera-grade table); spherical only, the lens missed four of five 60 lp/mm targets and
   was not judged. One run each. The 2/3-inch spherical lens met its targets and was judged (83.9 % and 98.7 %), but it
   is a smaller format, so it does not separate the asphere from the format.
6. **The agents' own yield estimates are not the grade, and each used a stand-in.**
   - Camera, one asphere: its own Monte Carlo read 197 of 200 on a merit of its own (by the agent's report, contrast
     floors and distortion), with the preset budget closest to the higher-precision camera-grade table (a vendor preset
     plus element decenter and tilt, as the brief directed; no detector-tilt row) and a refocus given no travel limit. The judge's screen also read 197 of 200. These
     are two different runs under different rules; the equal counts are a coincidence and do not confirm each other.
   - Camera, spherical: its own read was 45 of 50 against one merit threshold. The agent reported that this threshold
     averages the fields and that the share under the brief's per-field rule is "effectively 0 %": by its own reads
     the nominal lens already misses three as-built floors. That 90 % is not a yield.
   - Camera, 2/3-inch: its own Monte Carlo read 165 of 200 (82.5 %) on the closest preset to the camera-grade table,
     with a focus compensator of about ±0.5 mm in place of ±0.10 mm; the judge measured 83.9 %. Different rules again,
     so the closeness is not a confirmation.
   - Scan lens: its own reads were 200 of 200 twice; the tolerance list it passed has no row on the target, so target
     tilt is not in it, and the agent reported that the merit was a single-configuration stand-in. Its first two reads
     (186 and 161 of 200) used a different threshold, which the agent reported withdrawing. The judge's 1000 of 1000
     includes target tilt.
   - LWIR lens: its own Monte Carlo read 69.5 to 71 % early and 86.0 to 86.5 % late on the same seed, with a vendor
     preset and an uncapped refocus; the agent could not explain the difference. The judge measured 88.9 %. Different
     rules again, so the closeness of the later reads is not a confirmation.
7. **The yield stop check was armed on the 10x only.** The other five runs had no yield bar, so nothing in the harness
   held the spherical camera run, which stopped with the gate missed and 68 minutes unused, or checked the other four
   runs' yield before they stopped.
8. **How the judge sets the adjustment, and its travel.**
   - Compensator: the judge sets the adjustment on its whole pass merit, the worst ratio over every rule, with a
     damped-least-squares compensator of 3 cycles. A camera variant with only the contrast rows in the merit gave the
     same count as the full merit on the same 200 screen builds: 197 of 200 on the higher-precision camera-grade table, 127 of 200 on the
     camera-grade table.
   - Scan lens travel: the judge's merit carries a row on the adjustment's travel, so the compensator is steered inside
     its 0.15 mm. Without that row, an earlier judge (stopped unfinished) ran the compensator past travel on builds that
     met every optical ratio: 185 of 200 on the screen and 429 of 450 on the three judge chunks that finished, every
     fail a travel fail.
   - Camera travel: the camera-grade judge carries the travel row; 72 builds ended at the limit, all of them also over
     an optical limit. The earlier judge on the higher-precision camera-grade table had no travel row; there 2 builds passed every ratio
     and failed on travel alone (972 by the rule, 974 without it).
   - Budgets and merit rows: the 10x keeps its own budget and judge (2000 builds, refocus plus one push). The camera
     judges' pass merits hold 60 lp/mm contrast and distortion rows, plus the travel row in the camera-grade judge; the scan judge's holds spot, position,
     incidence, separation and the travel row.
9. **"Hard to tolerance" did not predict the judged yield.** In the first four runs the layout reviewer's last reply
   flagged all four delivered lenses as hard to tolerance, including the camera and scan lenses, judged at 97.2 % and 100 % under the
   challenge's tolerance rules. On the camera-grade table the camera lens fell to 60.1 %, so the flag fits the camera
   once the table is loosened; the scan lens was not re-graded. The flag is the reviewer's judgment from the drawing and the edge-field angles of
   incidence; its instructions give it no tolerance budget.
10. **The camera's layout review found nothing, and that is not a clean bill.** Its last reply read 6 surface labels and
    could not read 7, and the reviewer made 24 failed tool calls ("No such tool available: get_operand"). The effect on
    its findings was not assessed. The spherical camera's last layout reply could not read 11 of 21 labels.
11. **Which numbers are independent.** The judges re-read these: the 10x wavefront error per field, focal length, vertex
    working distance and clearance; the two judged cameras' 60 lp/mm contrast and distortion; the scan lens's spot, position error,
    incidence and band separation at all 25 points in both bands; the LWIR lens's 29.4 lp/mm contrast, distortion and
    focal length (its thermal table is the run's own). The tables label each number "re-read by the judge" or
    "the run's own reading"; all of the spherical camera is the run's own.
12. **Reviewers ran on a smaller model than the designer.** Local optimization only, by the brief.
13. **Run time includes the agent's own Monte Carlo.** In the camera run with one asphere, its four Monte Carlo runs
    took about 48 of the 93 minutes (two of 5 to 6 minutes, two of 18 to 19).

[← All 0.2.8 demos](README.md)
