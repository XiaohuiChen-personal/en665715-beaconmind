# Floor check after the new right motor, 2026-11-28 (README section 5.2; work list 2.8; plan task M3.T8)

Session `20261128-214749-floor-check-new-right-motor` on the Spark (recorder on throughout, 21:47:49 to 22:11:52
CST); operator Xiaohui Chen, who placed the car and switched the batteries; every move and measurement by the lead
agent (Claude). Same Pico boot, drive map and motor pack as the stand test of the same evening
(`stand-test-2026-11-28.md`). **No tape (Xiaohui, 2026-11-28: "I do not want to do measurements again. I just want to
put the car on the floor and you handle the rest"):** every distance and heading is from the camera and the surveyed
wall tags (`configs/arenas/real-room.json`) and the gyro. The runners, their logs and the analysis are in
`2026-11-28-runs/` (`floor2*.sh`, `floor2-*.log`, `pose2.py`, `floor2_an.py`, `floor2_pool.py`, outputs `*-output.txt`).

AI-assisted: Claude Opus 5.5 via Claude Code, 2026-11-28: ran the check, wrote the analysis and this record.

**Result: F1, F3, F5 pass; F2 marginal on the return leg (as on 2026-11-25); F4 replaced the right wheel's encoder
scale in `configs/car.json`: 19,804 → 19,425 counts per metre (commit `cc6acd5`; `fd327ee` had 19,328 from the first
straight alone). The left wheel's 19,385 is kept.** Straights turn the car 2.78° left on average per `FORWARD_25`
(16 moves, 1.96 to 3.50°; 3.41° with the old motor). Every powered move started both wheels (within 98 ms), with no
firmware assist or cut-off.

## Method: tag ranges instead of tape

`tagmeas.py` (2026-11-25) takes the median range and bearing of each tag over 10 frames, 1.5 s after a move. The axle
position is the least-squares fit of the bias-corrected ranges (the tag pilot's bias: true = measured − (0.00492 −
0.01658 r)), the heading from the bearings there (`pose2.py`, the method of `floor-check-runs/floor_analysis.py`). The
car drove toward the 295 cm wall (T03 ahead, five tags on it), so the well-measured direction, along the lines of
sight, is the direction of travel. Each move's axle arc is its displacement along the wall normal divided by the
cosine between its chord (heading by the tags at the run's first measurement, then the gyro) and that normal. Wheel
distances: arc ∓ (track 0.1335 m / 2) × gyro turn.

**Two routes to the right wheel's scale.** (1) The **left wheel as the reference**: its motor was not replaced, so its
tape-measured 19,385 counts/m holds, and for a differential drive the right wheel travelled (left counts / 19,385) +
track × turn; this needs only the counts and the gyro. (2) The **tag distance** for both wheels. The tag distance
alone gives the left wheel 19,267 pooled (0.6 % below its tape value, inside the tape's 1 %), which is the check that
the method holds.

## Attempt 1: the motor battery was off

The first `FORWARD_25` (21:57:34) ended `stalled` / `firmware_cutoff`: duty 0.59 on both wheels, then six firmware
start kicks at 0.80, not one count on either wheel, the gyro still. Xiaohui had not switched the motor battery on
after placing the car; with it on, the same move ran at once. This put the firmware's cut-off counter at 1 for the
rest of the session (it locks the wheels at 3 in a row); not locked.

## F1 and F4: straights toward the wall (runs A, V, A2)

Start (F0, five tags, range rms 12 mm): axle (2.341, 2.860) m, heading −91.8°, 2.79 m from the wall. Run **A**: four
`FORWARD_25` from F0. Run **V** (after `fd327ee`, with the scale of run A alone): two more. Then part B and F5 (below),
a transit back north (six turns, six `FORWARD_25`, six turns), one `TURN_RIGHT_30`, and run **A2**: four
`FORWARD_25` from (2.032, 2.303), heading −89.6°.

| Run, move | Arc by the tags, m | Odometry at 19,385 / 19,425, m | Difference | Gyro turn | Turn by tags |
| --- | --- | --- | --- | --- | --- |
| A F1.1 | 0.2479 | 0.2487 | +0.8 mm | +3.08 | +2.71 |
| A F1.2 | 0.2549 | 0.2471 | −7.8 mm | +2.45 | +2.57 |
| A F1.3 | 0.2436 | 0.2477 | +4.1 mm | +2.36 | +2.46 |
| A F1.4 | 0.2453 | 0.2452 | −0.1 mm | +2.08 | +1.90 |
| V 1 | 0.2434 | 0.2465 | +3.1 mm | +3.07 | +3.20 |
| V 2 | 0.2333 | 0.2373 | +4.0 mm | +3.14 | +2.86 |
| A2 1 | 0.2612 | 0.2471 | −14.1 mm | +2.48 | +3.29 |
| A2 2 | 0.2437 | 0.2435 | −0.2 mm | +3.50 | +3.20 |
| A2 3 | 0.2450 | 0.2443 | −0.7 mm | +2.18 | +2.10 |
| A2 4 | 0.2491 | 0.2452 | −3.9 mm | +2.59 | +2.78 |

The largest difference (A2 1) starts from the run's first fix, the weakest of the run (range rms 8 mm, tags at 2.2 to
2.4 m); run A's start fix is the same kind (12 mm). F1 pass: every move `done`; every arc within 2 cm of 0.25 m
(0.233 to 0.261 m); the odometry at the final scales within 1 cm of the tags on 9 of 10 moves; heading change under
6° (1.9 to 3.5°).

**The scale** (`floor2_pool-output.txt`):

| Run | Counts L / R | Gyro turn | Arc by tags | Right, left as reference | Left / right by tag distance |
| --- | --- | --- | --- | --- | --- |
| A | 18,986 / 19,385 | 9.97° | 0.9917 m | 19,334 | 19,372 / 19,321 |
| V | 9,172 / 9,603 | 6.21° | 0.4767 m | 19,694 | 19,537 / 19,844 |
| A2 | 18,776 / 19,261 | 10.75° | 0.9990 m | 19,384 | 19,033 / 19,042 |
| pooled | 46,934 / 48,249 | 26.93° | 2.4674 m | **19,425** | 19,267 / 19,309 |

The runs disagree by about 2 % because the two wheels slip differently on this carpet from one straight to the next:
the encoders' own turn is 8.8° against the gyro's 10.0° in run A and 9.5° against 6.2° in run V (both at equal
scales). One straight cannot fix the right wheel to better than that, which is why `fd327ee` (run A alone, 19,328)
was replaced by the pooled value. Written: **19,425 ± 230 counts/m** (the runs' scatter, standard error about 120,
with the left reference's own 1 %). F4 criterion (ratio 0.97 to 1.03): tags over odometry over the pooled straights
1.006 at 19,385 / 19,425; at the old 19,804 it would have been 1.016, also inside, so the old value was not far off.
Both routes put the new motor about 2 % below the old one.

## F2: `FORWARD_10` then `BACKWARD_10 --prev-forward <achieved>`, three times (at the scale of `fd327ee`)

Forward printed 0.0930, 0.0936, 0.0942 m (pass: 0.10 within 1.5 cm). Return: the counts leave the car 0.6 to 0.7 cm
ahead per cycle, the tags see it 1.7 to 2.2 cm nearer the wall per cycle (positions 1.406 → 1.384 → 1.367 → 1.346 m
along the wall normal, two tags each): **marginal**, the same creep as on 2026-11-25 (1.8 to 3.0 cm), probably slip
when the direction reverses. Little depends on it (B2 offers `BACKWARD_10` only after a `FORWARD_10`).

## F3: `TURN_LEFT_30` × 3, then `TURN_RIGHT_30` × 3

| Set | Each (gyro) | Sum: gyro / tags | Pass |
| --- | --- | --- | --- |
| left | +28.36, +29.94, +29.71 | +88.01 / +87.42 (one tag, T05, after the set; position from the fix before it) | yes (2.6° from 90; gyro 0.6° from the tag) |
| right | −28.42, −28.10, −31.91 | −88.43 / −87.8 (back to −78.25° from −77.89° by two tags) | yes |

The turns are still not quite in place (left −509 to −629, right +879 to +1,057 counts per turn; the odometry
reports the axle moving about 1 cm per 30°). All 19 turns on the floor were `done` at the lowest duty (0.341).

## F5: STOP on the floor

SPACE 0.9 s into a `FORWARD_25` (22:05:13 CST): latch `by: bm_stop`; bag: first zero command +0.000 s, duty 0 at
**+0.015 s**, wheels still at **+0.140 s**; 56 and 140 counts after the key (3 and 7 mm). The move ended
`link_lost` / `estop` at 0.1078 m. Pass. Latch cleared under Xiaohui's name.

## Northward slip, in passing

The transit's six northward `FORWARD_25` counted 1.47 m; the axle moved about 1.20 m (from the F5 end pose, by the
odometry from the last two-tag fix, to the next three-tag fix): a ratio of about 0.82, the carpet's northward slip
seen on 2026-11-25 (0.83 to 0.86). Rough (two turn sets in the path), but it says the slip is the floor, not the
motor, and `--slip-sigma 0.3` still fits.

## The Pico past 60 minutes on `buildK2s_b5ab4159`

The open item of 2026-11-25 (the longest run on K2s was then 13 minutes; K2a had dropped off at the DHCP lease's 60
minutes). From the power cycle at about 21:31 CST, `car.sh state` at 22:32:33 CST: `uptime_ms` 3,664,358, `boots` 0,
`sessions` 1 (no micro-ROS reconnection), telemetry fresh, `cutoffs` 1 (the battery-off move), not locked; 5 of 5
pings. The static address (no lease) held past the hour.

## Open

- The right wheel's scale rests on the left wheel's tape value and the gyro; a later batch's range check is its next
  test.
- F2's return creep, the turns' axle shift and the left drift stay as they are (README section 6).
