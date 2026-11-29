"""Axle pose from one tagmeas.py line: least squares on the bias-corrected ranges, heading from the bearings
(the method of evidence/M3/M3.T6/floor-check-runs/floor_analysis.py), plus the full resection for comparison.
usage: pose2.py "<json>" [guess_x guess_y]. Scratch, 2026-11-28. AI-assisted: Claude Opus 5.5 via Claude Code."""
import json, math, sys, os
repo = os.path.expanduser("~/Projects/en665715-beaconmind/course-project")
sys.path.insert(0, os.path.join(repo, "beaconmind", "src"))
from beaconmind.car import resection as R
world = json.load(open(os.path.join(repo, "configs/arenas/real-room.json")))
TAGS = {}
for t in world["tags"]: TAGS.setdefault(t["id"], []).append(t)
BIAS_A, BIAS_B, BEAR_BIAS = 0.00492, -0.01658, -0.077
def tag_for(tid, guess, rng):
    return min(TAGS[tid], key=lambda t: abs(math.hypot(t["x_m"] - guess[0], t["y_m"] - guess[1]) - rng))
def fix(meas, guess):
    dets = [(int(k), v["range_m"], v["bearing_deg"]) for k, v in meas["tags"].items() if int(k) in TAGS]
    pts = [(tag_for(i, guess, r), r - (BIAS_A + BIAS_B * r), b - BEAR_BIAS) for i, r, b in dets]
    x, y = guess
    for _ in range(50):
        a = b_ = c = g0 = g1 = 0.0
        for t, r, _b in pts:
            dx, dy = x - t["x_m"], y - t["y_m"]; d = math.hypot(dx, dy); gx, gy = dx / d, dy / d; res = d - r
            a += gx * gx; b_ += gx * gy; c += gy * gy; g0 += gx * res; g1 += gy * res
        det = a * c - b_ * b_
        if abs(det) < 1e-12: break
        sx = (c * g0 - b_ * g1) / det; sy = (-b_ * g0 + a * g1) / det
        x, y = x - sx, y - sy
        if math.hypot(sx, sy) < 1e-7: break
    rms = math.sqrt(sum((math.hypot(x - t["x_m"], y - t["y_m"]) - r) ** 2 for t, r, _ in pts) / len(pts))
    heads = [math.degrees(math.atan2(t["y_m"] - y, t["x_m"] - x)) - b for t, _r, b in pts]
    th = heads[0] + sum(R.wrap_deg(h - heads[0]) for h in heads) / len(heads)
    full = R.resect([{"pose": None, "detections": [{"id": i, "range_m": r - (BIAS_A + BIAS_B * r), "bearing_deg": b - BEAR_BIAS} for i, r, b in dets]}],
                    world["tags"], prior={"x_m": x, "y_m": y, "theta_deg": th}, sigma_a_m=0.0063, sigma_b=0.017, rms_max_m=1.0, prior_gate_m=1.0, prior_gate_deg=45.0)
    return {"x": x, "y": y, "th": R.wrap_deg(th), "rms": rms, "spread": max(abs(R.wrap_deg(h - th)) for h in heads),
            "uids": [t["uid"] for t, _, _ in pts], "full": full.get("pose") if full.get("ok") else full.get("why")}
if __name__ == "__main__":
    m = json.loads(sys.argv[1]); g = (float(sys.argv[2]), float(sys.argv[3])) if len(sys.argv) > 3 else (2.37, 2.5)
    p = fix(m, g); print(json.dumps(p, default=str))
