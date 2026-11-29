# Closed-loop Claude Opus 5.5 episodes on the real car, 2026-11-29 (M3.T18; work list 3.5; report rows 6 and 7)

Claude Opus 5.5 chose every move of three exploration episodes per batch (S1, S2, S4). The validator and the batch
runner's guard checked each move. The runner is described in
[`../../M3.T12/batch-runner/README.md`](../../M3.T12/batch-runner/README.md), and the runs in `course-project/CONTEXT.md`,
entry 2026-11-28.

There are two sets, one per batch, analysed by the same script:

| Set | Batch | Prompt | Rehearsal (R1) | Role in the report |
| --- | --- | --- | --- | --- |
| `prompt30` | `opus-real-02` (config `65098a5eafa3`, the rerun), 2026-11-29 01:26 to 03:20 CST, recorder `20261129-012602-batch-opus-real-02` | the room variant (`807e29927b2b`): rule 3 at **3.0 m**, as in the real-log replays and the simulated closed loop | **none**: the author's decision, to save cost and time; a deviation from R1 | **primary** |
| `prompt20` | `opus-real-01` (config `ce1e244b17f2`, code `a4a8505`), 2026-11-28 23:58 to 01:04 CST | the study prompt v3.3 (`d0b75b25a86e`): rule 3 rejects detections beyond **2.0 m**; a launch error (deviation 3 below) | `opus-real-01-dry`, `opus-real-01-dry-ep3` | supplementary |

Both batches ran the same starts (S1, S2, S4), the same other arguments, the new right motor and the Pico firmware
`buildK2s_b5ab4159`. opus-real-02 started from one camera look (session `20261129-012536-locate-before-opus-real-02`;
initial pose 2.24, 2.63, −91.5°).

**This is descriptive only.** n = 3 per set, nothing was pre-registered, and no test, interval or verdict is drawn.
- Every number below is computed by [`closed_loop_car.py`](closed_loop_car.py). It writes [`result.json`](result.json)
  and [`result.md`](result.md) (one section per set, then the sets side by side by start) and prints `result.md`.
- The one exception is the procedure replays ([`procedure-replay-prompt30.md`](procedure-replay-prompt30.md) and
  [`procedure-replay-prompt20.md`](procedure-replay-prompt20.md), each with its `.json`), written by
  `tools/real_replay.py analyze`.
- The report's numbers are the keys `closedloop.<set>.*` (`tools/report_assets.py`).

## The numbers (set prompt30, `opus-real-02`, the primary set)

| | ep01 | ep02 | ep03 |
| --- | --- | --- | --- |
| Start | S1 | S2 | S4 |
| How it ended | **DONE** (step 59) | **DONE** (step 64) | **halted at the 60-minute episode cap** (`episode_wall_clock`, 3,603 s), step 132, still exploring |
| Steps / moves executed | 59 / 58 | 64 / 63 | 132 / 130 |
| Refused `move` calls / emergency stops / fallbacks / ASKs | 0 / 0 / 0 / 0 | 0 / 0 / 0 / 0 | 0 / 0 / 0 / 0 |
| **Final position error, end circle** (primary) | **7.2 cm** | **4.3 cm** | **none**: the halt came before an end circle |
| Final position / heading error, tracked truth (secondary) | 3.9 cm / 0.6° | 7.8 cm / 0.2° | 10.0 cm / 2.6° |
| B0 (dead reckoning on the same odometry): end circle / tracked | 20.8 / 16.3 cm | 35.8 / 32.6 cm | — / 49.3 cm |
| End circle: tags, rms, stated sigma; tracked truth − circle | 8, 3.1 cm, 3.2 cm; 4.5 cm | 14, 2.3 cm, 2.3 cm; 8.0 cm | — |
| Tracked truth at the last step: sigma, steps since a fix | 5.0 cm, 0 (a tag fix) | 5.0 cm, 2 | 5.0 cm, 3 |
| Decision latency per step: median (min–max) | 20.3 s (6.8–26.6) | 21.2 s (10.6–26.9) | 21.8 s (8.7–35.9) |
| Step cycle: median (min–max) | 23.2 s (9.5–29.6) | 24.4 s (13.1–30.7) | 24.6 s (11.2–38.4) |
| Cost | US$4.86 | US$5.40 | US$11.62 |
| Final map: entries / confirmed / within 0.30 m / phantoms (of 20 tags) | 14 / 12 / 14 / 0 | 14 / 14 / 14 / 0 | 19 / 18 / 17 / **2** |
| Pose sources of the reports | beacon fix 9, position fix 9, odometry 40, prior kept 1 | beacon fix 12, position fix 19, odometry 33 | beacon fix 21, position fix 39, odometry 70, prior kept 2 |
| Decision = the coded procedure's on the same input | 59 of 59 | 64 of 64 | 131 of 131 |
| Estimation-tool F1 against the procedure's calls | 1.00 | 0.99 | 0.99 |
| Detections / of them 2.0–3.0 m (used) | 70 / 17 (17) | 95 / 28 (28) | 170 / 80 (78) |
| The coded procedure replayed on the same observations, vs end circle | 7.2 cm | 4.4 cm | not replayed (did not end normally) |

