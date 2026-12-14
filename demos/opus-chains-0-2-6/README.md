# OptiVibe 0.2.6 demo runs: results

Two chains are reported here. In each, a Claude Opus main agent with subagents worked on one lens, using only
OptiVibe's typed tools, three demo stage skills and two review skills. In the first chain, a 10x microscope objective, the agent took one seed
lens through form, glass substitution and tolerancing optimization. After each step, an independent bench judge
re-measured the lens, and the share of simulated builds that are diffraction limited went up each time: 18.3 %, then
26.3 %, then 32.6 %. In the second chain, a 266 nm wafer inspection objective, the form step worked. The tolerancing
step changed nothing, for a reason this page explains.

How much this shows: there is one reported run per step and one model family (earlier rehearsal runs on a previous skill freeze are not reported). The page shows the workflow working on these two
lenses. It does not measure how often it succeeds.

## 1. What was run

Each chain is a set of headless runs on one lens; nobody watched or steered a run. A Claude Opus 5.5 main agent drove
each run and dispatched Claude Sonnet 5.5 subagents for reviews and searches. Every run's record lists exactly these
two models. The skills were frozen before the first run; the skill file hashes recorded with each run (not published here) are
the same in all five runs. Besides the three
stage skills, two review skills (a layout review and an aberration review) were available in every run. The agent
drove the optical design engine only through OptiVibe's typed tools and used local optimization only.

The three stage skills (form, glass substitution, tolerancing optimization) are demo skills that a user blends to suit
the lens. They are not a fixed pipeline, and the two chains are two examples of blending them:

| chain | lens | steps |
|---|---|---|
| 1 | 60x NA 0.90 apochromat → 10x NA 0.45 long-working-distance objective | form → glass substitution → tolerancing optimization |
| 2 | the chain 1 form lens → 266 nm laser-line wafer inspection objective | form → tolerancing optimization (no glass substitution) |

Each step starts from the file the previous step delivered; the file hashes recorded with the runs (not published
here) confirm the hand-over. Chain 2 starts from the chain 1 form lens, before glass substitution.

**Surface numbers on this page.** Both lenses are numbered from the side where the collimated light enters (the
tube-lens side), so surface 1 is farthest from the specimen or wafer. Elements are counted the same way.

| chain 1 (form, glass substitution and tolerancing optimization lenses: same layout) | | chain 2 (wafer objective) | |
|---|---|---|---|
| surfaces 1-3 | cemented doublet, elements 1-2 | surfaces 1-2 | element 1 |
| surface 4 | aperture stop | surface 3 | aperture stop |
| surfaces 5-7 | cemented doublet, elements 3-4 | surfaces 4-5 | element 2 |
| surfaces 8-10 | cemented doublet, elements 5-6 | surfaces 6-7 | element 3 (the push element) |
| surfaces 11-13 | cemented doublet, elements 7-8 (the push group) | surfaces 8-9 | element 4 |
| surfaces 14-17 | cemented triplet, elements 9-11 | surfaces 10-11 | element 5, nearest the wafer |
| surfaces 18-19, 20-21, 22-23 | elements 12, 13 and 14 (14 nearest the specimen) | surface 12 | wafer |

## 2. How a result is measured

This page reports two kinds of number and keeps them apart throughout:

- **Agent-measured:** read by the agent during its run with OptiVibe tools, and stated in its final report.
- **Bench-re-measured:** read by the bench judge after the run, from the delivered lens file.

**The bench judge.** It runs a Monte Carlo of 2000 simulated builds. Each build draws manufacturing errors from the
engine's generic high-precision tolerance preset, with element decenter 0.01 mm and element tilt 0.0167°. The assembler
then refocuses and pushes one lens group sideways, within a range of ±0.05 mm per axis (a square range: up to about 0.071 mm combined), and both corrections are
optimized for each build (three damped-least-squares cycles). The criterion is the RMS wavefront error at the worst of
the four fields, over all wavelengths. The four fields are field angles on axis and at 0.5, 0.7 and 1.0 of the field
radius: 0, 1.432, 2.005 and 2.862° on chain 1 (0, 0.5, 0.7 and 1.0 mm from the axis on the specimen, at 20 mm focal
length), and 0, 0.716, 1.003 and 1.432° on chain 2 (0, 0.25, 0.35 and 0.5 mm on the wafer). A build counts as diffraction limited at 0.0714 waves or less. The figure
reported is the **share of builds diffraction limited**, together with the mean and the 90th percentile (P90) of the
as-built RMS.

