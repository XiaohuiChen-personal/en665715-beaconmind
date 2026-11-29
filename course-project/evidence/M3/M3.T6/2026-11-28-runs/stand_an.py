"""Per-move start delays, assists, cut-offs, and STOP timing from a session moves/ folder (read-only)."""
import json, os, sys, glob
d = sys.argv[1]
latch_t = [float(x) for x in sys.argv[2:]]
for f in sorted(glob.glob(os.path.join(d, "move_*.jsonl"))):
    rows = [json.loads(l) for l in open(f) if l.strip()]
    h = rows[0]; off = h["t_unix"] - h["t_monotonic"]
    tel = [r for r in rows if r.get("ev") == "tel"]
    res = next((r for r in rows if r.get("ev") in ("result", "end")), None)
    cmd = [r for r in rows if r.get("ev") in ("cmd", "send")]
    if not tel: print(os.path.basename(f), "no tel"); continue
    l0, r0 = tel[0]["l"], tel[0]["r"]
    t_drive = next((t["t_rx"] for t in tel if max(abs(x) for x in t["duty"]) > 0), None)
    tl = next((t["t_rx"] for t in tel if t["l"] != l0), None)
    tr = next((t["t_rx"] for t in tel if t["r"] != r0), None)
    ms = lambda a: "%4.0f" % ((a - t_drive) * 1000) if (a and t_drive) else "  --"
    print("%-12s duty_on->L %s ms  ->R %s ms  dL=%+6d dR=%+6d  assists %d..%d  cut %d..%d  maxduty L %.3f R %.3f" % (
        h["cmd"]["action"], ms(tl), ms(tr), tel[-1]["l"] - l0, tel[-1]["r"] - r0,
        tel[0]["assists"], tel[-1]["assists"], tel[0]["cut"], tel[-1]["cut"],
        max(abs(t["duty"][0]) for t in tel), max(abs(t["duty"][1]) for t in tel)), os.path.basename(f)[5:20])
    for lt in latch_t:
        m = lt - off
        if tel[0]["t_rx"] < m < tel[-1]["t_rx"] + 1:
            after = [t for t in tel if t["t_rx"] >= m]
            z = next((t["t_rx"] for t in after if t["duty"] == [0.0, 0.0]), None)
            last = None; prev = None
            for t in tel:
                if prev and (t["l"], t["r"]) != prev: last = t["t_rx"]
                prev = (t["l"], t["r"])
            print("   STOP at mono %.3f: duty 0 at +%.3f s, wheels last moved at +%.3f s" % (m, z - m if z else -1, last - m if last else -1))
