"""Floor check 2026-11-28: the right wheel's encoder scale pooled over the southward straights (runs A, V, A2).

Two routes. (1) Left wheel as the reference: the left motor was not changed, so its tape-measured 19385 counts/m
holds; for a no-slip differential drive the right wheel travelled (left counts / 19385) + track * turn (gyro), so
right scale = right counts / that. Needs only the counts and the gyro. (2) Tag distance: the axle arc by the wall-tag
ranges (floor2_an.py), wheel distances arc -/+ track/2 * turn. Per run and pooled.
usage: floor2_pool.py A.log V.log A2.log   (start guesses as in the floor check)
Scratch, AI-assisted: Claude Opus 5.5 via Claude Code, 2026-11-28.
"""
import os
import re
import subprocess
import sys

TRACK, SL0, SR_OLD = 0.1335, 19385.0, 19804.0
HERE = os.path.dirname(os.path.abspath(__file__))
GUESS = {0: ("2.37", "2.8"), 1: ("2.45", "1.87"), 2: ("2.0", "2.3")}
tot = {"L": 0, "R": 0, "turn": 0.0, "arc": 0.0}
print("%-6s %8s %8s %8s %9s | %10s | %10s %10s" % ("run", "L", "R", "turn", "arc(tags)", "R (left-ref)", "L (tags)", "R (tags)"))
for i, log in enumerate(sys.argv[1:4]):
    out = subprocess.run([sys.executable, os.path.join(HERE, "floor2_an.py"), log, *GUESS[i]],
                         capture_output=True, text=True, check=True).stdout
    m = re.search(r"TOTAL arc ([0-9.]+) m over \d+ moves, turn ([0-9.+-]+) deg \(gyro\).*counts L (\d+) R (\d+)", out)
    arc, turn, L, R = float(m.group(1)), float(m.group(2)), int(m.group(3)), int(m.group(4))
    th = turn * 3.141592653589793 / 180.0
    ref = R / (L / SL0 + TRACK * th)
    print("%-6s %8d %8d %8.2f %9.4f | %10.0f | %10.0f %10.0f" % (os.path.basename(log)[7:-4], L, R, turn, arc, ref,
          L / (arc - TRACK * th / 2), R / (arc + TRACK * th / 2)))
    tot["L"] += L
    tot["R"] += R
    tot["turn"] += th
    tot["arc"] += arc
L, R, th, arc = tot["L"], tot["R"], tot["turn"], tot["arc"]
ref = R / (L / SL0 + TRACK * th)
print("%-6s %8d %8d %8.2f %9.4f | %10.0f | %10.0f %10.0f" % ("pooled", L, R, th * 57.29577951308232, arc, ref,
      L / (arc - TRACK * th / 2), R / (arc + TRACK * th / 2)))
r_new = round(ref)
odo_new = (L / SL0 + R / r_new) / 2
odo_old = (L / SL0 + R / SR_OLD) / 2
print("odometry over the pooled straights: %.4f m at L %.0f / R %d, %.4f m at the old R %.0f; tags %.4f m "
      "(tags / odometry %.4f new, %.4f old)" % (odo_new, SL0, r_new, odo_old, SR_OLD, arc, arc / odo_new, arc / odo_old))
