"""Floor check 2026-11-28 (new right motor): encoder scales from the wall-tag ranges, no tape.

Positions: least squares on the bias-corrected ranges (pose2.fix, the method of
evidence/M3/M3.T6/floor-check-runs/floor_analysis.py). Distance: the displacement along the w295 wall normal (the
direction the ranges fix to millimetres), divided by the cosine between each move's chord (heading by the tags at
the first measurement, then the gyro) and that normal; arc length from the chord with the gyro's turn. Wheel
distances d -/+ (track/2) * turn.
usage: floor2_an.py LOG [guess_x guess_y]  (a start guess near the first position resolves duplicate tag IDs)
Scratch, AI-assisted: Claude Opus 5.5 via Claude Code, 2026-11-28.
"""
import json
import math
import os
import re
import statistics
import sys

sys.path.insert(0, os.path.expanduser("~/bm-scratch"))
import pose2  # noqa: E402

log = sys.argv[1]
TRACK, SL0, SR0 = 0.1335, 19385.0, 19804.0
U = math.radians(91.7 - 180.0)                  # direction toward the 295 cm wall
u = (math.cos(U), math.sin(U))
meas, moves = [], []
for line in open(log):
    m = re.match(r"MEAS (\S+) (\{.*\})", line.strip())
    if m:
        meas.append((m.group(1), json.loads(m.group(2)), list(moves)))
        moves.clear()
        continue
    m = re.match(r"MOVE (\S+).*-> (\S+).*fwd=([+-][0-9.]+) dyaw=([+-][0-9.]+) L=(-?\d+) R=(-?\d+)", line.strip())
    if m:
        moves.append({"a": m.group(1), "res": m.group(2), "fwd": float(m.group(3)), "dyaw": float(m.group(4)),
                      "L": int(m.group(5)), "R": int(m.group(6))})

g = (float(sys.argv[2]), float(sys.argv[3])) if len(sys.argv) > 3 else (2.37, 2.8)
P = []
for name, mm, mv in meas:
    p = pose2.fix(mm, g)
    g = (p["x"], p["y"])
    p["name"], p["moves"] = name, mv
    P.append(p)
    full = p["full"]
    print("%-9s %-24s axle (%.4f, %.4f) th %8.2f  rms %.4f  spread %.2f  resect %s" % (
        name, ",".join(p["uids"]), p["x"], p["y"], p["th"], p["rms"], p["spread"],
        "(%.3f, %.3f, %.2f)" % (full["x_m"], full["y_m"], full["theta_deg"]) if isinstance(full, dict) else full))

th = P[0]["th"]
D = 0.0
SL = SR = 0
TURN = 0.0
rows = []
for a, b in zip(P, P[1:]):
    if len(b["moves"]) != 1 or b["moves"][0]["a"] != "FORWARD_25":
        continue
    mv = b["moves"][0]
    dth = mv["dyaw"]
    phi = th + dth / 2.0
    along = (b["x"] - a["x"]) * u[0] + (b["y"] - a["y"]) * u[1]
    alpha = math.radians(phi) - U
    chord = along / math.cos(alpha)
    h = math.radians(dth) / 2.0
    d = chord / (math.sin(h) / h if h else 1.0)
    odo = (mv["L"] / SL0 + mv["R"] / SR0) / 2.0
    th_tags = pose2.R.wrap_deg(b["th"] - a["th"])
    rows.append((d, odo))
    print("  %-7s along %.4f  chord vs normal %+5.2f deg  arc %.4f | odometry at car.json %.4f (printed %.4f) "
          "ratio %.4f | turn gyro %+.2f tags %+.2f | L %d R %d" % (
              b["name"], along, math.degrees(alpha), d, odo, mv["fwd"], d / odo, dth, th_tags, mv["L"], mv["R"]))
    D += d
    SL += mv["L"]
    SR += mv["R"]
    TURN += math.radians(dth)
    th += dth

sl = D - TRACK * TURN / 2
sr = D + TRACK * TURN / 2
ratios = [d / o for d, o in rows]
print("TOTAL arc %.4f m over %d moves, turn %.2f deg (gyro) %.2f (tags first->last), counts L %d R %d" % (
    D, len(rows), math.degrees(TURN), pose2.R.wrap_deg(P[-1]["th"] - P[0]["th"]), SL, SR))
print("wheel distances L %.4f R %.4f -> scales L %.0f  R %.0f counts/m  (car.json L %.0f R %.0f)" % (
    sl, sr, SL / sl, SR / sr, SL0, SR0))
if len(ratios) > 1:
    print("per-move arc/odometry ratios %s  mean %.4f  sd %.4f  se %.4f" % (
        ["%.4f" % x for x in ratios], statistics.mean(ratios), statistics.stdev(ratios),
        statistics.stdev(ratios) / math.sqrt(len(ratios))))
print("left wheel as the reference (L = %.0f): right = %.0f counts/m" % (SL0, SR / (SL / SL0 + TRACK * TURN)))
r0 = meas[0][1]["tags"].get("23")
r1 = meas[-1][1]["tags"].get("23")
if r0 and r1:
    c = lambda r: r - (0.00492 - 0.01658 * r)  # noqa: E731
    print("T03 range %.4f -> %.4f (bias-corrected change %.4f m), bearing %+.2f -> %+.2f" % (
        r0["range_m"], r1["range_m"], c(r0["range_m"]) - c(r1["range_m"]), r0["bearing_deg"], r1["bearing_deg"]))