**All three episodes:**
- 2 of 3 ended with DONE;
- 255 steps and 251 moves; no refused `move` call, no emergency stop, no fallback, no ASK;
- US$21.87, equal to the batch's spend ledger (the 578 "moves sent" include the transits and circles);
- decision latency median 21.3 s (6.8–35.9; p95 28.2); step cycle median 24.4 s (9.5–38.4; p95 31.0).

**How ep03 ended.**
- The batch's limit on an episode's wall-clock time (`--episode-minutes`, default 60, which includes the transit and
  the start circle) fired at 3,603 s, during step 130.
- The turn Opus had just called was then refused by the executor (`executor_refused`): the only move not run.
- At the next observation (row 131) the latch ended the episode without asking the model: `agent_called: false`, the
  previous report carried forward, 0 s.
- That row is left out of the latency and of the procedure comparison. Its final error (10.0 cm against the tracked
  truth) is that carried-forward report against the tracked pose, with no motion in between.
- This is a run limit, not a fault: no stall, contact or link loss, and the episode was still exploring (19 map
  entries). The cap halts the batch and sets the latch as a safety halt does.
- No end circle was turned, so ep03 has no end-circle truth.

**With the room prompt, Opus reproduced the coded procedure.** It made the procedure's decision at every one of the
254 steps compared, its estimation tool calls matched the procedure's with F1 0.99–1.00 (0.79–0.94 with the study
prompt, whose 2.0 m rule rejects what the procedure accepts), and the procedure replayed on its observations ended
within 0.2 cm of it on ep01 and ep02 (7.2 and 4.4 cm against 7.2 and 4.3). Its steps took longer than in the
study-prompt set (median 21.3 against 15.1 s), and it had more detections (335 against 148 over the set); the sets are
unpaired, so neither difference is attributed to the prompt.

## The sets side by side (by start)

| Start | prompt30 (room prompt, primary) | prompt20 (study prompt, supplementary) |
| --- | --- | --- |
| S1 | DONE, 59 steps; 7.2 cm (end circle) / 3.9 cm (tracked); B0 20.8 cm; US$4.86 | DONE, 55 steps; 9.1 / 5.2 cm; B0 15.8 cm; US$3.83 |
| S2 | DONE, 64 steps; 4.3 / 7.8 cm; B0 35.8 cm; US$5.40 | asked for help, `no_progress` after 46 steps; no end circle / 8.0 cm; US$3.03 |
| S4 | halted at the 60-minute cap after 132 steps; no end circle / 10.0 cm; US$11.62 | DONE, 43 steps; 23.0 / 16.0 cm; B0 37.0 cm; US$1.86 |
| Detections 2.0–3.0 m | 125 of 335, 123 used | 54 of 148, all rejected |
| Set cost | US$21.87 | US$8.72 (rehearsals US$16.22) |

These are not paired: each set drove its own paths, from the poses its transits reached, an hour apart.

## The numbers (set prompt20, `opus-real-01`, supplementary)

