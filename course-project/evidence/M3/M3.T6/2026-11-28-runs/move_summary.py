"""One line per car_move.py move result (stand test 2026-11-28; read from stdin). Scratch, AI-assisted: Claude Opus 5.5
via Claude Code, 2026-11-28."""
import json,sys
t=sys.stdin.read(); i=t.find("{")
if i<0: print(t); sys.exit()
d=json.loads(t[i:]); r=d["result"]; g=d.get("diag") or {}
print("%-13s %-8s reason=%s dur=%.2fs fwd=%.4f L=%+d R=%+d gyro=%.1f peak=%.3f rt=%.3f stall=%s lost=%s" % (r.get("schema","")[:0]+d["command"]["action"], r["result"], r.get("reason"), r.get("duration_s") or 0, r.get("achieved_forward_m") or 0, r.get("enc_left_ticks") or 0, r.get("enc_right_ticks") or 0, r.get("gyro_dyaw_deg") or 0, g.get("peak_speed_mps") or 0, g.get("round_trip_s") or 0, r.get("stall"), g.get("lost_samples")))
