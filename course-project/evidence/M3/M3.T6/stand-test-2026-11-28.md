# Stand test (wheels up) after the new right motor, 2026-11-28 (README section 5.0 and 5.1; plan tasks M3.T6, M3.T7)

Session `20261128-213153-stand-test-new-right-motor` on the Spark (recorder on throughout, 21:31:53 to about 21:46
CST); operator Xiaohui Chen (fitted the new right motor, switched the batteries, watched the wheels); the moves, the
STOP key (sent through tmux) and the deadman were run by the lead agent (Claude). Pico firmware `buildK2s_b5ab4159`
(static address; the chip was not re-read), drive map 0.25 / 0.33, the 4 × AA motor pack fitted on 2026-11-25.
Numbers from the printed move results (`terminal/` of the session), the move logs (`moves/*.jsonl`) and the bag, by
the readers in `2026-11-28-runs/` (`stand_an.py`, `move_summary.py`) and `stand-test-runs/stopan.py`; outputs beside
them. No frame of the session is in the repository.

AI-assisted: Claude Opus 5.5 via Claude Code, 2026-11-28: ran the moves and wrote this record.

**Result: pass (S1 to S7), and the new right wheel started from rest on every command: 29 of 29 moves, both wheels
counting within 64 ms (left) and 55 ms (right) of the duty going on, 0 firmware assists, 0 cut-offs.** With the old
motor (2026-11-25, after 12:52) the right wheel did not start in 3 of 6 and then 4 of 7 moves. S8 (stall) not run.

## Before the motor battery (5.0)

**The Pico was not on the network at first.** The Spark's radio had been in use by other work (not this project)
until 21:13; the access point came back at 21:14:02 and the camera joined two seconds later, but the Pico made no join
attempt in the next 17 minutes (the known stuck state after a failed join at boot). Xiaohui switched the motor battery
off and replugged the Pico's USB at the power bank; it answered at 21:31:34 and the micro-ROS session was up at once.

| Step | What | Result |
| --- | --- | --- |
| 1 | `car_net.sh status`, agent, relay | access point up (channel 11), camera 10.42.0.89; micro-ROS agent and camera relay started by Claude |
| 2 | recorder | session above; car and camera answered the start checks |
| 3 | STOP program | tmux `bm-stop` from 21:26, before the first move; heartbeat fresh |
| 4 | `car.sh state` (`terminal/01-state-motor-off.log`) | telemetry 0.012 s old, armed, IMU ready, clock ok, `layout_error` null, latch null, STOP program alive, recorder set; `boots` 0, `sessions` 1, `cutoffs` 0, not locked, VSYS minimum 4.68 V; drive map 0.46 / 0.215 (the firmware default after the restart) |
| 5 | `set-map 0.25 0.33 --i-am-at-the-car` | `the car reports drive map [0.25, 0.33]` |
| 6 | `move FORWARD_10` without the flag | `refused: a real move needs --i-am-at-the-car`, nothing sent |

## Wheels up (5.1)

Encoder scales of `car.json` at the time (left 19,385, right 19,804 of the old motor; the floor check then replaced
the right one).

| # | Move | Result | Counts L / R | Pass |
| --- | --- | --- | --- | --- |
| S1 | `FORWARD_10` | `done`, 0.0937 m | +1,715 / +1,959 | yes |
| S2 | `FORWARD_25` × 3 | `done`; 0.2440, 0.2463, 0.2422 m; peak 0.139–0.141 m/s; round trip 0.021–0.043 s; no lost samples | +4,393 / +5,175; +4,349 / +5,312; +4,218 / +5,283 | yes |
| S3 | `BACKWARD_10 --prev-forward 0.10` | `done`, −0.0956 m | −1,614 / −2,139 | yes |
| S4 | `TURN_LEFT_30` | `timeout` 5.33 s (the stand result) | −6,492 / +8,584 | yes |
| S5 | `TURN_RIGHT_30` | `timeout` 5.31 s | +6,442 / −8,998 | yes |
| S6 | STOP key during `FORWARD_25` | see below | | yes |
| S7 | Ctrl+C, then the container killed, each during `FORWARD_25` | see below | | yes |
| — | repeated starts: 5 × (`FORWARD_10`, `BACKWARD_10 --prev-forward <achieved>`), 4 × (`TURN_LEFT_30`, `TURN_RIGHT_30`) | straights all `done` (forward 0.0887–0.0960, back −0.0840 to −0.0905 m), turns all `timeout` | every move both wheels | yes |

On the stand the wheels are now nearly balanced: in the turns the right wheel counts about 1.3 to 1.5 times the left
(old motor on 2026-11-25: about 2). Over the session the right wheel's counts per stand turn rose from 8,584 to
9,336–9,744 (the left stayed at 6,200–6,500): the free speed of a new motor rising as it runs in, by Claude's guess;
not a fault, and the floor check below shows no trend.

### S6: the STOP key (also M3.T13 steps 4 to 6)

The first try came too late: the move's container started more slowly than the timer allowed, so SPACE arrived
after the move had ended `done` (0.2441 m). It still checked M3.T13 step 5: with the latch set (`operator STOP
(key)`, `by: bm_stop`) a `move FORWARD_10 --i-am-at-the-car` was refused, nothing sent; the latch was then cleared
under Xiaohui's name with Xiaohui at the car. Second try, SPACE 0.9 s after the move's log appeared: the move ended
`link_lost` / `estop` at 0.1112 m of 0.25; bag: first zero command +0.000 s, the car's duty 0 at **+0.016 s**, the
wheels still at **+0.123 s** (128 and 193 counts after the key, about 7 and 10 mm). Limit `estop_max_s` 0.2 s: met.

### S7: the deadman

- **Ctrl+C** (in a tmux window, 0.9 s into the move): the executor ended the move 0.02 s later (`link_lost`,
  `interrupted`); bag: first zero command +0.020 s, duty 0 at **+0.051 s**, wheels still at **+0.135 s**; latch
  `a move ended link_lost (interrupted)`, `by: executor`; cleared under Xiaohui's name.
- **The move's container killed** (`docker kill`, nothing sent zeros): the last command reached the bag 0.044 s
  before the kill, no zero command after it; duty 0 at **+0.483 s**, wheels still at **+0.589 s** after the kill,
  that is 0.53 and 0.63 s after the last command: the firmware's 0.5 s command timeout, as on 2026-11-25 (0.57 to
  0.62 s). No latch (the process that would set it was gone).

## After the moves

`car.sh state` (`terminal/37-state-after.log`): `boots` 0, `sessions` 1, `uptime_ms` 793,834, `cutoffs` 0, not
locked, `lost_samples` 0, `imu_fails` 0, VSYS minimum 4.66 V, latch null. Firmware `buildK2s_b5ab4159` behaved as
expected in everything this test exercises (join after a power cycle, telemetry, arm, drive map, motion, STOP,
command timeout). Its 60-minute stay-up check is in `floor-check-2026-11-28.md`.
