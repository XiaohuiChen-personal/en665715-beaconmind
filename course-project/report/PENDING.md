# Placeholders in the report (2026-11-18; updated 2026-11-29)

Every `\pending{...}` in `Chen-Project-Report.tex` prints in red as **[PENDING: ...]**. List them with
`python3 course-project/tools/report_assets.py --pending` (**0 today**: the table below has no row). To fill one: add the
numbers to `tools/report_assets.py` from the evidence file (so they stay generated), replace the `\pending{}` with prose
that uses `\bmnum{...}`, rebuild, and delete the row here. Xiaohui found no page limit on Canvas (2026-11-24). The
report is 18 pages since the closed loop on the car was filled (17 before). Keep it tight anyway: every page is read by
a grader.

| # | Where | What goes there | Evidence that will supply it | Work-list item |
| --- | --- | --- | --- | --- |

**Filled on 2026-11-29 and removed from the table: rows 6 (V-G, "Closed loop on the car") and 7 (VI, end).**
- Source: `evidence/M3/M3.T18/closed-loop-2026-11-29/result.json` and `procedure-replay-<set>.json`, keys
  `closedloop.<set>.*`.
- Two sets:
  - **prompt30** (`opus-real-02`, the room prompt, not rehearsed) is the primary set;
  - **prompt20** (`opus-real-01`, the study prompt's 2.0 m rule by a launch error, with its rehearsals) is
    supplementary.
- With them, these changed:
  - the abstract's last sentence;
  - contribution 4;
  - RQ3's tense and IV-D's procedure (only the first batch was rehearsed);
  - the deviations: 7 (the firmware's 61-minute run, the closed loop on it), 8 (the motor replaced), 13 (the new right
    motor, its scale from wall tags and gyro, not tape), 14 (the study prompt in the first batch and the rerun), 15 (no
    rehearsal for the rerun) and 16 (the rerun's S4 ended by the 60-minute episode limit, so it has no end circle);
  - Section III's and Table III's two clauses the coded procedure lacks (rule 2's slip zeroing, rule 7's refused turn);
  - the sim-to-real motor and Pico paragraphs;
  - limitations (1) and (3), the disclosure and the conclusion's "Next".
- The first fill (`a529248`) described opus-real-01 alone. It was held behind the markers until the rerun was in
  (`6c6d6a9`).

The three items of the old "also to update when the car's closed loop has run" list are done:
- Table II's footnote now says the closed-loop validator checked every move in simulation and on the car.
- Fig. 1's caption says the same of the dotted validator. The node stays dotted: the legend's "built, not used in the
  study" still holds.
- Section III's ROSA sentence already said "was planned ... but was not used" and needed no change; ROSA stays unbuilt.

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
(`tools/report_assets.py --slides`; the closed-loop keys `closedloop.<set>.*` were added on 2026-11-29).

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
2026-11-27: after filling Gemma 4; 2026-11-29: rows 6 and 7 filled with both closed-loop sets.