To choose the push group, the judge probes the most sensitive groups at 200 builds each and keeps the one with
the highest 200-build share. At 200 builds that pick is noisy: with three groups compared, shares within about 10
points of each other near 25 % (about 8 points near 90 %) are not resolved apart, and the later judges measure only
the kept group. A
tolerancing brief then fixes that group for the agent, and later judges of the same chain are forced to the same group.

**Neither correction is hard-limited.** The judge script turns on the tolerance preset's refocus and adds the ±0.05 mm
push range. The run report lists a ±0.5 mm range on the refocus, but it also warns that compensator bounds are ignored
under this optimizer, and the judge script checks only the push axes. So the ±0.5 mm figure is not a limit the judge
enforces, and this page does not quote it as one. What the builds actually did: refocus moved by at most 0.075 mm in
any judged lens (0.034 mm or less on chain 2). On the push, the judge counts any build whose push ends at or past
±0.05 mm on either axis. That happened in 1, 0 and 1 builds on the three chain 1 lenses (largest push 0.060 mm on one
axis, past the range) and in none on chain 2. Counting those builds as failures changes no share on this page: on both chain 1 lenses it is the same
simulated build, and it already failed the threshold (worst-field RMS 0.237 and 0.238 waves).

**Shared draws.** Some judges run every lens with the same random seed (seed 1, read back from the tolerance editor
after insertion), so that lenses can be compared build by build. Other judges are unseeded, and their figures
come from different draws. Two 2000-build readings of the same lens on different draws have a standard deviation of
difference of about 1.4 points at a 26-32 % share and about 0.8 points at 93 %; the three repeat readings on this
page differ by 0.45 to 1.25 points (see Limits). For
that reason, lenses are compared only within one shared-draws judge, and figures from different judges are never
subtracted from each other.

## 3. Chain 1 headline: the three step lenses on shared draws

The bench judge ran all three chain 1 lenses with the same seed, the same budget settings and the same push group (the
cemented doublet at surfaces 11-13, elements 7-8). The share of builds diffraction limited rose at each step.

**Table A. Chain 1, one row per lens.**

| lens | what changed | nominal RMS wavefront, axis / edge (waves) | as-built share diffraction limited, shared draws | as-built mean / P90 RMS (waves) | separate-draws reading (a second judge, other draws; do not subtract across columns) |
|---|---|---|---|---|---|
| seed: 60x NA 0.90 apochromat | none | 0.045 / 0.079, one wavelength only, on the seed's own 0.37 mm field (agent) | not judged | not judged | not judged |
| form lens | re-specified to 10x NA 0.45, 6.9 mm working distance; 2 glasses swapped | 0.01258 / 0.03641 (agent and bench) | **18.3 %** | 0.0984 / 0.1369 | none |
| glass substitution lens | 3 glasses changed | 0.01026 / 0.01945 (agent and bench) | **26.3 %** | 0.0915 / 0.1290 | 26.75 % |
| tolerancing optimization lens | angle-of-incidence ceilings and air-gap floors added; 8 changes kept | 0.01124 / 0.02313 (agent and bench) | **32.6 %** | 0.0878 / 0.1245 | 31.95 % |

**Paired by build.** Because each build has an index, the judge's per-build results can be compared lens against
lens:

| step | change in share | builds that became diffraction limited | builds that stopped being diffraction limited |
|---|---|---|---|
| form → glass substitution | +8.0 points | 189 | 29 |
| glass substitution → tolerancing optimization | +6.3 points | 196 | 70 |
| form → tolerancing optimization | +14.3 points | 327 | 41 |

The glass substitution and tolerancing optimization lenses ran on the same tolerance row set as well as the same seed,
so their pairing is build for build. The form lens ran with the same seed, the same budget settings and the same push
group, but its tolerance row set differs from the other two by an unmeasured amount (see Limits), so identical perturbations are not
shown for it; its two pairings are on the same seed and settings. All three step gains (6.3 to 14.3
points) are more than four times the standard deviation of the difference between two readings on different draws
(about 1.4 points).

## 4. Chain 1, form: a 60x NA 0.90 apochromat becomes a 10x NA 0.45 long-working-distance objective