| | ep01 | ep02 | ep03 |
| --- | --- | --- | --- |
| Start | S1 | S2 | S4 |
| How it ended | **DONE** (step 55) | **`no_progress`** after two ASKs (step 46) | **DONE** (step 43) |
| Steps / moves executed | 55 / 54 | 46 / 43 | 43 / 42 |
| Refused `move` calls / emergency stops / fallbacks | 0 / 0 / 0 | 0 / 0 / 0 | 0 / 0 / 0 |
| ASK decisions | 0 | 2 (steps 44, 45) | 0 |
| Steps on which the safety flags allowed no move | 0 | 3 (steps 43–45) | 0 |
| **Final position error, end circle** (primary) | **9.1 cm** | **none**: no end circle (below) | **23.0 cm** |
| Final position / heading error, tracked truth (secondary) | 5.2 cm / 0.6° | 8.0 cm / 1.2° | 16.0 cm / 3.5° |
| B0 (dead reckoning on the same odometry): end circle / tracked | 15.8 / 7.9 cm | — / 24.5 cm | 37.0 / 31.7 cm |
| End circle: tags, rms, stated sigma | 8, 3.1 cm, 2.8 cm | — | 7, 4.1 cm, 4.3 cm |
| Tracked truth at the last step: sigma, steps since a fix; minus the end circle | 5.0 cm, 0 (a tag fix); 8.5 cm | 9.0 cm, 3; — | 5.0 cm, 2; 7.7 cm |
| Decision latency per step: median (min–max) | 16.8 s (7.2–25.8) | 16.9 s (8.3–23.6) | 10.3 s (7.2–17.8) |
| Step cycle, one sensing to the next: median (min–max) | 19.7 s (9.7–30.1) | 19.5 s (10.7–28.1) | 12.9 s (9.7–20.3) |
| Cost | US$3.83 | US$3.03 | US$1.86 |
| Final map: entries / confirmed / within 0.30 m of a surveyed tag of the same ID / phantoms (of 20 tags) | 10 / 10 / 10 / 0 | 10 / 7 / 10 / 0 | 2 / 2 / 2 / 0 |
| Map RMSE over the correct entries | 8.3 cm | 11.1 cm | 19.0 cm |
| Pose sources of the 55 / 46 / 43 reports | beacon fix 4, position fix 7, odometry 43, prior kept 1 | beacon fix 3, position fix 4, odometry 39 | position fix 1, odometry 41, prior kept 1 |
| Detections seen / beyond the prompt's 2.0 m limit (all rejected by Opus) | 60 / 11 | 56 / 18 | 32 / 25 |

**All three episodes:**
- 2 of 3 ended with DONE;
- 144 steps and 139 moves; no refused `move` call, no emergency stop, no fallback, no invalid report;
- 2 ASKs;
- US$8.72, equal to the batch's spend ledger. The 426 "moves sent" in the batch summary include the transits and
  the full circles, which the batch runner drives without the model;
- decision latency median 15.1 s (7.2–25.8; p95 22.3); step cycle median 17.9 s (9.7–30.1; p95 25.0).

The truths, as in the B2 analysis:
- **The end circle** is the primary truth. It is the full circle the batch turns where the episode ended (the
  manifest's `end_fix.pose`, in the episode's map frame). It is used only when the episode ended by DONE, so that no
  move ran after the last report.
- **The tracked truth** at the last step is secondary and depends on the tracker. Recomputed offline by
  `tools/recompute_truth.py` at the batch's slip sigma (0.3 per m), it equals the logged truth within 0.05 mm in
  every episode, as it should.
- **Headings.** The end circle's heading is not a reference: it comes from views placed by turns that slip. The
  tracked heading sits 6.0° and 8.4° clockwise of it in prompt20's circles and 5.1° and 5.4° in prompt30's (3–7° in the
  nine B2 circles). So headings are given only against the tracked truth.

## Same definitions as the real B2 analysis, and what does not carry over

The same code paths as [`../../M3.T19/real-2026-11-25/`](../../M3.T19/real-2026-11-25/README.md):
- `real_replay.episode_to_obslog` for the conversion;
- `real_replay.independent_truths` (`end_circle_truth`, `recompute_with_tool`) for the truths;
- `real_replay.final_errors` for the errors. Its "B2" column is the live driver's own estimate, so here it is Opus's
  last `estimate_pose`. B0 is dead reckoning on the episode's own odometry.
