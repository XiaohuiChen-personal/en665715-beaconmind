# Placeholders in the report (2026-11-18; updated 2026-11-29)

Every `\pending{...}` in `Chen-Project-Report.tex` prints in red as **[PENDING: ...]**. List them with
`python3 course-project/tools/report_assets.py --pending` (**0 today**: the table below has no row). To fill one: add the
numbers to `tools/report_assets.py` from the evidence file (so they stay generated), replace the `\pending{}` with prose
that uses `\bmnum{...}`, rebuild, and delete the row here. Xiaohui found no page limit on Canvas (2026-11-24); the
report is 18 pages since the closed loop on the car was filled (17 before). Keep it tight anyway: every page is read
by a grader.

| # | Where | What goes there | Evidence that will supply it | Work-list item |
| --- | --- | --- | --- | --- |

Filled on 2026-11-29 and removed from the table: rows 6 (V-G, "Closed loop on the car": the three closed-loop Opus 5.5
episodes on the car, with their R1 rehearsals) and 7 (VI, end: what they showed), from
`evidence/M3/M3.T18/closed-loop-2026-11-29/result.json` and `procedure-replay.json` (keys `closed-loop.*`). With them:
- the abstract's last sentence and contribution 4;
- RQ3's tense;
- the real-car procedure (IV-D) and deviations 7 (firmware: the 61-minute run, the closed-loop episodes on it), 8
  (the motor replaced), 13 (the new right motor, its scale by wall tags and gyro, not tape) and 14 (the closed-loop
  batches ran the study prompt, 2.0 m range rule; found from the batch's config hash);
- Section III's and Table III's statement of what the coded procedure lacks (now two clauses: rule 2's slip zeroing and
  rule 7's refused turn, which Opus followed on S2);
- the sim-to-real motor and Pico paragraphs, limitations (1) and (3), the disclosure (the firmware's run, who fitted the
  motor and filmed) and the conclusion's "Next".

The three items from the old "also to update when the car's closed loop has run" list:
- Table II's footnote now says the closed-loop validator checked every move in simulation and on the car.
- Fig. 1's caption says the same of the dotted validator. The node stays dotted: the legend's "built, not used in the
  study" still holds.
- Section III's ROSA sentence already said "was planned ... but was not used" and needed no change; ROSA stays unbuilt.

**If the closed-loop batch is rerun with the room prompt** (the lead's open question on 2026-11-29), rerun
`evidence/M3/M3.T18/closed-loop-2026-11-29/closed_loop_car.py` on the new batch, or write a sibling folder. Point
`CAR_CL` in `tools/report_assets.py` at it and rebuild. The guards in `build_numbers` stop the build where the text
would no longer hold, for example:
- an episode not ending as S1 DONE, S2 `no_progress` without an end circle, S4 DONE;
- the study prompt no longer being the one used;
- the replayed procedure no longer ending farther from ep03's circle than Opus.

Then rewrite deviation 14 and the V-G paragraph.

Filled on 2026-11-25 and removed from the table:
- item 2 (III, Safety): the STOP and the host-side moves as checked on the car (`evidence/M3/M3.T13/smoke.md`,
  `evidence/M3/M3.T6/`);
- item 4 (IV-B): the mounted tags, the tag centre height, the detector on real frames and the confirmed 3.0 m range
  limit (`evidence/M1/M1.T8/`, `evidence/M3/M3.T10/layout-2/mounting.md`);
- item 5's episodes, steps and the B0, B2 and Opus 5.5 results with their uncertainty (Table VI);
- item 1's and item 7's parts for those arms.

Qwen3.8 was filled on 2026-11-25 and Gemma 4 on 2026-11-27: items 1, 5 and 7's model parts, from
`evidence/M3/M3.T19/real-2026-11-25/result.json` and `stats.json`. Items 1 and 5 were then removed. Filled on
2026-11-18: item 3 (coverage) and the simulator part of item 6.

**Not a placeholder: not run (decided 2026-11-25; Xiaohui did not object to dropping it).** Row 5 also asked for each
arm's result "in each simulated rehearsal" and the difference (the sim-to-real gap).
- The room rehearsal ran only B2 and B0; their gap is in V-G.
- The model arms' comparison on a simulated room set was not run. V-G says so and what it would need: simulated room
  episodes (the rehearsal's logs, or new ones with the pilot's noise model and a direction-dependent slip), converted
  like the real logs and replayed through each model arm with the same final-position metric.
- Do not fill it with anything else.

**Decisions for Xiaohui (from the report review, 2026-11-25; not marked in the PDF):**
- **Length (review finding 27).** The report is 18 pages against the first-draft guide of 6–8
  (`evidence/M5/requirements.md`); no page limit was found on Canvas. Nothing was cut. The cheapest cuts, if wanted:
  - the note rubric's level anchors in IV-C (keep the criteria and weights, point to the rubric file);
  - the list of the pre-registration's 22 deviations in IV-E (replace it by a pointer to `prereg.md` §8);
  - the camera calibration detail in IV-B (keep the field of view and the reprojection error).
- **Author e-mail (finding 32).** The template's author block shows an e-mail line; the report has none. Add one only
  if Xiaohui wants it (agents do not add an address).

The slide deck itself still has to be rebuilt from the generated `slides/numbers.json`, `outline.md` and `figures/`
(`tools/report_assets.py --slides`; the closed-loop keys `closed-loop.*` were added on 2026-11-29).

Done on 2026-11-25 from the old "also to update" list:
- IV-C's ground truth and IV-D's procedure as run;
- the R2 sentence (only the demo run is filmed);
- "No real episode has been run" in V-G;
- limitation (1) and the IV-F confounder "Real car";
- Fig. 3 drawn as seen from above (it was a mirror image), with the mounted tags and a new caption;
- Fig. 1's built nodes (camera relay and detector, bounded moves, STOP, room simulator, tag-resection ground truth)
  drawn as built.

AI-assisted: Claude Fable 5.2 via Claude Code, 2026-11-18: wrote this list with the report rewrite.
AI-assisted: Claude Opus 5.5 via Claude Code, 2026-11-25: updated it after filling the real-car parts and the first review;
2026-11-27: after filling Gemma 4; 2026-11-29: after filling the closed loop on the car (rows 6 and 7).