The lens kept the same 14 elements and stayed all spherical, and every target the brief stated passed (agent-measured):

| quantity | seed | form lens | target |
|---|---|---|---|
| focal length | 3.338 mm | 20.001 mm | 20 mm ±1 % |
| NA (real marginal ray) | 0.899 | 0.4498 | 0.45 ±0.02 |
| field | 0.37 mm | 2.0 mm | 2 mm |
| working distance, vertex / rim | 0.130 / 0.101 mm | 6.903 / 6.100 mm | ≥ 5.0 mm |
| polychromatic Strehl, by field | 0.911 / 0.830 / 0.627 (the seed has three fields: 0, 1.575 and 3.15°) | 0.996 / 0.979 / 0.969 / 0.948 | ≥ 0.80 |
| polychromatic RMS wavefront, 4 fields (waves) | — | 0.0126 / 0.0196 / 0.0247 / 0.0364 | ≤ 0.075 |
| clearance violations | 16 | 0 | 0 |
| glasses swapped | — | 2 | — |

What got worse, as the agent reported it: total track went from 30.48 to 76.00 mm, and field sag (sagittal /
tangential) went from 0.45 / 0.03 µm to 0.65 / 0.51 µm. The seed's field was smaller (0.37 mm), so the comparison is
not like for like, and the agent marked both "worse" or "longer" in its own table. The agent also flagged the four
cemented calcium fluoride joins it kept from the seed as a thermal build risk that it did not analyse.

## 5. Chain 1, glass substitution: three glasses changed, the form kept

The agent re-optimized every glass trial beside a control that got the same optimization. It screened 14 slots and
kept 5 changes in sequence. Three slots ended different from the form lens: element 1 (surface 1) became S-LAH60, element 2
(surface 2) became S-FPM2, and element 4 (surface 6) went from calcium fluoride to S-FPL53. All numbers below are agent-measured:

| quantity | form lens | glass substitution lens |
|---|---|---|
| polychromatic RMS wavefront, 4 fields (waves) | 0.01258 / 0.01963 / 0.02470 / 0.03641 | 0.01026 / 0.01239 / 0.01371 / 0.01945 |
| polychromatic Strehl, 4 fields | 0.9958 / 0.9787 / 0.9690 / 0.9476 | 0.9978 / 0.9915 / 0.9891 / 0.9831 |
| lateral colour at full field, 0.656 µm relative to 0.546 µm | +0.270 µm | +0.094 µm |
| tangential field sag | 0.513 µm | 0.064 µm |
| axial colour, F-C focus shift | −0.81 µm | −1.75 µm (**worse**) |

The agent said the search stopped while still open: "Stopped with the search still open, not at a form limit." Its
last keep reset the coverage, so no slot was re-tried on the final lens.

## 6. Chain 1, tolerancing optimization: nominal margin spent for as-built yield

The brief fixed the push group, the tolerance budget, the levers and the keep rule. The levers were angle-of-incidence
ceilings and bounds on thicknesses and air gaps; the glasses, the element count and the merit's existing rows were
fixed, and image-quality rows could not be added. The agent chose which surfaces to work on, in what order and how
far. It ran 42 rounds and kept 8 changes after its round 1 reference lens. Each keep passed the skill's keep rule
(a gain, a tie, or a loss of at most 0.3 points) on a paired reading
of the in-loop yield estimate, an estimator that simulates 10,000 builds per reading through a linear sensitivity
model, with refocus and the push, using the worst field. Its standard errors, and its call that a change is
resolved, cover sampling only, not the error of the model.

All numbers below are agent-measured:

| quantity | start | delivered |
|---|---|---|
| in-loop yield estimate, worst field | 0.2480 (round 1 lens, the reference) | 0.3195 (running total +0.0715) |
| last keep, paired | — | +0.0054 ± 0.0010 (sampling standard error of the model draws only; model error not included) |
| sensitivity tool's RSS estimate | 0.338 | 0.2467 |
| polychromatic RMS wavefront, 4 fields (waves) | 0.01026 / 0.01239 / 0.01372 / 0.01945 | 0.01124 / 0.01257 / 0.01419 / 0.02313 |

(The start lens is the glass substitution lens. At the 0.7 field this run read 0.01372 waves; the glass substitution
run had read 0.01371 on the same lens in section 5. The bench judge reads 0.01372.)