- The batch's own end-of-episode figure (`final_pose_error`: 0.05, 0.08 and 0.16 m) is checked to equal the error
  against the tracked truth.

The counts (moves, refused `move` calls, emergency stops, fallbacks), the map scores, the tool-call agreement and
the procedure's decision agreement come from `metrics.closed_loop.summarize`. This is the simulated closed loop's
summary (`evidence/M2/M2.T7/closed-loop/`), run under `configs/dv-real.json` as the batch ran.

What does not carry over:
- **No paired coded procedure on the car.** In the B2 set the arms replayed the same logs. Here Opus drove its own
  paths, so there is no B2 estimate on the same steps.
  - The free stand-in is the coded procedure **replayed** on Opus's observations and moves, with the real runs'
    design values (3.0 m range limit): `tools/real_replay.py run --provider procedure`, then `analyze`
    ([`procedure-replay-prompt20.md`](procedure-replay-prompt20.md)).
  - It ended 9.1 cm (ep01) and **41.5 cm** (ep03) from the end circle, against Opus's 9.1 and 23.0 cm.
  - ep02 is not converted by `convert_batch`, because it did not end normally.
  - The analysis tool's "B2" column there is again the live driver, Opus.
- **No association scores.** On the car the detections carry no true tag, so `summarize`'s association precision
  and recall and "tags ever detected" are not defined. They are left out for the car's episodes.
- **The map is scored in the episode's map frame.** That frame is anchored on the start circle, whose own error
  enters the map RMSE. The scoring is C10.3: an entry counts if a surveyed tag of the same ID is within 0.30 m.
- **Latency.** In the replays the per-step time was measured under shared load (three episodes at once). Here it is
  one episode at a time, the time a step's model turns and tool calls took (`seconds`). The step cycle adds the
  move, the settling and the sensing.

## R1 (set prompt20 only; prompt30 was not rehearsed): each car episode against its rehearsal

The rehearsals ran in the batch runner's simulated car with the same starts, agent, prompt, tools and arguments
(rule R1):
- `opus-real-01-dry` (config `a732d07f6ad2`) rehearsed all three starts;
- `opus-real-01-dry-ep3` (`8beea7e19fae`) rehearsed S4 again from the pose where the car was put down before
  episode 3.

| Car episode | Rehearsal | Ended (car / rehearsal) | Steps | Final error vs end circle, cm | vs tracked truth, cm | Rehearsal vs the simulator's own pose, cm | B0 vs end circle, cm | Cost US$ |
| --- | --- | --- | --- | --- | --- | --- | --- | --- |
| ep01 S1 | dry ep01 | DONE / DONE | 55 / 54 | 9.1 / 2.7 | 5.2 / 2.5 | 2.8 | 15.8 / 0.8 | 3.83 / 3.71 |
| ep02 S2 | dry ep02 | `no_progress` / DONE | 46 / 120 | — / 1.8 | 8.0 / 1.3 | 1.6 | — / 2.4 | 3.03 / 9.00 |
| ep03 S4 | dry-ep3 ep01 (same start pose) | DONE / DONE | 43 / 42 | 23.0 / — (its end circle was blended with the tracked pose, so it is not a truth) | 16.0 / 1.8 | 2.0 | 37.0 / — | 1.86 / 1.71 |
| ep03 S4 | dry ep03 | DONE / DONE | 43 / 43 | 23.0 / 2.0 | 16.0 / 1.9 | 1.9 | 37.0 / 1.6 | 1.86 / 1.80 |

**Outcome and steps.**
- S1 and S4 matched their rehearsals in outcome and to within one step.
- S2 did not. On the car the episode ended at step 46, 0.37 m from the 295 cm wall (the tracked pose), with no move
  allowed. The rehearsal ran 120 steps to DONE and ended 0.61 m from that wall.

**Final error.**
- On the car it was larger: 9.1 against 2.7 cm (S1) and 23.0 against 2.0 cm (S4) from the end circles.
- In every rehearsal, dead reckoning ended within 2.3 cm of the simulator's own pose (tags over odometry 1.00 over each
  episode). On the car it was 15.8 and 37.0 cm from the end circles, and tags over odometry was 1.14 (ep01) and 0.66
  (ep03) over the episode.
