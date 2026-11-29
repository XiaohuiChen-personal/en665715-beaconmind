# Closed-loop Opus episodes on the car (opus-real-02, room prompt): the coded procedure replayed on Opus's observations

Batch `opus-real-02` (config 65098a5eafa3, real car: True); 2 episodes, 123 steps; world `configs/arenas/real-room.json` (sha12 35572d7656f3); configs/dv-real.json sha12 ea2cd23f9186 (differs from the frozen file in reject_range_above_m, sigma_bearing_deg, sigma_range_a_m, sigma_range_b_per_m).

**Exploratory, not pre-registered.** The pre-registration reports the real logs descriptively, as the sim-to-real gap (evidence/M4/M4.T1/prereg.md section 6), and the end-circle value below was chosen after the data; these are descriptive tables, with no test and no verdict.

## Final-position error against the end circle (the truth used first; exploratory)

The end circle is the full circle the batch turns where the episode ended: 8 to 14 tags solved on their own geometry, not through the tracker. When the episode ended by DONE no move followed the agent's last report, so the circle measured that very pose (the manifest's `end_fix.pose`, in the map frame of the episode's start). n counts the episodes that have one; cm, heading in degrees. The heading column is not a result: the circle solves its starting heading from views placed by the odometry's own turns, which slip too; `logged truth off` below shows how far the batch's tracked truth sits from the circle, in position and heading.

| Arm | n | median | IQR | min | max | median heading error (deg) |
| --- | --- | --- | --- | --- | --- | --- |
| B0 | 2 | 28.3 | 24.5 to 32.1 | 20.8 | 35.8 | 14.1 |
| B2 | 2 | 5.8 | 5.0 to 6.5 | 4.3 | 7.2 | 5.0 |
| procedure | 2 | 5.8 | 5.1 to 6.5 | 4.4 | 7.2 | 5.0 |

Per episode (cm). `end circle`: tags, rms of its tag residuals, its stated sigma; `logged truth off`: the batch's tracked truth at the last step minus the circle (cm, degrees):

| Episode | Scenario | Steps | end circle | logged truth off | B0 | B2 | procedure |
| --- | --- | --- | --- | --- | --- | --- | --- |
| opus-real-02 ep01-a1 | S1 | 59 | 8 tags, rms 3.1, sigma 3.2 | 4.5, -5.1 deg | 20.8 | 7.2 | 7.2 |
| opus-real-02 ep02-a1 | S2 | 64 | 14 tags, rms 2.3, sigma 2.3 | 8.0, -5.4 deg | 35.8 | 4.3 | 4.4 |

## Against the last step's truth (tracker-dependent; exploratory)

The batch's own truth at the last step: the pose it tracks, odometry between tag fixes blended by inverse variance (PoseTracker: 5 % odometry sigma, plus the slip sigma the batch ran with), with its stated sigma. Without a slip sigma it is overconfident northward on this carpet. The batches' trackers: opus-real-02: slip sigma 0.30 + 0.00 x north per metre. The second table recomputes it offline from the logged rows, recomputed with `tools/recompute_truth.py` (slip sigma 0.30 + 0.00 x north per metre of forward move).

| Truth | Arm | n | median | IQR | min | max | median heading error (deg) |
| --- | --- | --- | --- | --- | --- | --- | --- |
| logged | B0 | 2 | 24.5 | 20.4 to 28.6 | 16.3 | 32.6 | 8.8 |
| logged | B2 | 2 | 5.8 | 4.8 to 6.8 | 3.9 | 7.8 | 0.4 |
| logged | procedure | 2 | 6.3 | 5.1 to 7.6 | 3.9 | 8.8 | 0.6 |
| recomputed | B0 | 2 | 24.5 | 20.4 to 28.6 | 16.3 | 32.6 |  |
| recomputed | B2 | 2 | 5.8 | 4.8 to 6.8 | 3.9 | 7.8 |  |
| recomputed | procedure | 2 | 6.3 | 5.1 to 7.6 | 3.9 | 8.8 |  |

Per episode (cm; each cell: against the logged truth / against the recomputed truth):

| Episode | logged sigma / recomputed sigma | B0 | B2 | procedure |
| --- | --- | --- | --- | --- |
| opus-real-02 ep01-a1 | 5.0 / 5.0 | 16.3 / 16.3 | 3.9 / 3.9 | 3.9 / 3.9 |
| opus-real-02 ep02-a1 | 5.0 / 5.0 | 32.6 / 32.6 | 7.8 / 7.8 | 8.8 / 8.8 |

## Runs

Replayed steps (of the logs' steps), valid reports, harness fallbacks, repaired reports, step errors, `move` calls (the replay rule wants 0), cost, seconds per step.

| Arm | steps | valid | fallbacks | repaired | errors | move calls | cost (US$) | mean s/step | p95 s/step |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| procedure | 123 of 123 | 123 | 0 | 0 | 0 | 0 | 0.00 | 0.0 | 0.0 |

Not replayed: opus-real-02 ep03-a1 (did not end normally: {'code': 'episode_wall_clock', 'detail': 'episode running 3603 s, cap 3600 s', 'time_utc': '2026-11-29T09:20:13Z', 'safety': True})