The cost is nominal sharpness at every field. The agent's report says "worse at every field (edge +19 %)". The
delivered lens stays under the brief's 0.040-wave cap and well inside the 0.0714-wave limit. The brief's target was
90 % of builds diffraction limited at every field; the agent reported that target as FAIL.

## 7. Chain 1, what each step cost

**Table B.**

| step | gain | what got worse |
|---|---|---|
| form | every stated target met; Strehl 0.947 or better at every field | track 30.48 → 76.00 mm; field sag 0.45 / 0.03 → 0.65 / 0.51 µm |
| glass substitution | RMS wavefront lower at every field; edge 0.03641 → 0.01945 waves | axial colour −0.81 → −1.75 µm |
| tolerancing optimization | as-built share 26.3 → 32.6 % on shared draws | nominal RMS higher at every field; edge 0.01945 → 0.02313 waves |

## 8. Chain 1, cross-checks

- **The agent's and the judge's nominal readings agree.** The judge reads each lens's nominal RMS wavefront per field
  on its own. On all three lenses it matches the agent's reported values to within 0.00002 waves at every field: form
  0.01258 / 0.01964 / 0.02472 / 0.03641, glass substitution 0.01026 / 0.01239 / 0.01372 / 0.01945, tolerancing
  optimization 0.01124 / 0.01257 / 0.01420 / 0.02313. The judge's focal length, vertex working distance and clearance
  check also match the agent's (for example 20.0021 mm and 6.9926 mm on the tolerancing optimization lens, with no
  clearance violation).
- **Two measurements of the tolerancing gain, two baselines.** The in-loop estimate gained +7.15 points, counted from
  the round 1 lens. The bench judge gained +6.3 points, counted from the start lens. These are two measures on one
  lens, of similar size, taken two different ways. That is agreement in one case, not a calibration.
  The in-loop estimate on the delivered lens (0.3195) and the judge's separate-draws reading (31.95 %) happen to
  coincide numerically; they are different measurements, and the coincidence is not evidence of agreement.
- **The lens still fails its own target by a wide margin:** 32.6 % against 90 %.

## 9. Chain 2, form: the 10x form lens becomes a 266 nm laser-line wafer objective

The brief set one wavelength (0.266 µm) and a 1 mm field on the wafer. It required air-spaced elements only, because
cement darkens under deep-UV laser light, and glass taken from a transmission filter. It allowed at most the seed's 14
elements. At 266 nm the seed lens itself does not work: the agent measured its RMS wavefront error at more than 3,000
waves at every field.

**Glass.** As the brief named it, the agent ran the transmission filter: transmission at least 0.9 at 266 nm, and
glasses with no transmission data at 266 nm left out. The filter returned 37 glasses; 4191 were dropped for unknown
transmission and 235 were screened out. What the filter does is narrow the catalog; picking from the short list is the
agent's decision. It chose one fused silica, SUPRASIL_1_2A (transmission 1.0 at 266 nm in the filter), for every
element. Its reasons: one wavelength, so no colour to correct and no need for a second material; a higher index than
calcium fluoride (1.4585 against 1.4338); and much lower thermal expansion (0.5 against 18.4 in the filter's
columns). In its own words: "I never tested a second glass in the
design."

**Joins and element count.** The agent opened all 6 cemented joins into air gaps. With a 14-element lens that met all
targets in hand, it then removed elements one at a time and ran each trial to rest. It started with two 13-element
trials (each with one element removed) and one 12-element trial; its report's table starts at 11 elements, so the
first three rows below come from its tool log. Every trial from 11 elements down to 6 met all targets (agent's
report); the 13- and 12-element trials met the RMS target and the clearance check (tool log). It delivered 5
elements:

| elements | RMS wavefront, 4 fields (waves) | track (mm) |
|---|---|---|
| 13, first trial (tool log) | 0.0089 / 0.0083 / 0.0089 / 0.0151 | 76.18 |
| 13, second trial (tool log) | 0.0090 / 0.0078 / 0.0085 / 0.0156 | 77.08 |
| 12 (tool log) | 0.0085 / 0.0078 / 0.0086 / 0.0150 | 78.03 |
| 11 | 0.0055 / 0.0063 / 0.0062 / 0.0096 | 80.00 |
| 10 | 0.0067 / 0.0077 / 0.0078 / 0.0179 | 79.71 |
| 9 | 0.0074 / 0.0094 / 0.0093 / 0.0209 | 79.50 |
| 8 | 0.0037 / 0.0033 / 0.0040 / 0.0102 | 79.98 |
| 7 | 0.0106 / 0.0104 / 0.0106 / 0.0127 | 70.04 |
| 6 | 0.0074 / 0.0069 / 0.0071 / 0.0099 | 69.18 |
| 5, first variant (set aside, see below) | 0.0285 / 0.0219 / 0.0225 / 0.0470 | 45.96 |
| **5, front element removed (delivered)** | **0.0084 / 0.0111 / 0.0135 / 0.0199** | **80.00** |