- The rehearsal's simulated car has no scale error and no carpet slip (batch README, "Dry run"). So it checks the
  logic, the guard and the bookkeeping, not the accuracy the car reaches. This is the same gap as the B2 room
  rehearsal's (report V-G).

**The range limit.** It was the same on both sides: Opus rejected every detection beyond 2.0 m in the rehearsals
too, 88 of 243 in all.

## Context: the real B2 episodes from the same starts (2026-11-25; not paired)

These ran on other paths, with the old right motor and the earlier firmware
([`../../M3.T19/real-2026-11-25/result.json`](../../M3.T19/real-2026-11-25/result.json)). Live B2 against its end
circle:

| Start | B2 episodes |
| --- | --- |
| S1 | 83 steps, 3.6 cm; 56 steps, 1.3 cm; 56 steps, 8.6 cm |
| S2 | 62 steps, 13.5 cm; 81 steps, no circle |
| S4 | 132 steps, 23.2 cm; 80 steps, 7.2 cm |

## What happened in each episode

**ep01 (S1, filmed for the demo).**
- The start pose was reached within 0.06 m and 11° (14-tag start circle).
- Opus ran three scans (five forward moves between them), mapped 10 tags, all confirmed and all within 0.30 m of
  their surveyed place, and declared DONE after two scans in a row added no beacon.
- Its last report was a two-beacon position fix, and the tracked truth at that step was itself a tag fix. The two
  invalid tool calls were `fix_pose` calls with no matched confirmed beacon, which the tool refuses.

**ep02 (S2).**
- After a leg on the 180° map heading, Opus began scan 3 with one left turn.
- At steps 43–45 the batch's safety flags allowed no move at all: no forward or backward move, no turn, no scan. The
  tracked pose was 0.37 m from the 295 cm wall, near the entrance corner.
- Opus ended the leg without moving (step 43), then decided ASK twice. Its note at step 45 reads: "I picked the
  30 deg sector again, but I cannot turn or back up, so I ended the leg without moving and am asking (stuck 3)".
  This is the prompt's rule for a refused turn: back up if allowed, else end the leg with NONE and add one to
  `stuck`, and ASK once `stuck` is already 1 or more (rule 7, "Refused turn", the same in both prompt variants).
- Nobody answers an ASK in an unattended batch. After 3 steps without a move the harness ended the episode
  (`no_progress`, harness/closed_loop.py).
- Then the batch's end circle was refused by its own guard ("TURN_LEFT_30 refused: the sweep circle is 0.19 m from
  the edge of the driving area, need 0.19 m") and the batch halted (`guard_blocked`, a safety halt). There was no
  contact and no stall.
- So **ep02 has no end-circle truth**. Its only truth is the tracked pose: sigma 9.0 cm, 3 steps after the last fix.
- The coded procedure does not have that rule. On the two ASK steps, the frozen procedure's decision step
  (`kinsim_lite.decide_step`), run on the same input, gives TURN_LEFT_30, a move the flags did not allow: its turn
  toward a leg's heading does not check `turn_allowed`, since turns were always allowed in the simulator. At step 43
  it reaches a branch it does not implement. These two are the only ones of the three episodes' 143 compared
  decisions where the procedure would decide otherwise (`procedure_agreement`; step 43 is not compared).

**ep03 (S4), a resume.**
- After the halt Xiaohui chose to continue. He lifted the car to the floor-check spot, and one camera look located
  it (session `20261129-003827-locate-before-ep3`: 4 tags, 2.25, 2.73, −88.5°).
- S4 was rehearsed from that pose (`opus-real-01-dry-ep3`, DONE after 42 steps). The halt and the latch were
  cleared under his name (`HALT.LATCH.cleared.jsonl`, 06:46:32 UTC).
- The batch resumed with `--initial-pose 2.25,2.73,-88.5` (recorder `20261129-004646-batch-opus-real-01`). The
  batch's own first circle (18 tags) put the car 0.07 m from the camera look, and the transit and the 10-tag start
  circle reached S4 within 0.11 m and 6°.
- In this corner, with the fewest tags, 25 of its 32 detections were beyond 2.0 m. Opus rejected all of them, so 11
  of the 18 steps with detections had none it would use.
