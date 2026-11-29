# Floor check 2026-11-28 (new right motor). Scratch helpers. AI-assisted: Claude Opus 5.5 via Claude Code, 2026-11-28.
cd ~/Projects/en665715-beaconmind
S=~/bm-scratch; OUT=${OUT:-$S/floor2-$(date +%H%M%S).log}
mv1() {  # move name [args]; prints one line; returns 1 unless result is done
  local o; o=$(bash course-project/tools/car.sh move "$@" --i-am-at-the-car 2>&1)
  local line; line=$(printf "%s" "$o" | python3 -c "
import sys, json
t = sys.stdin.read(); i = t.find(\"{\")
try:
    d = json.loads(t[i:]); r = d.get(\"result\", {}); g = d.get(\"diag\", {})
    print(\"%s %s fwd=%+.4f dyaw=%+.2f L=%s R=%s dur=%.2f peak=%.3f\" % (r.get(\"result\"), r.get(\"reason\"), r.get(\"achieved_forward_m\") or 0, r.get(\"gyro_dyaw_deg\") or 0, r.get(\"enc_left_ticks\"), r.get(\"enc_right_ticks\"), r.get(\"duration_s\") or 0, g.get(\"peak_speed_mps\") or 0))
except Exception as e:
    print(\"UNPARSED \" + t[-300:].replace(chr(10), \" \"))")
  echo "MOVE $* -> $line" | tee -a $OUT
  case "$line" in done*) return 0;; *) return 1;; esac
}
meas() { echo "MEAS $1 $(/usr/bin/python3 $S/tagmeas.py 10 1.5)" | tee -a $OUT; }