The first five-element variant met the 0.0714-wave target. The agent set it aside because the edge field used 66 %
of that limit (0.047 waves), against 14 % for the 6-element trial, as its notes during the run say; its report's
table labels it "rejected: edge error 0.047". It then built a second five-element variant without the front element
of the 6-element trial, which read 0.0199 waves at the edge, and delivered that one.

The delivered lens (agent-measured): RMS wavefront 0.0084 / 0.0111 / 0.0135 / 0.0199 waves against a target of 0.0714
or less; Strehl 0.9973 / 0.9943 / 0.9924 / 0.9860; focal length 20.0000 mm; NA 0.4498.

What got worse: working distance went from 6.903 to 5.386 mm at the vertex (5.050 mm at the rim, against a target of
at least 5.0), and track went from 76.0 to 80.0 mm. The agent reported the 6-element trial as the alternative: it has
about half the edge wavefront error (0.0099 against 0.0199 waves) at 69.18 mm track, and the agent did not choose it.

## 10. Chain 2, as built before tolerancing

Under this budget, the 5-element lens starts high but short of its 99 % target. The bench judge probed three push candidates at 200 builds
each: element 1 (surfaces 1-2), 73.5 %; element 3 (surfaces 6-7), 92.5 %; and element 4 (surfaces 8-9), 84.0 %. It
chose element 3. On 2000 builds, 92.05 % were diffraction limited, with a mean as-built
RMS of 0.0468 waves. The brief's target for this lens was 99 %.

## 11. Chain 2, tolerancing optimization: nothing kept, and why

The in-loop yield estimate has a safety check. Before it estimates anything, it compares its own model of the lens's
nominal wavefront with the nominal measured directly, and it refuses if the two differ by more than 5 %. On this lens
it refused every call: twice on the start lens ("differs from the native nominal by 34.2 % (> 5 %)") and once on the
round 1 lens (14.1 %).

With no reading of the start lens there can be no paired confirmation, so the skill's keep rule cannot be met. The
agent screened 14 rounds with a substitute measure of its own: nominal RMS at four fields, plus a small push probe it
called "my own estimate, not a yield". It kept nothing. Its report opens: "No change could be confirmed under the
brief's keep rule, so the delivered lens is the loaded lens with no changes." The delivered file and the loaded file
carry the same prescription; they differ only in a file version line and in the last printed digit of two values. The
agent stopped at about 50 of the 150 minutes, and it named three unconfirmed candidates for the bench to judge.

## 12. Chain 2, the bench judge on the three unconfirmed candidates

The judge ran the start lens and the three candidates with the same seed and the same tolerance row set. Nominal RMS
values below are bench-re-measured and match the agent's to the four decimals it reported.

**Table C. Chain 2.**

| lens | elements | glass | nominal RMS, axis / edge (waves) | working distance, vertex (mm) | track (mm) | share diffraction limited, shared draws | separate-draws reading | status |
|---|---|---|---|---|---|---|---|---|
| chain 1 form lens at 266 nm | 14 | visible-light glasses, cemented | unusable: more than 3,000 waves (agent) | 6.903 | 76.0 | not judged | not judged | seed |
| wafer form lens | 5 | SUPRASIL_1_2A | 0.00842 / 0.01987 | 5.3855 | 80.0 | **93.3 %** | 92.05 % | delivered (form), and delivered unchanged (tolerancing optimization) |
| candidate 1 (round 6: angle-of-incidence ceiling on surface 1, the front face of element 1) | 5 | same | 0.00875 / 0.02192 | 5.3855 | 80.0000 | 92.55 % | — | not delivered |
| candidate 2 (round 7: candidate 1 plus an angle-of-incidence ceiling on surface 4, the front face of element 2) | 5 | same | 0.01249 / 0.02612 | 5.3855 | 80.0001 | 86.2 % | — | not delivered |
| candidate 3 (round 14: wider air gap after surface 5, between elements 2 and 3, from a layout review) | 5 | same | 0.00854 / 0.02002 | 5.3855 | not reported | 93.85 % | — | not delivered |