- It made one position fix in 43 steps (41 odometry-only reports), mapped 2 tags, and declared DONE after two scans
  with nothing new.
- Its 23.0 cm is the largest error of the three. The coded procedure, replayed on the same observations with the
  3.0 m limit, ended 41.5 cm from the circle. So on this one episode, using the far detections as the procedure does
  would not have ended nearer the circle.

## Deviations (the report's deviations 7 and 13 to 16, and V-G)

1. **New right motor, scale from the counts and the gyro** (report deviation 13). The right motor was replaced after the nine B2 episodes, so the Opus
   episodes ran on a new right motor. Its encoder scale is 19,804 → 19,425 counts per m. It was measured from the
   wall-tag ranges and the gyro, with the unchanged left wheel's tape value as the reference, not with tape
   ([`../../M3.T6/floor-check-2026-11-28.md`](../../M3.T6/floor-check-2026-11-28.md), F4). The stand test with the new
   motor passed ([`../../M3.T6/stand-test-2026-11-28.md`](../../M3.T6/stand-test-2026-11-28.md)).
2. **Firmware** (report deviation 7). Both Opus batches ran after the flash of 2026-11-25 at 12:52 (`buildK2s_b5ab4159`,
   static address); the B2 episodes ran before it, on `buildK2a_d485d7ab`.
   - **This is inferred, not read from the chip.** The chip publishes no build id and was not re-read, and no reflash
     since is recorded (`CONTEXT.md`). The recorder's session README prints `buildK2a_d485d7ab` in its firmware field;
     that field was `record_session.sh`'s stale default (`BM_PICO_BUILD`). The stand test of 2026-11-28 records K2s.
   - **The car's own telemetry** (`backend/steps.jsonl`, `car_state`, at every step of both sets): `boots` 0 and one
     micro-ROS session throughout. The uptime runs continuously from 2.5 h at opus-real-01's first step to 5.8 h
     (20,926,114 ms) at opus-real-02's last, matching the wall clock across the gap between the batches. So the Pico
     did not reboot from before the first batch to the end of the second. The 61-minute reading of 2026-11-28
     (floor-check record, prose only) is an earlier check.
3. **The study prompt, not the room prompt, in opus-real-01 (prompt20)** (report deviation 14).
   - The batches (real, both rehearsals and the smoke test) ran `prompts/robot_system_prompt_v3.3.txt`, whose rule 3
     rejects detections beyond 2.0 m. `tools/car_batch.py` defaults `--prompt` to it, and the arguments gave none.
   - The design values were the real runs' (`configs/dv-real.json`, 3.0 m) and `--max-range` was 3.0, so detections
     from 2.0 to 3.0 m reached Opus.
   - The simulated closed loop (report V-G) and the real-log replays used the room variant (3.0 m).
   - The prompt is not written in the manifest, but it is part of the config hash. `prompt_of()` in the script
     rebuilds `BatchRunner.config` from each manifest's parameters with each prompt's sha12. The study prompt
     (`d0b75b25a86e`) reproduces all four configs (`ce1e244b17f2`, `a732d07f6ad2`, `8beea7e19fae`, `157eeeb8602f`);
     the room prompt (`807e29927b2b`) reproduces none.
   - Opus's notes say the same (ep03 step 38: "I rejected all four tags because each was 2.70-2.83 m away, past the
     2.0 m limit").
   - On the car it rejected all 54 of the 148 detections beyond 2.0 m, and in the rehearsals all 88 of 243.
     Because the rehearsals had the same prompt, R1 holds for that set.
   - Xiaohui chose to rerun the three episodes with the room prompt: opus-real-02, whose config hash reproduces with
     the room prompt (`807e29927b2b`). It is the primary set.
4. **prompt20 ep02 has no end circle** (above; report V-G).
5. **prompt20 ep03 was resumed after a guard halt, with the car moved by Xiaohui** (above; report V-G). opus-real-02
   also started where Xiaohui had put the car, located by one camera look (report IV-D, item 3). Before it, a dry start
   check (`opus-real-02-startcheck-b2`, simulated car, 0 moves) had refused the pose near where opus-real-01 left the
   car (1.09, 4.38 m): `guard_blocked`, 0.25 m around the sweep circle where the first circle needs 0.65 m. Its start pose came from the
   batch's own circles, as for every episode. The first circle of the resumed run started from the camera look, not
   from a taped pose.
