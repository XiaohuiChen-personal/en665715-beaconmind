# Placeholders in the report (2026-11-18; updated 2026-11-29)

Every `\pending{...}` in `Chen-Project-Report.tex` prints in red as **[PENDING: ...]**. List them with
`python3 course-project/tools/report_assets.py --pending` (2 today, one per row below). To fill one: add the numbers to
`tools/report_assets.py` from the evidence file (so they stay generated), replace the `\pending{}` with prose that
uses `\bmnum{...}`, rebuild, and delete the row here. Xiaohui found no page limit on Canvas (2026-11-24). The report
is 17 pages with the two placeholders; the draft fill for opus-real-01 alone made it 18. Keep it tight anyway: every
page is read by a grader.

| # | Where | What goes there | Evidence that will supply it | Work-list item |
| --- | --- | --- | --- | --- |
| 6 | V-G, "Closed loop on the car" | The closed-loop Opus 5.5 episodes on the car: missions completed, steps, moves refused, emergency stops, ASKs, final-position error against the end circle (S2 of opus-real-01 has none), step latency, cost. **Primary set prompt30** = `opus-real-02`, the rerun with the room prompt, running since 01:26 CST 2026-11-29, with **no R1 rehearsal**: the author's decision, to be stated as a deviation from R1. **Supplementary set prompt20** = `opus-real-01`, which ran the study prompt (deviation 14), with its rehearsal comparison and the dropped-detection count. | `evidence/M3/M3.T18/closed-loop-2026-11-29/result.json` (one set per batch) and `procedure-replay-<set>.json`; keys `closedloop.<set>.*` | 3.5 |
| 7 | VI, end | What the closed-loop car episodes showed; also the abstract's last sentence and contribution 4's count | row 6 | — |

**The closed-loop fill is on hold (the lead, 2026-11-29).**
- The first fill (`a529248`) described opus-real-01 alone. It went back behind the two markers the same night, once
  the rerun was decided.
- Its draft for the prompt20 set (abstract sentence, V-G paragraph, conclusion) is in git at `a529248`, with the
  keys since renamed from `closed-loop.ep1.*` to `closedloop.prompt20.s1.*` (ep2 → s2, ep3 → s4).
- To fill:
  1. Copy opus-real-02 to the data root.
  2. Run `closed_loop_car.py` (both sets; it writes a side-by-side table).
  3. Run the procedure replay for prompt30 (README "Files").
  4. Rebuild the assets and write rows 6 and 7 for prompt30 first, prompt20 as the supplementary set.
  5. Update deviation 14 (the rerun), IV-D ("except for the first closed-loop batch") and the sim-to-real motor and
     Pico sentences ("the first closed-loop batch"), and add the R1 deviation for opus-real-02.

Kept from the first fill, because it holds for either set:
- deviations 7 (the firmware's 61-minute run), 8, 13 (the new right motor, its scale by wall tags and gyro, not tape)
  and 14 (opus-real-01 ran the study prompt, found from the batch's config hash);
- Section III's and Table III's two clauses the coded procedure lacks (rule 2's slip zeroing, rule 7's refused turn);
- RQ3's tense and IV-D's procedure;
- the sim-to-real motor and Pico paragraphs, limitations (1) and (3), the disclosure and the conclusion's "Next".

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
- **Length (review finding 27).** The report is 17 pages (18 with the closed loop filled) against the first-draft guide of 6–8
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
2026-11-27: after filling Gemma 4; 2026-11-29: rows 6 and 7 filled, then held for the rerun.