Paired by build against the start lens:

| candidate | change in share | builds gained | builds lost |
|---|---|---|---|
| 1 | −0.75 points | 14 | 29 |
| 2 | −7.1 points | 14 | 156 |
| 3 | +0.55 points | 11 | 0 |

Candidate 2 lost 7.1 points (14 builds gained against 156 lost on the shared draws, a clear loss), so keeping it
unconfirmed would have cost yield. It was also the candidate the agent's substitute measure had ranked best at the
worst field. The other two moved little. Judged on their own gained and lost builds (an exact McNemar test),
candidate 1's −0.75 points leans to a small loss (14 against 29, p about 0.03, not resolved once three candidates
are allowed for), and candidate 3's +0.55 points is a small gain (11 against 0, p about 0.001). So holding back cost
a small gain, and avoided the one large loss.

## 13. The same refusal on chain 1

The estimator also refused the chain 1 start lens, 4 times, at 9.4 % (> 5 %). There the agent took its round 1 lens as
the reference: each later keep was paired against the lens before it, and the running total counts back to round 1. The agent's report says so: "The link from the start
lens to R1 is unconfirmed, because the gauge refuses the start lens." (R1 is its round 1 lens; the gauge is the in-loop estimator.) Only the bench judge ties the chain 1 tolerancing gain back to the start lens (section 3).

## 14. Who measured what

**Table D.**

| agent-measured, in the run | bench-re-measured, after the run |
|---|---|
| focal length, NA, Strehl, nominal RMS wavefront per field | as-built share diffraction limited, mean and P90 |
| working distance at vertex and rim, track, clearance | nominal RMS wavefront per field of every judged lens |
| lateral and axial colour, field sag | focal length, vertex working distance, clearance check |
| glass filter counts and glass choices | push-group probes |
| the in-loop yield estimate and its refusals; sensitivity RSS | builds at the push range |

These quantities come from the agent alone: NA, Strehl, colour, field sag, rim working distance, track and the in-loop
estimate. Where both sides measured the same quantity (nominal RMS, focal length, vertex working distance, clearance),
the readings match.

## 15. Setup

**Table E.**

| item | value |
|---|---|
| main agent | Claude Opus 5.5 |
| subagents | Claude Sonnet 5.5 |
| skills | frozen before the runs; same recorded file hashes in all five runs (not published) |
| tools | OptiVibe typed tools for all design work (plus file read/write, skills and subagents; no shell); local optimization only |
| human input during a run | none (headless) |
| time caps from the briefs | form 180 min (chain 1), 150 min (chain 2); glass substitution about 60 min; tolerancing optimization about 2 h 30 min (both chains) |
| bench judge | 2000 simulated builds; probes 200 builds; worst-field polychromatic RMS wavefront; threshold 0.0714 waves |
| tolerance budget | generic high-precision preset, element decenter 0.01 mm, element tilt 0.0167°, the same in every judge |
| assembly rule | refocus plus one sideways push of one group, ±0.05 mm per axis |
| seed | 1 in the two shared-draws judges; clock-seeded in the separate-draws judges |

## 16. Limits

- **One reported run per step, on the frozen skill set.** There is no repeat, so no run-to-run spread.
- **One model family.** Opus main agent, Sonnet subagents.
- **Monte Carlo noise.** Two 2000-build readings of one lens on different draws differ with a standard deviation of
  about 1.4 points at a 26-32 % share and about 0.8 points at 93 %. The repeat readings here are examples: glass
  substitution lens 26.75 % against 26.3 % (0.45 points), tolerancing optimization lens 31.95 % against 32.6 %
  (0.65 points), wafer form lens 92.05 % against 93.3 % (1.25 points). Compare lenses only within one shared-draws
  judge.
- **The separate-draws pair (26.75 → 31.95 %) ran on different draws.** It appears only as a second reading and as
  an example of the noise. The step gains come from the shared-draws judge alone.
