# Closed-loop Opus episodes on the car (opus-real-01): the coded procedure replayed on Opus's observations

Batch `opus-real-01` (config ce1e244b17f2, real car: True); 2 episodes, 98 steps; world `configs/arenas/real-room.json` (sha12 35572d7656f3); configs/dv-real.json sha12 ea2cd23f9186 (differs from the frozen file in reject_range_above_m, sigma_bearing_deg, sigma_range_a_m, sigma_range_b_per_m).

**Exploratory, not pre-registered.** The pre-registration reports the real logs descriptively, as the sim-to-real gap (evidence/M4/M4.T1/prereg.md section 6), and the end-circle value below was chosen after the data; these are descriptive tables, with no test and no verdict.

## Final-position error against the end circle (the truth used first; exploratory)

The end circle is the full circle the batch turns where the episode ended: 8 to 14 tags solved on their own geometry, not through the tracker. When the episode ended by DONE no move followed the agent's last report, so the circle measured that very pose (the manifest's `end_fix.pose`, in the map frame of the episode's start). n counts the episodes that have one; cm, heading in degrees. The heading column is not a result: the circle solves its starting heading from views placed by the odometry's own turns, which slip too; `logged truth off` below shows how far the batch's tracked truth sits from the circle, in position and heading.

| Arm | n | median | IQR | min | max | median heading error (deg) |
| --- | --- | --- | --- | --- | --- | --- |
| B0 | 2 | 26.4 | 21.1 to 31.7 | 15.8 | 37.0 | 11.5 |
| B2 | 2 | 16.1 | 12.6 to 19.6 | 9.1 | 23.0 | 8.6 |
| procedure | 2 | 25.3 | 17.2 to 33.4 | 9.1 | 41.5 | 8.6 |

Per episode (cm). `end circle`: tags, rms of its tag residuals, its stated sigma; `logged truth off`: the batch's tracked truth at the last step minus the circle (cm, degrees):

| Episode | Scenario | Steps | end circle | logged truth off | B0 | B2 | procedure |
| --- | --- | --- | --- | --- | --- | --- | --- |
| opus-real-01 ep01-a1 | S1 | 55 | 8 tags, rms 3.1, sigma 2.8 | 8.5, -6.0 deg | 15.8 | 9.1 | 9.1 |
| opus-real-01 ep03-a1 | S4 | 43 | 7 tags, rms 4.1, sigma 4.3 | 7.7, -8.4 deg | 37.0 | 23.0 | 41.5 |

## Against the last step's truth (tracker-dependent; exploratory)

The batch's own truth at the last step: the pose it tracks, odometry between tag fixes blended by inverse variance (PoseTracker: 5 % odometry sigma, plus the slip sigma the batch ran with), with its stated sigma. Without a slip sigma it is overconfident northward on this carpet. The batches' trackers: opus-real-01: slip sigma 0.30 + 0.00 x north per metre. The second table recomputes it offline from the logged rows, recomputed with `tools/recompute_truth.py` (slip sigma 0.30 + 0.00 x north per metre of forward move).

| Truth | Arm | n | median | IQR | min | max | median heading error (deg) |
| --- | --- | --- | --- | --- | --- | --- | --- |
| logged | B0 | 2 | 19.8 | 13.8 to 25.8 | 7.9 | 31.7 | 4.3 |
| logged | B2 | 2 | 10.6 | 7.9 to 13.3 | 5.2 | 16.0 | 2.0 |
| logged | procedure | 2 | 20.0 | 12.6 to 27.4 | 5.2 | 34.8 | 2.0 |
| recomputed | B0 | 2 | 19.8 | 13.8 to 25.8 | 7.9 | 31.7 |  |
| recomputed | B2 | 2 | 10.6 | 7.9 to 13.3 | 5.2 | 16.0 |  |
| recomputed | procedure | 2 | 20.0 | 12.6 to 27.4 | 5.2 | 34.8 |  |

Per episode (cm; each cell: against the logged truth / against the recomputed truth):

| Episode | logged sigma / recomputed sigma | B0 | B2 | procedure |
| --- | --- | --- | --- | --- |
| opus-real-01 ep01-a1 | 5.0 / 5.0 | 7.9 / 7.9 | 5.2 / 5.2 | 5.2 / 5.2 |
| opus-real-01 ep03-a1 | 5.0 / 5.0 | 31.7 / 31.7 | 16.0 / 16.0 | 34.8 / 34.8 |

## Runs

Replayed steps (of the logs' steps), valid reports, harness fallbacks, repaired reports, step errors, `move` calls (the replay rule wants 0), cost, seconds per step.

| Arm | steps | valid | fallbacks | repaired | errors | move calls | cost (US$) | mean s/step | p95 s/step |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| procedure | 98 of 98 | 98 | 0 | 0 | 0 | 0 | 0.00 | 0.0 | 0.0 |

Not replayed: opus-real-01 ep02-a1 (did not end normally: {'code': 'guard_blocked', 'detail': 'ep02-a1: end pose (scan 1): TURN_LEFT_30 refused (batch guard: turn: the sweep circle is 0.19 m from the edge of the driving area, need 0.19 m)', 'time_utc': '2026-11-29T06:36:03Z', 'safety': True})