6. **No R1 rehearsal for opus-real-02 (prompt30)** (report deviation 15). Xiaohui's decision, to save cost and time ("skip the rehearsal
   ... to avoid extra cost and time"). Its episodes have no simulated counterpart; the prompt20 rehearsal ran the
   other prompt.
7. **opus-real-02 ep03 ended by the 60-minute episode cap** (report deviation 16), a run limit set before the batches, not a fault of the car
   or the agent; no end circle (above).

## What is not established, and what not to conclude

- **n = 3 per set, one model, one room, one night.** No comparison here is a test, and nothing orders Opus against the coded
  procedure on the car. There is no paired procedure episode, and the replayed procedure saw Opus's moves.
- **Not that the 2.0 m limit caused prompt20 ep03's error.** Replayed with 3.0 m, the procedure ended farther off on
  that episode. A room-prompt run from the same pose was not made: the rerun's S4 started elsewhere and was stopped by
  the episode cap.
- **Not that the prompt decided how S2 ended.** prompt20's S2 ended asking for help and prompt30's ended with DONE, but
  each set drove its own path from the pose its transit reached, an hour apart (n = 1 each, unpaired). The refused-turn
  rule is the same in both prompts.
- **The end circle is not independent ground truth.** It shares the camera, the tags and the world file with Opus's
  estimates, its ranges read 1.2–1.7 % short, and nothing checks it (as in the B2 analysis).
- **ep02 says nothing about accuracy at the end** beyond the tracked truth. Its result is the ending: asked twice,
  ended by the harness.

## Files

- `closed_loop_car.py`: the analysis (Python 3.10+, the repository's `beaconmind` package).
  `python3 course-project/evidence/M3/M3.T18/closed-loop-2026-11-29/closed_loop_car.py --data <data root> [--set ...]`.
  - The data root holds `batches/opus-real-01`, `batches/opus-real-01-dry`, `batches/opus-real-01-dry-ep3` and
    `batches/opus-real-02`. For the move logs it also holds the recorder sessions `real/20261128-235828-batch-opus-real-01`,
    `real/20261129-004646-batch-opus-real-01` and `real/20261129-012602-batch-opus-real-02` (their `moves/` folders).
    On the Spark it is `course-project/data`, git-ignored.
  - On the Mac it ran on `course-project/data/m3t18`: copies taken by `tar` over ssh, without the phone video and the
    bags. Checked by sha256 against the Spark on 2026-11-29: every `*.json*` file (JSON and JSONL, found by `find -name
    '*.json*'`) of `opus-real-01`, `-01-dry`, `-01-dry-ep3` and `opus-smoke-20261128` (73 files), then of
    `opus-real-02` (24 files). `result.json` keeps each manifest's and seed log's sha12 under `inputs`.
- `result.json`, `result.md`: its output. Per set it also holds the move logs' results (`car_moves`: 426 and 578
  moves, all `done`, none flagged stalled or bumped), the Pico's telemetry over the episodes (`pico`: `boots` 0, one
  micro-ROS session, uptime continuous across both batches, 5.8 h at the end), each episode's steps where the frozen
  procedure decides otherwise (`procedure_departures`) and its slip-flagged steps.
- `procedure-replay-<set>.json`, `.md`, `procedure-run-<set>.json`: the coded procedure replayed on each set's
  DONE episodes (prompt20: ep01 and ep03).
  - Commands (here for prompt20, with `real-02` and `prompt30` for the other set):
    `real_replay.py convert --batch <data root>/batches/opus-real-01 --out
    course-project/data/real-replay/opus-real-01/obslogs`, then `run --provider procedure ... --cap-usd 0.01`, then
    `analyze ... --batches <data root>/batches --out .../procedure-replay-prompt20`.
  - The run rows stay in `course-project/data/real-replay/opus-real-01/` on the Mac (git-ignored).

AI-assisted: Claude Opus 5.5 via Claude Code, 2026-11-29: wrote the analysis, ran it and the procedure replay on
copies of the batch folders, and wrote this record; made the analysis per set for the rerun.