- **The form lens's tolerance rows are not identical to the other two.** In the shared-draws judge it ran with the same
  seed, the same budget settings, the same push group and the same number of tolerance rows, but its row-set digest
  differs from the glass substitution and tolerancing optimization lenses (which share one). The cause was not traced,
  so identical perturbations are not claimed for the form lens.
- **The judge reads four field points: on the axis and along one side of the field** (section 2). Decenter and tilt
  break the lens's symmetry, so a perturbed build's worst point can lie on the other side of the axis or off to
  either side of it. On these builds the shares on this page are an upper estimate. Measured afterwards with
  OpticStudio's own Monte Carlo on this page's chain 1 glass substitution and tolerancing optimization lenses (2000
  builds each, three optimization cycles as in this page's judge), adding those points to the merit lowered the share
  by about 16.5 points on both. With ten cycles, on 500 builds, the drops were 13.6 and 16.0 points: three cycles
  under-converge the larger merit.
- **Chain 1 ends at 32.6 % against a 90 % target.** The steps improved the share, but under this budget and one push
  the lens is not buildable to that target.
- **The push group was chosen on the glass substitution lens** (cemented doublet at surfaces 11-13, elements 7-8, at 24.5 %;
  cemented triplet at surfaces 14-17, elements 9-11, at 22.0 %; cemented doublet at surfaces 1-3, elements 1-2, at
  9.0 %; 200 builds each; 24.5 % against 22.0 % is a tie at 200 builds). It was then forced on
  the form and tolerancing optimization lenses. The form lens was not probed on other groups, so 18.3 % may understate
  what it could reach with its own best group.
- **The tolerance budget is the 10x preset, reused unchanged at 266 nm.** The same millimetre and degree errors cost
  more waves at a shorter wavelength, and nobody reviewed the budget for a deep-UV build. The chain 2 shares are a
  matched reading under that budget, not a build prediction.
- **Chain 2 tolerancing optimization gained nothing.** The delivered lens is the start lens. The cause is the
  estimator's safety refusal, not a finding that the lens cannot be improved. The best unconfirmed candidate read
  +0.55 points on shared draws (11 builds gained, none lost): a small but resolved gain, and it was not delivered.
- **On chain 1 the in-loop gain starts from the round 1 lens**, because of the same refusal; only the bench judge ties
  the gain to the start lens.
- **The chain 1 form brief gives heavy guidance.** It has a ten-step design-guidance section covering the order of
  work, which merit rows to add and how to weight them, how to walk the track down, and where to try glass first. The
  result shows the agent can carry out a detailed plan on this lens, not that it finds the plan itself. The chain 2
  form brief is short (five steps, no merit guidance) and is the lighter-guidance example, though it does name the
  glass filter call.
- **Both tolerancing briefs fix** the push group, the budget, the levers and the keep rule, and give the starting
  share. The agent chose the surfaces, the order and the amounts.
- **What got worse is named beside each gain:** form (track, field sag); glass substitution (axial colour);
  tolerancing optimization (nominal RMS at every field); wafer form (working distance, track).
- **Not measured anywhere in these runs:** thermal behaviour (the 10x lens keeps cemented calcium fluoride joins, which
  the agent flags), coatings, stray light, laser damage and real fabrication data. The glass substitution search
  stopped with slots not re-tried on the final lens. The wafer lens's thickest element is at 12.0 mm, a ceiling the
  agent set for itself.
- **Simulated builds only.** "Share diffraction limited" is a Monte Carlo figure under a generic budget and the stated
  assembly rule.

## 17. What comes next

A run of the same two chains with a local model is planned.

The estimator's refusal on good start lenses is fixed in this release. The runs on this page used the tools before
the fix. The estimator now refuses only when the gap is over 5 % and also over 2e-4 waves^2 in squared RMS, and its
refusal names the sensitivity mode as the way to read the nominal. On the two start lenses of this page it now gives a
reading: 0.899 on the wafer objective (push at surfaces 6-7) and 0.260 on the 10x tolerancing start lens, that is the glass substitution lens (push at the cemented doublet,
surfaces 11-13), each
a share of builds diffraction limited. These were measured with the 0.2.6 estimator after the fix, not in the demo
runs. On the 10x lens the reading is within one standard error of the bench judge's 26.3 % (section 3). On the wafer
objective it is 2.15 points below the judge's 92.05 % (section 10), about 3.5 judge standard errors: a real low
reading, not sampling noise.
