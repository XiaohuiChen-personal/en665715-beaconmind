#!/usr/bin/env python3
"""Report numbers, tables and the room figure, generated from the evidence files (plan/M5-report.md M5.T9, M5.T14).

The report never types a result by hand: every number of the main simulated study, the camera calibration and the
room layout is written here as \\bmnum{<key>} (report/generated/numbers.tex), and the results tables and the room
figure are written as LaTeX files in report/generated/. This tool only selects, formats, counts and sums values the
evidence already holds; it runs no test and fits nothing. Two transformations of frozen estimates are made and
named in the manifest: metres to centimetres, and exp(estimate + log 2) for H2's ratio to B1.

Sources (all under course-project/):
  evidence/M4/M4.T16/study_summary.json, study_per_seed.csv   the frozen analysis's output
  evidence/M4/M4.T16/judge_summary.txt                       the rubric summary (its JSON head)
  evidence/M4/M4.T16/error_sources.txt                       the post-hoc check on step kinds
  evidence/M4/M4.T16/results_summary.md                      run facts kept only there (timeouts, B2 - B0)
  evidence/M4/M4.T1/prereg.json, power.txt                   the freeze and the power table
  configs/camera.json, evidence/M1/M1.T7/distance-check.txt, evidence/M1/M1.T17/size-decision.md  the camera
  evidence/M3/M3.T10/layout-2/layout.json, coverage.txt      the 20-tag room layout and its coverage at the measured
                                                             field of view (layout/coverage.txt: the study arena)
  evidence/M2/M2.T7/closed-loop/runs-final/*/seed_3000.summary.json, run.json   the simulated closed-loop episodes
  evidence/M3/M3.T19/real-2026-11-25/result.json            the real-log replay (end circle, tracked truth, runs)
  evidence/M3/M3.T19/real-2026-11-25/stats.json             its exploratory paired differences (not pre-registered)
  evidence/M3/M3.T12/rehearsal-b2-tables.md                  the room rehearsal in simulation (B2, B0)
  evidence/M3/M3.T12/batch-runner/tape/split-output.txt      the range ratios by direction, on and off the tape line
  evidence/M3/M3.T13/smoke.md, evidence/M3/M3.T6/floor-check.md   the STOP on the car
  evidence/M1/M1.T8/fit-output.txt, configs/detector_noise.json   the tag pilot and the real-run noise model
  configs/arenas/real-room.json                              the mounted tags (the world file)
  evidence/M3/M3.T12/batch-runner/safety-flags/safety-flags-output.txt   the safety flags the agents saw on the car
  evidence/M3/M3.T18/closed-loop-2026-11-29/result.json, procedure-replay-<set>.json   the closed-loop Opus episodes
                                                             on the car per set, their rehearsals, the procedure replayed
  evidence/M3/M3.T6/floor-check-2026-11-28.md, configs/car.json   the new right motor's encoder scale, the Pico's uptime

Usage (repository root, any Python >= 3.10, standard library only):
  python3 course-project/tools/report_assets.py            write report/generated/
  python3 course-project/tools/report_assets.py --check    exit 1 if the files on disk differ from a fresh run
  python3 course-project/tools/report_assets.py --pending  list the \\pending{...} placeholders left in the report
  python3 course-project/tools/report_assets.py --slides   write the slides' inputs in course-project/slides/:
        numbers.json (the same numbers as plain text), outline.md (outline.template.md with every {{key}} filled
        in) and figures/*.png (the system sketch and the room, drawn with pdflatex and pdftoppm)

AI-assisted: Claude Fable 5.2 via Claude Code, 2026-11-18: wrote this generator for the report's study numbers,
and its --slides mode for the presentation outline.
AI-assisted: Claude Opus 5.5 via Claude Code, 2026-11-25: the real-car numbers (replay, rehearsal, slip, STOP, tag
pilot, mounted tags) and the room figure drawn as seen from above (it was mirrored).
AI-assisted: Claude Opus 5.5 via Claude Code, 2026-11-29: the closed-loop Opus episodes on the car (closedloop.<set>.*,
one key set per batch), the new right motor's scale and the Pico's uptime.
"""
import argparse
import csv
import decimal
import json
import math
import pathlib
import random
import re
import shutil
import statistics
import subprocess
import sys
import tempfile

ROOT = pathlib.Path(__file__).resolve().parents[1]
T16 = ROOT / "evidence" / "M4" / "M4.T16"
T1 = ROOT / "evidence" / "M4" / "M4.T1"
OUT = ROOT / "report" / "generated"
TEX = ROOT / "report" / "Chen-Project-Report.tex"
SLIDES = ROOT / "slides"
CLOSED = ROOT / "evidence" / "M2" / "M2.T7" / "closed-loop"
CLOSED_ARMS = {"b2": "b2", "claude-opus-5-5": "opus", "claude-fable-5-2": "fable"}
REAL = ROOT / "evidence" / "M3" / "M3.T19" / "real-2026-11-25"
REAL_ARMS = {"B0": "b0", "B2": "b2", "claude-opus-5-5": "opus", "qwen38-flash-xhigh": "qwen", "gemma4-26b": "gemma"}
CAR_CL = ROOT / "evidence" / "M3" / "M3.T18" / "closed-loop-2026-11-29"

ARMS = ["claude-opus-5-5", "qwen38-flash-xhigh", "gemma4-26b"]
KEY = {"claude-opus-5-5": "opus", "qwen38-flash-xhigh": "qwen", "gemma4-26b": "gemma", "B0": "b0", "B1": "b1",
       "B2": "b2"}
NAME = {"claude-opus-5-5": "Opus 5.5", "qwen38-flash-xhigh": "Qwen3.8", "gemma4-26b": "Gemma 4"}
HEADER = "% Generated by course-project/tools/report_assets.py from the evidence files; do not edit by hand.\n"
MINUS = "\\ensuremath{-}"


# ---------------------------------------------------------------- formatting
def num(v, nd):
    """Fixed decimals with a typographic minus; -0.0 prints as 0.0."""
    s = "%.*f" % (nd, v)
    if float(s) == 0:
        s = s.lstrip("-")
    return s.replace("-", MINUS)


def signed(v, nd):
    s = num(v, nd)
    return s if v < 0 or float("%.*f" % (nd, v)) == 0 else "+" + s


def half_up(v, nd):
    """Round a decimal as printed in its source file half up (36.15 -> 36.2), not as a binary float."""
    q = decimal.Decimal(1).scaleb(-nd)
    return str(decimal.Decimal(repr(v)).quantize(q, rounding=decimal.ROUND_HALF_UP))


def thousands(n):
    return "{:,}".format(int(round(n)))


def pval(p):
    """p-value: about 1 above 0.995, two significant figures down to 0.001, a power of ten below."""
    if p >= 0.995:
        return "\\ensuremath{\\approx}1.00"
    if p >= 0.001:
        return "%.2g" % p
    m, e = ("%.1e" % p).split("e")
    return "\\ensuremath{%s\\times10^{%d}}" % (m, int(e))


def grab(text, pattern, what):
    m = re.search(pattern, text, re.S)
    if not m:
        raise SystemExit("report_assets: cannot find %s (pattern %r)" % (what, pattern))
    return m.groups() if m.lastindex and m.lastindex > 1 else m.group(1)


# ---------------------------------------------------------------- loading
def load():
    summary = json.loads((T16 / "study_summary.json").read_text())
    with open(T16 / "study_per_seed.csv", newline="") as fh:
        rows = list(csv.DictReader(fh))
    jtxt = (T16 / "judge_summary.txt").read_text()
    judge = json.JSONDecoder().raw_decode(jtxt.lstrip())[0]
    return {
        "summary": summary, "rows": rows, "judge": judge,
        "errors": (T16 / "error_sources.txt").read_text(),
        "handoff": (T16 / "results_summary.md").read_text(),
        "prereg": json.loads((T1 / "prereg.json").read_text()),
        "power": (T1 / "power.txt").read_text(),
        "camera": json.loads((ROOT / "configs" / "camera.json").read_text()),
        "size": (ROOT / "evidence" / "M1" / "M1.T17" / "size-decision.md").read_text(),
        "distance": (ROOT / "evidence" / "M1" / "M1.T7" / "distance-check.txt").read_text(),
        "layout": json.loads((ROOT / "evidence" / "M3" / "M3.T10" / "layout-2" / "layout.json").read_text()),
        "coverage": (ROOT / "evidence" / "M3" / "M3.T10" / "layout" / "coverage.txt").read_text(),
        "coverage2": (ROOT / "evidence" / "M3" / "M3.T10" / "layout-2" / "coverage.txt").read_text(),
        "closed": {arm: json.loads((CLOSED / "runs-final" / arm / "seed_3000.summary.json").read_text())
                   for arm in CLOSED_ARMS},
        "closed_runs": {arm: json.loads((CLOSED / "runs-final" / arm / "run.json").read_text())
                        for arm in CLOSED_ARMS},
        "real": json.loads((REAL / "result.json").read_text()),
        "real_stats": json.loads((REAL / "stats.json").read_text()),
        "rehearsal": (ROOT / "evidence" / "M3" / "M3.T12" / "rehearsal-b2-tables.md").read_text(),
        "tape": (ROOT / "evidence" / "M3" / "M3.T12" / "batch-runner" / "tape" / "split-output.txt").read_text(),
        "stop": (ROOT / "evidence" / "M3" / "M3.T13" / "smoke.md").read_text(),
        "floor": (ROOT / "evidence" / "M3" / "M3.T6" / "floor-check.md").read_text(),
        "pilot": (ROOT / "evidence" / "M1" / "M1.T8" / "fit-output.txt").read_text(),
        "noise": json.loads((ROOT / "configs" / "detector_noise.json").read_text()),
        "world": json.loads((ROOT / "configs" / "arenas" / "real-room.json").read_text()),
        "flags": (ROOT / "evidence" / "M3" / "M3.T12" / "batch-runner" / "safety-flags" / "safety-flags-output.txt").read_text(),
        "pilot_summary": json.loads((ROOT / "evidence" / "M4" / "M4.T11" / "pilot_summary.json").read_text()),
        "car_cl": json.loads((CAR_CL / "result.json").read_text()),
        "car_cl_proc": {f.stem[len("procedure-replay-"):]: json.loads(f.read_text())
                        for f in sorted(CAR_CL.glob("procedure-replay-*.json"))},
        "floor2": (ROOT / "evidence" / "M3" / "M3.T6" / "floor-check-2026-11-28.md").read_text(),
        "car": json.loads((ROOT / "configs" / "car.json").read_text()),
    }


def walsh_median(d):
    """Hodges-Lehmann point estimate: the median of the Walsh averages (a cross-check of the hand-off only)."""
    w = [(d[i] + d[j]) / 2.0 for i in range(len(d)) for j in range(i, len(d))]
    return statistics.median(w)


# ---------------------------------------------------------------- numbers
def build_numbers(src):
    """Return {key: (LaTeX value, source note)}."""
    out = {}

    def put(key, value, source):
        if not re.fullmatch(r"[a-z0-9.-]+", key):
            raise SystemExit("report_assets: bad key %r" % key)
        if key in out:
            raise SystemExit("report_assets: duplicate key %r" % key)
        out[key] = (str(value), source)

    S, D = src["summary"], src["summary"]["descriptive"]
    per = S["per_seed"]
    seeds = sorted(per, key=int)
    js = "study_summary.json"

    # ---- design and run
    put("n.seeds", len(seeds), js + " seeds")
    put("seed.first", seeds[0], js)
    put("seed.last", seeds[-1], js)
    steps = [per[s]["n_steps"] for s in seeds]
    put("n.steps", thousands(sum(steps)), js + " per_seed n_steps, summed")
    put("steps.min", min(steps), js)
    put("steps.max", max(steps), js)
    tags = [per[s]["n_tags"] for s in seeds]
    put("tags.min", min(tags), js + " per_seed n_tags")
    put("tags.max", max(tags), js)
    put("frozen.commit", src["prereg"]["git_commit_short"], "prereg.json git_commit_short")
    put("frozen.files", len(src["prereg"]["files"]), "prereg.json files")
    put("status", S["status"], js + " status")
    if S["status"] != "confirmatory" or S["status_reasons"] or S["missing_steps"]:
        raise SystemExit("report_assets: the analysis is not a clean confirmatory run; rewrite the report text")
    put("sesoi.cm", num(S["sesoi_m"] * 100, 0), js + " sesoi_m")
    put("alpha", "%.2f" % S["alpha"], js)
    for lib in ("python", "numpy", "scipy"):
        put("ver." + lib, S["versions"][lib], js + " versions")
    env = src["prereg"]["environment"]
    put("ver.gtsam", env["host_venv_packages"]["gtsam"], "prereg.json environment")
    put("ver.anthropic", env["container_packages"]["anthropic"], "prereg.json environment")
    put("ver.openai", env["container_packages"]["openai"], "prereg.json environment")
    put("cap.opus", src["prereg"]["design"]["opus_cap_usd"], "prereg.json design")
    put("cap.judge", src["prereg"]["design"]["judge_cap_usd"], "prereg.json design")
    for a in ARMS:
        put("workers." + KEY[a], src["prereg"]["design"]["workers"][a], "prereg.json design workers")
        put("tag." + KEY[a], src["prereg"]["config_tags"][a], "prereg.json config_tags")

    def total(arm, field):
        return sum(per[s][arm][field] for s in seeds)

    put("spend.opus", "%.2f" % total("claude-opus-5-5", "cost_usd"), js + " per_seed cost_usd, summed")
    h = src["handoff"]
    t = grab(h, r"\| (\d+) client timeouts \(3,600 s\) in (\d+) steps: (\d+) retried", "Gemma timeouts")
    put("timeouts.gemma", t[0], "results_summary.md run table")
    put("timeouts.gemma.steps", t[1], "results_summary.md run table")
    put("gemma.tokens-per-s", grab(h, r"median decoding rate was ([\d.]+) tokens/s", "Gemma decoding rate"),
        "results_summary.md notes at analysis time")
    put("gemma.cap-minutes", grab(h, r"output cap takes about (\d+) minutes", "Gemma cap time"),
        "results_summary.md notes at analysis time")
    fb = grab(h, r"\| 78 \((\d+) no parse, (\d+) output cap\)", "Gemma fallback kinds")
    put("fallbacks.gemma.noparse", fb[0], "results_summary.md run table")
    put("fallbacks.gemma.cap", fb[1], "results_summary.md run table")

    # ---- primary endpoint
    for arm in ["B0", "B1", "B2"] + ARMS:
        a, k = D[arm]["ate_m"], KEY[arm]
        nd = 2 if arm == "B1" else 1
        put("ate.%s.median" % k, num(a["median"] * 100, nd), js + " descriptive ate_m (m to cm)")
        put("ate.%s.mean" % k, num(a["mean"] * 100, nd), js + " descriptive ate_m")
        put("ate.%s.ci-lo" % k, num(a["mean_ci95"][0] * 100, nd), js + " descriptive ate_m mean_ci95")
        put("ate.%s.ci-hi" % k, num(a["mean_ci95"][1] * 100, nd), js + " descriptive ate_m mean_ci95")
        put("ate.%s.min" % k, num(a["min"] * 100, 1), js + " descriptive ate_m")
        put("ate.%s.max" % k, num(a["max"] * 100, 1), js + " descriptive ate_m")
        put("worst.%s.seed" % k, D[arm]["worst_seed"]["seed"], js + " descriptive worst_seed")

    # ---- family 1 and family 2
    for arm in ARMS:
        k = KEY[arm]
        c = S["confirmatory"]["H1:" + arm]
        if not c["tested"]:
            raise SystemExit("report_assets: H1 was not tested for " + arm)
        put("h1.%s.test" % k, {"signed-rank": "signed-rank", "sign": "sign"}[c["test"]], js + " confirmatory")
        put("h1.%s.est" % k, signed(c["estimate"] * 100, 2 if c["test"] == "signed-rank" else 1),
            js + " confirmatory estimate (m to cm)")
        nd = 2 if c["test"] == "signed-rank" else 1
        if c["estimate"] < 0:       # the size of an improvement, without its sign ("lower by ... cm")
            put("h1.%s.gain" % k, num(-c["estimate"] * 100, nd), js + " confirmatory estimate, sign dropped")
        put("h1.%s.lo" % k, signed(c["ci95"][0] * 100, nd), js + " confirmatory ci95")
        put("h1.%s.hi" % k, signed(c["ci95"][1] * 100, nd), js + " confirmatory ci95")
        put("h1.%s.p" % k, pval(c["p"]), js + " confirmatory p")
        put("h1.%s.p-holm" % k, pval(c["p_adj"]), js + " confirmatory p_adj")
        put("h1.%s.better" % k, c["n_negative"], js + " confirmatory n_negative")
        put("h1.%s.worse" % k, c["n_positive"], js + " confirmatory n_positive")
        put("h1.%s.tied" % k, c["n_zero"], js + " confirmatory n_zero")
        put("h1.%s.rb" % k, signed(c["rank_biserial"], 2), js + " confirmatory rank_biserial")
        put("h1.%s.dz" % k, signed(c["dz"], 2), js + " confirmatory dz")
        put("h1.%s.g1" % k, signed(c["skewness_G1"], 2), js + " confirmatory skewness_G1")
        put("h1.%s.mean" % k, signed(c["mean"] * 100, 2 if abs(c["mean"]) < 0.1 else 1), js + " confirmatory mean")
        ndm = 2 if abs(c["mean"]) < 0.1 else 1
        put("h1.%s.mean-lo" % k, signed(c["mean_boot_ci95"][0] * 100, ndm), js + " confirmatory mean_boot_ci95")
        put("h1.%s.mean-hi" % k, signed(c["mean_boot_ci95"][1] * 100, ndm), js + " confirmatory mean_boot_ci95")
        put("h1.%s.reject" % k, "rejected" if c["reject_h0"] else "not rejected", js + " confirmatory reject_h0")
        put("h1.%s.practical" % k, "yes" if c["practical"] else "no", js + " confirmatory practical")
        c2 = S["confirmatory"]["H2:" + arm]
        if c2["tested"]:
            raise SystemExit("report_assets: H2 was tested; the report text says it was not")
        ratio = [2.0 * math.exp(v) for v in [c2["estimate"]] + c2["ci95"]]
        nd2 = 1 if ratio[0] < 20 else 0
        put("h2.%s.ratio" % k, num(ratio[0], nd2), js + " confirmatory H2 estimate, as 2 exp(estimate)")
        put("h2.%s.ratio-lo" % k, num(ratio[1], nd2), js + " confirmatory H2 ci95, as 2 exp(.)")
        put("h2.%s.ratio-hi" % k, num(ratio[2], nd2), js + " confirmatory H2 ci95, as 2 exp(.)")
        put("h2.%s.above" % k, c2["n_positive"], js + " confirmatory H2 n_positive")

    # ---- H4
    M = S["model_comparison"]
    put("h4.chi2", "%.1f" % M["friedman_chi2"], js + " model_comparison")
    put("h4.p", pval(M["friedman_p"]), js + " model_comparison friedman_p")
    put("h4.w", "%.3f" % M["kendall_w"], js + " model_comparison kendall_w")
    for a in ARMS:
        put("h4.rank." + KEY[a], "%.2f" % M["mean_rank"][a], js + " model_comparison mean_rank")
    for pair, v in M["pairs"].items():
        first = next(a for a in ARMS if pair.startswith(a + "-"))
        second = pair[len(first) + 1:]
        k = "h4.%s-%s" % (KEY[first], KEY[second])
        small = abs(v["estimate"]) < 0.1
        nd = 2 if small else 1
        put(k + ".est", signed(v["estimate"] * 100, nd), js + " model_comparison pairs estimate")
        put(k + ".lo", signed(v["ci95"][0] * 100, nd), js + " model_comparison pairs ci95")
        put(k + ".hi", signed(v["ci95"][1] * 100, nd), js + " model_comparison pairs ci95")
        put(k + ".mean", signed(v["mean"] * 100, nd), js + " model_comparison pairs mean")
        put(k + ".n", v["n_used"], js + " model_comparison pairs n_used")
        put(k + ".p-holm", pval(v["p_holm"]), js + " model_comparison pairs p_holm")
        put(k + ".reject", "rejected" if M["interpret_pairs"] and v["p_holm"] <= S["alpha"] else "not rejected",
            js + " model_comparison pairs p_holm against alpha (pairs interpreted: interpret_pairs)")
    # Opus - Qwen3.8 by seed
    do = [(int(s), per[s]["claude-opus-5-5"]["ate_m"] - per[s]["qwen38-flash-xhigh"]["ate_m"]) for s in seeds]
    put("oq.tied", sum(1 for _, v in do if v == 0), js + " per_seed ate_m, counted")
    put("oq.qwen-lower", sum(1 for _, v in do if v > 0), js + " per_seed ate_m, counted")
    put("oq.opus-lower", sum(1 for _, v in do if v < 0), js + " per_seed ate_m, counted")
    put("oq.opus-lower.max", num(max(-v for _, v in do if v < 0) * 100, 2), js + " per_seed ate_m")
    big = sorted(do, key=lambda t: -t[1])[:3]
    put("oq.top3", ", ".join("%d: %s\\,cm" % (s, num(v * 100, 1)) for s, v in big), js + " per_seed ate_m")

    # ---- fidelity to the coded procedure
    for arm in ARMS:
        k = KEY[arm]
        diff = [(int(s), per[s][arm]["ate_m"] - per[s]["B2"]["ate_m"]) for s in seeds]
        m = D[arm]["minus_B2_ate"]
        within = sum(1 for _, v in diff if abs(v) <= 0.01)
        if within != m["within_1cm"]:
            raise SystemExit("report_assets: within-1-cm count disagrees with the summary for " + arm)
        put("fid.%s.within" % k, within, js + " descriptive minus_B2_ate within_1cm")
        put("fid.%s.same" % k, sum(1 for _, v in diff if v == 0), js + " per_seed ate_m equal to B2's, counted")
        put("fid.%s.median" % k, signed(m["median"] * 100, 2 if abs(m["median"]) < 0.1 else 1),
            js + " descriptive minus_B2_ate median")
        far = [(s, v) for s, v in diff if abs(v) > 0.01]
        put("fid.%s.far" % k, len(far), js + " per_seed, counted")
        if len(far) <= 6:
            put("fid.%s.far-list" % k, ", ".join("%d (%s)" % (s, signed(v * 100, 1)) for s, v in far),
                js + " per_seed ate_m minus B2's")
        put("fid.%s.fixsteps" % k, grab(src["errors"], r"== %s:.*?successful fix_pose\s+(\d+) steps" % re.escape(arm),
                                      "fix steps of " + arm), "error_sources.txt")
    b = grab(h, r"B2 . B0 .*?is HL (.\d+\.\d+)\s+cm \[(.\d+\.\d+), (.\d+\.\d+)\], B2 better on (\d+) seeds, "
                r"worse on (\d+) and tied on (\d+)", "the B2 - B0 estimate")
    d_b2 = [per[s]["B2"]["ate_m"] - per[s]["B0"]["ate_m"] for s in seeds]
    counts = (sum(v < 0 for v in d_b2), sum(v > 0 for v in d_b2), sum(v == 0 for v in d_b2))
    hl = walsh_median(d_b2) * 100
    if counts != tuple(int(x) for x in b[3:]) or abs(hl - float(b[0].replace("−", "-"))) > 0.006:
        raise SystemExit("report_assets: the hand-off's B2 - B0 estimate disagrees with study_per_seed values")
    hand = "results_summary.md (point estimate and counts re-derived from study_summary.json)"
    for key, val in zip(("est", "lo", "hi"), b[:3]):
        put("b2b0." + key, signed(float(val.replace("−", "-")), 2), hand)
    for key, val in zip(("better", "worse", "tied"), counts):
        put("b2b0." + key, val, hand)

    # ---- descriptive metrics
    def med(arm, field, scale=1.0, nd=1):
        return num(D[arm][field]["median"] * scale, nd)

    for arm in ["B0", "B1", "B2"] + ARMS:
        k = KEY[arm]
        put("final.%s" % k, med(arm, "final_pos_m", 100, 1), js + " descriptive final_pos_m median")
        put("heading.%s" % k, med(arm, "heading_rmse_deg", 1, 1), js + " descriptive heading_rmse_deg median")
        put("score.%s" % k, med(arm, "pose_score", 1, 2), js + " descriptive pose_score median")
    for arm in ["B1", "B2"] + ARMS:
        k = KEY[arm]
        put("map.prec.%s" % k, med(arm, "map_precision", 1, 2), js + " descriptive map_precision median")
        put("map.rec.%s" % k, med(arm, "map_recall", 1, 2), js + " descriptive map_recall median")
        put("map.rmse.%s" % k, med(arm, "map_rmse_m", 100, 1), js + " descriptive map_rmse_m median")
        put("phantoms.%s" % k, total(arm, "phantoms"), js + " per_seed phantoms, summed")
    for arm in ["B2"] + ARMS:
        k = KEY[arm]
        put("assoc.prec.%s" % k, med(arm, "assoc_precision", 1, 2), js + " descriptive assoc_precision median")
        put("assoc.dup.%s" % k, med(arm, "assoc_precision_dup", 1, 2), js + " descriptive assoc_precision_dup median")
        put("assoc.dup.min.%s" % k, num(D[arm]["assoc_precision_dup"]["min"], 2), js + " descriptive, min")
        put("assoc.rec.%s" % k, med(arm, "assoc_recall", 1, 2), js + " descriptive assoc_recall median")
    for arm in ARMS:
        k, d = KEY[arm], D[arm]
        put("valid.%s" % k, "%.3f" % d["valid_rate"]["median"], js + " descriptive valid_rate median")
        put("f1.%s" % k, med(arm, "f1", 1, 2), js + " descriptive f1 median")
        put("prec.%s" % k, med(arm, "precision", 1, 2), js + " descriptive precision median")
        put("rec.%s" % k, med(arm, "recall", 1, 2), js + " descriptive recall median")
        put("source.%s" % k, med(arm, "pose_source_agree", 1, 2), js + " descriptive pose_source_agree median")
        put("fallbacks.%s" % k, total(arm, "fallbacks"), js + " per_seed fallbacks, summed")
        put("repaired.%s" % k, total(arm, "repaired_reports"), js + " per_seed repaired_reports, summed")
        put("unverified.%s" % k, total(arm, "unverified_fix_claims"), js + " per_seed, summed")
        put("moves.%s" % k, total(arm, "move_calls"), js + " per_seed move_calls, summed")
        put("estops.%s" % k, total(arm, "estops"), js + " per_seed estops, summed")
        put("toolerr.%s" % k, thousands(total(arm, "tool_error_results")), js + " per_seed, summed")
        put("viol.pose.%s" % k, num(d["pose_state_violation_rate"]["mean"] * 100, 2),
            js + " descriptive pose_state_violation_rate mean (percent)")
        put("viol.map.%s" % k, num(d["map_state_violation_rate"]["mean"] * 100, 2),
            js + " descriptive map_state_violation_rate mean (percent)")
        put("calls.%s" % k, med(arm, "tool_calls_per_step", 1, 2), js + " descriptive tool_calls_per_step median")
        put("outtok.%s" % k, thousands(d["output_tokens_per_step"]["median"]), js + " descriptive, median")
        put("intok.%s" % k, thousands(d["input_tokens_per_step"]["median"]), js + " descriptive, median")
        pl = d["pooled_latency"]
        nd = 1 if pl["p50_s"] < 100 else 0
        put("lat.p50.%s" % k, thousands(pl["p50_s"]) if nd == 0 else num(pl["p50_s"], 1), js + " pooled_latency")
        put("lat.p95.%s" % k, thousands(pl["p95_s"]) if nd == 0 else num(pl["p95_s"], 1), js + " pooled_latency")
        put("cost.seed.%s" % k, "%.2f" % d["cost_usd"]["median"], js + " descriptive cost_usd median")
        put("cost.step.%s" % k, "%.3f" % d["cost_per_step_usd"]["median"], js + " descriptive, median")

    # ---- note rubric
    J = src["judge"]
    put("judge.items", J["items"], "judge_summary.txt")
    put("judge.errors", J["errors"], "judge_summary.txt")
    put("judge.spend", "%.2f" % J["spent_usd"], "judge_summary.txt")
    for arm in ARMS:
        k, a = KEY[arm], J["arms"][arm]
        put("rubric.%s" % k, "%.3f" % a["rubric_mean_of_seed_means"], "judge_summary.txt")
        put("rubric.%s.lo" % k, "%.3f" % a["rubric_mean_ci95"][0], "judge_summary.txt")
        put("rubric.%s.hi" % k, "%.3f" % a["rubric_mean_ci95"][1], "judge_summary.txt")
        for crit in ("faithful", "coverage", "uncertainty", "concise"):
            put("rubric.%s.%s" % (k, crit), "%.2f" % a["mean_levels"][crit], "judge_summary.txt mean_levels")
        put("rubric.%s.gate" % k, a["faithful_0"], "judge_summary.txt faithful_0")
        put("rubric.%s.n" % k, a["notes_scored"], "judge_summary.txt")
        put("rubric.%s.judgeable" % k, "%.1f" % (a["judgeable_share"] * 100), "judge_summary.txt (percent)")

    # ---- post-hoc step kinds
    E = src["errors"]
    for arm in ARMS:
        k = KEY[arm]
        block = grab(E, r"== %s:(.*?)(?=\n== |\Z)" % re.escape(arm), "error block of " + arm)
        put("es.%s.valid" % k, thousands(int(grab(block, r"(\d+) with a valid report", "valid reports"))),
            "error_sources.txt")
        put("es.%s.total-m" % k, grab(block, r"sums to ([\d.]+) m", "error total"), "error_sources.txt")
        put("es.%s.jumps" % k, grab(block, r"without a successful fix_pose: (\d+)", "jumps"), "error_sources.txt")
        put("es.%s.empty-args" % k, grab(block, r"empty object argument: (\d+)", "empty args"), "error_sources.txt")
        for kind, label in (("no tool call", "notool"), ("tools, no fix", "nofix"), ("successful fix_pose", "fix"),
                            ("fallback", "fallback")):
            m = re.search(r"%s\s+(\d+) steps \(\s*([\d.]+) %% of all,\s*([\d.]+ %% of valid|-)\),\s+\+([\d.]+) m,"
                          r"\s+\+([\d.]+) cm per step" % re.escape(kind), block)
            if not m:
                if kind == "no tool call":      # an arm that called a tool on every valid step has no such line
                    vals = ("0", "0.0", "0.00", "--")
                else:
                    raise SystemExit("report_assets: no %r line for %s" % (kind, arm))
            else:
                vals = (m.group(1), m.group(2), m.group(4), m.group(5))
            put("es.%s.%s.steps" % (k, label), thousands(int(vals[0])), "error_sources.txt")
            put("es.%s.%s.share" % (k, label), vals[1], "error_sources.txt (percent of all steps)")
            put("es.%s.%s.m" % (k, label), vals[2], "error_sources.txt")
            put("es.%s.%s.cm-per-step" % (k, label), vals[3], "error_sources.txt")
    gb = grab(E, r"== gemma4-26b:(.*?)\Z", "Gemma block")
    put("es.gemma.notool.share-valid", grab(gb, r"no tool call\s+\d+ steps \(\s*[\d.]+ % of all,\s*([\d.]+) % of valid",
                                           "Gemma tool-free share of valid"), "error_sources.txt")
    put("es.gemma.err.compose", grab(gb, r"(\d+) compose_odometry\s+KeyError", "compose errors"), "error_sources.txt")
    qb = grab(E, r"== qwen38-flash-xhigh:(.*?)(?=\n== )", "Qwen block")
    put("es.qwen.err.emptyfix", grab(qb, r"(\d+) fix_pose\s+no matched confirmed beacons", "Qwen empty fix"),
        "error_sources.txt")
    put("es.opus.err.emptyfix", grab(E, r"== claude-opus-5-5:.*?(\d+) fix_pose\s+no matched confirmed beacons",
                                     "Opus empty fix"), "error_sources.txt")
    put("es.qwen.err.notlabel", grab(h, r"given map-entry objects where the tool expects labels \((\d+)", "labels"),
        "results_summary.md")

    # ---- power (pre-registration)
    P = src["power"]
    rows = re.findall(r"^\s{2}(\S.*?)\s+(\d\.\d{3})\s+(\d\.\d{3})\s+(\d\.\d{3})\s*$", P, re.M)
    if len(rows) != 4:
        raise SystemExit("report_assets: power.txt does not hold four scenario rows")
    for label, row in zip(("pilot", "sdhi", "sesoi", "proc"), rows):
        put("power.%s.a3" % label, row[1], "power.txt")
        put("power.%s.a" % label, row[2], "power.txt")
        put("power.%s.practical" % label, row[3], "power.txt")
    prac = [float(r[3]) for r in rows]
    put("power.practical.min", "%.3f" % min(prac), "power.txt")
    put("power.practical.max", "%.3f" % max(prac), "power.txt")

    # ---- camera
    C = src["camera"]
    put("cam.width", C["image_width"], "configs/camera.json")
    put("cam.height", C["image_height"], "configs/camera.json")
    put("cam.quality", C["jpeg_quality"], "configs/camera.json")
    put("cam.fx", "%.1f" % C["camera_matrix"][0], "configs/camera.json")
    put("cam.fy", "%.1f" % C["camera_matrix"][4], "configs/camera.json")
    put("cam.cx", "%.1f" % C["camera_matrix"][2], "configs/camera.json")
    put("cam.cy", "%.1f" % C["camera_matrix"][5], "configs/camera.json")
    put("cam.hfov", half_up(C["hfov_deg"], 1), "configs/camera.json")
    put("cam.vfov", half_up(C["vfov_deg"], 1), "configs/camera.json")
    put("cam.rms", "%.2f" % C["rms_px"], "configs/camera.json")
    put("cam.views", C["n_images"], "configs/camera.json")
    X = C["extrinsics"]
    put("cam.x", "%.3f" % X["x_m"], "configs/camera.json extrinsics")
    put("cam.z", "%.3f" % X["z_m"], "configs/camera.json extrinsics")
    put("cam.roll", signed(X["roll_deg"], 1), "configs/camera.json extrinsics")
    put("cam.pitch", signed(X["pitch_deg"], 1), "configs/camera.json extrinsics")
    put("cam.yaw", signed(X["yaw_deg"], 1), "configs/camera.json extrinsics")
    put("cam.angle-unc", "%.0f" % X["uncertainty_deg"], "configs/camera.json extrinsics")
    dc = src["distance"]
    put("cam.check1.tape", grab(dc, r"Tape, lens to board \(Xiaohui Chen\): ([\d.]+) cm", "tape 1"),
        "evidence/M1/M1.T7/distance-check.txt")
    put("cam.check1.pnp", grab(dc, r"lens to board centre ([\d.]+) cm", "solvePnP 1"),
        "evidence/M1/M1.T7/distance-check.txt")
    put("cam.check1.err", signed(float(grab(dc, r"lens to board centre [\d.]+ cm \(sd [\d.]+ cm\): (-?[\d.]+) %",
                                            "error 1")), 1), "evidence/M1/M1.T7/distance-check.txt")
    put("cam.check2.err", signed(float(grab(dc, r"solvePnP [\d.]+ cm\s*\(58 of 58 frames\): (-?[\d.]+) %",
                                            "error 2")), 1), "evidence/M1/M1.T7/distance-check.txt")

    xga = grab(src["size"], r"\| XGA 1024 . 768, q12 \| 100/100 \| ([\d.]+) \| [\d.]+ / ([\d.]+) /", "XGA probe row")
    put("cam.fps", half_up(float(xga[0]), 1), "evidence/M1/M1.T17/size-decision.md")
    put("cam.p95-ms", half_up(float(xga[1]), 0), "evidence/M1/M1.T17/size-decision.md")

    # ---- room
    L = src["layout"]
    put("room.tags", len(L["tags"]), "layout.json tags")
    put("room.dup", len(L["duplicates"]), "layout.json duplicates")
    ids = {t["uid"]: t["id"] for t in L["tags"]}
    dup_ids = sorted(ids[p[0]] for p in L["duplicates"])
    put("room.dup-ids", ", ".join(str(i) for i in dup_ids[:-1]) + " and %d" % dup_ids[-1], "layout.json duplicates")
    put("room.tag-size-mm", "%.0f" % (L["tag"]["black_size_m"] * 1000), "layout.json tag")
    put("room.tag-height-cm", "%.0f" % (L["tags"][0]["z_m"] * 100), "layout.json tags z_m")
    cov = {}
    for m in re.finditer(r"^\s+([\d.]+) m\s+([\d.]+)%\s+([\d.]+)%\s+([\d.]+)%\s+([\d.]+)%\s+\|\s+([\d.]+)%\s+"
                         r"([\d.]+)%\s+([\d.]+)%\s+([\d.]+)%", src["coverage"], re.M):
        cov[m.group(1)] = m.groups()[1:]
    for rng, tag in (("2.0", "20"), ("2.5", "25")):
        c = cov[rng]
        put("cov.%s.room.one" % tag, c[0], "coverage.txt (one heading, at least one tag, room)")
        put("cov.%s.study.one" % tag, c[2], "coverage.txt (one heading, at least one tag, study arena)")
        put("cov.%s.room.turn" % tag, c[4], "coverage.txt (full turn, at least one tag, room)")
        put("cov.%s.room.turn2" % tag, c[5], "coverage.txt (full turn, two different tags, room)")
        put("cov.%s.study.turn2" % tag, c[7], "coverage.txt (full turn, two different tags, study arena)")
    put("cov.fov", grab(src["coverage"], r"field of view (\d+) deg", "coverage field of view"), "coverage.txt")
    study15 = re.search(r"^\s+1\.5 m\s+[\d.]+%\s+[\d.]+%\s+([\d.]+)%", src["coverage"], re.M)
    put("cov.15.study.one", study15.group(1), "layout/coverage.txt (one heading, study arena, the study's 1.5 m limit)")
    put("room.tags.printed", len([t for t in L["tags"] if not t.get("added")]),
        "layout-2/layout.json (tags not marked added)")
    put("room.tags.added", len([t for t in L["tags"] if t.get("added")]), "layout-2/layout.json (added)")
    order = ["corner 5", "corner 4", "corner 3", "corner 2", "corner 1"]
    wall = sum(math.dist(L["corners_m"][order[i]], L["corners_m"][order[(i + 1) % 5]]) for i in range(5))
    put("room.tags-per-m", "%.2f" % (len(L["tags"]) / wall), "layout-2/layout.json: tags / length of the walls")
    study_wall = 4 * 2.25                      # the study arena's 2.25 m square (prereg.md section 2)
    put("study.tags-per-m.min", "%.2f" % (min(tags) / study_wall), js + " per_seed n_tags / 9 m of wall")
    put("study.tags-per-m.max", "%.2f" % (max(tags) / study_wall), js + " per_seed n_tags / 9 m of wall")
    c2 = src["coverage2"]
    put("cov2.fov", grab(c2, r"field of view ([\d.]+) deg", "layout-2 field of view"), "layout-2/coverage.txt")
    blocks = re.split(r"^B\. Camera model", c2, flags=re.M)
    if len(blocks) != 2:
        raise SystemExit("report_assets: layout-2/coverage.txt does not hold blocks A and B")
    for tag, block in (("rule", blocks[0]), ("camera", blocks[1])):
        for m in re.finditer(r"^\s+([\d.]+) m\s+([\d.]+)%\s+([\d.]+)%\s+\|\s+([\d.]+)%\s+([\d.]+)%", block, re.M):
            rng = m.group(1).replace(".", "")
            src_note = "layout-2/coverage.txt, %s, 20 tags, %s m" % (
                "simulator's rule" if tag == "rule" else "camera model", m.group(1))
            put("cov2.%s.%s.one" % (rng, tag), m.group(2), src_note + " (one heading, at least one tag)")
            put("cov2.%s.%s.turn2" % (rng, tag), m.group(5), src_note + " (full turn, two different tags)")

    # ---- closed loop in the room simulator (one episode per arm)
    cl, runs = src["closed"], src["closed_runs"]
    envs = {json.dumps(runs[a]["env"], sort_keys=True) for a in runs}
    prompts = {runs[a].get("prompt_file") for a in runs if a != "b2"}
    if len(envs) != 1 or len(prompts) != 1:
        raise SystemExit("report_assets: the closed-loop arms did not share one environment and prompt")
    env = runs["b2"]["env"]
    cnote = "evidence/M2/M2.T7/closed-loop/runs-final/"
    put("cl.range-m", "%.1f" % env["max_range"], cnote + "*/run.json env max_range")
    put("cl.prompt", prompts.pop().replace("_", "\\_"), cnote + "*/run.json prompt_file")
    put("cl.n-tags", cl["b2"]["n_tags"], cnote + "*/seed_3000.summary.json n_tags")
    if runs["b2"]["agent"]["settings"]["policy"] != "kinsim_room.make_b2_policy()" or env["odometry"] != "study":
        raise SystemExit("report_assets: the closed-loop B2 policy or odometry preset changed; check the report text")
    if any(d["fix_share"]["full"] != 0 or d["fix_share"]["verified_full"] != 0 for d in cl.values()):
        raise SystemExit("report_assets: a closed-loop arm has a full fix; the report says none had")
    if any(d["ended_by"] != "DONE" or d["fallbacks"] or d["emergency_stops"] or d["refused_move_calls"]
           or d["map"]["phantoms"] for d in cl.values()):
        raise SystemExit("report_assets: a closed-loop episode did not end cleanly; rewrite the report text")
    if cl["claude-opus-5-5"]["moves_by_type"] != cl["claude-fable-5-2"]["moves_by_type"]:
        raise SystemExit("report_assets: the two closed-loop models did not make the same moves")
    if cl["claude-opus-5-5"]["procedure_agreement"]["steps_compared"] != \
            cl["claude-fable-5-2"]["procedure_agreement"]["steps_compared"]:
        raise SystemExit("report_assets: the two closed-loop models were compared on different numbers of steps")
    for arm, k in CLOSED_ARMS.items():
        d = cl[arm]
        note = cnote + arm + "/seed_3000.summary.json"
        put("cl.%s.steps" % k, d["steps"], note)
        put("cl.%s.moves" % k, d["moves_executed"], note + " moves_executed")
        put("cl.%s.ate" % k, num(d["pose"]["ate_m"] * 100, 1), note + " pose ate_m (m to cm)")
        put("cl.%s.b0-ate" % k, num(d["b0"]["ate_m"] * 100, 1), note + " b0 ate_m (dead reckoning on this arm's path)")
        put("cl.%s.tags-found" % k, d["map"]["tags_found"], note + " map tags_found")
        put("cl.%s.position-fixes" % k, d["pose_sources"].get("position_fix", 0), note + " pose_sources")
        put("cl.%s.path-m" % k, "%.1f" % d["path_length_m"], note + " path_length_m")
        if arm != "b2":
            if d["procedure_agreement"]["decision"] != 1.0:
                raise SystemExit("report_assets: a closed-loop model's decisions differ from the procedure's")
            put("cl.%s.agree-steps" % k, d["procedure_agreement"]["steps_compared"], note + " procedure_agreement")
            put("cl.%s.p95" % k, "%.1f" % d["time"]["p95_s"], note + " time p95_s")
            put("cl.%s.cost" % k, "%.2f" % d["cost_usd"], note + " cost_usd")
            put("cl.%s.model" % k, runs[arm]["agent"]["settings"]["model"], cnote + arm + "/run.json")
            put("cl.%s.effort" % k, runs[arm]["agent"]["settings"]["output_config"]["effort"], cnote + arm + "/run.json")

    # ---- the real car: replay of the real logs against the end circle (evidence/M3/M3.T19/real-2026-11-25/)
    R = src["real"]
    rnote = "evidence/M3/M3.T19/real-2026-11-25/result.json"
    eps = R["index"]["episodes"]
    done = [e for e in eps if e["ended_by"] == "DONE"]
    flagged = [e for e in eps if e["ended_by"] != "DONE"]
    if len(flagged) != 1 or set(R["summary"]) < set(REAL_ARMS):
        raise SystemExit("report_assets: the real set is not nine episodes plus one flagged; rewrite the report text")
    put("real.n", len(done), rnote + " index episodes ended_by DONE")
    put("real.n-flagged", len(flagged), rnote + " index episodes not ended by DONE (the procedure stopped itself)")
    put("real.steps", sum(e["steps"] for e in done), rnote + " steps of the DONE episodes")
    put("real.steps-all", sum(e["steps"] for e in eps), rnote + " steps of all ten episodes")
    put("real.steps.min", min(e["steps"] for e in done), rnote + " steps")
    put("real.steps.max", max(e["steps"] for e in done), rnote + " steps")
    put("real.flagged.steps", flagged[0]["steps"], rnote + " steps of the flagged episode")
    by_start = {}
    for e in done:
        by_start[e["scenario"]] = by_start.get(e["scenario"], 0) + 1
    for k in sorted(by_start):
        put("real.start.%s" % k.lower(), by_start[k], rnote + " DONE episodes from start pose %s" % k)
    put("real.n-starts", len(by_start), rnote + " distinct start poses")
    put("real.n-circle", R["summary"]["B0"]["end_circle"]["n"], rnote + " summary end_circle n")
    for arm, k in REAL_ARMS.items():
        c = R["summary"][arm]["end_circle"]
        for q in ("median", "q1", "q3", "min", "max"):
            put("real.%s.%s" % (k, q), num(c[q + "_m"] * 100, 1), rnote + " summary %s end_circle %s_m (m to cm)" % (arm, q))
        last, rec = R["summary"][arm]["last_step"], R["summary"][arm]["recomputed"]
        put("real.%s.last" % k, num(last["median_m"] * 100, 1), rnote + " summary %s last_step median_m" % arm)
        put("real.%s.recomputed" % k, num(rec["median_m"] * 100, 1), rnote + " summary %s recomputed median_m" % arm)
    put("real.n-last", R["summary"]["B0"]["last_step"]["n"], rnote + " summary last_step n")
    circles = [t["end_circle"] for t in R["truths"].values() if t.get("end_circle")]
    put("real.circle.tags.min", min(c["n_tags"] for c in circles), rnote + " truths end_circle n_tags")
    put("real.circle.tags.max", max(c["n_tags"] for c in circles), rnote + " truths end_circle n_tags")
    put("real.circle.rms.max", num(max(c["rms_m"] for c in circles) * 100, 1), rnote + " truths end_circle rms_m")
    put("real.circle.rms.min", num(min(c["rms_m"] for c in circles) * 100, 1), rnote + " truths end_circle rms_m")
    put("real.circle.off.min", num(min(c["logged_truth_off_m"] for c in circles) * 100, 1),
        rnote + " truths end_circle logged_truth_off_m (the batch's tracked truth minus the circle)")
    put("real.circle.off.max", num(max(c["logged_truth_off_m"] for c in circles) * 100, 1),
        rnote + " truths end_circle logged_truth_off_m")
    o = R["run_stats"]["claude-opus-5-5"]
    put("real.opus.cost", "%.2f" % o["cost_usd"], rnote + " run_stats claude-opus-5-5 cost_usd (all ten episodes)")
    for arm, k in (("claude-opus-5-5", "opus"), ("qwen38-flash-xhigh", "qwen"), ("gemma4-26b", "gemma")):
        o = R["run_stats"][arm]
        put("real.%s.errors" % k, o["errors"], rnote + " run_stats %s errors (steps that hit a limit)" % arm)
        put("real.%s.moves" % k, o["move_calls"], rnote + " run_stats %s move_calls" % arm)
        put("real.%s.mean-s" % k, "%.1f" % o["mean_s"], rnote + " run_stats %s mean_s" % arm)
        put("real.%s.p95-s" % k, "%.1f" % o["p95_s"], rnote + " run_stats %s p95_s" % arm)
        put("real.%s.valid" % k, o["valid"], rnote + " run_stats %s valid" % arm)
        put("real.%s.fallbacks" % k, o["fallbacks"], rnote + " run_stats %s fallbacks" % arm)
        put("real.%s.repaired" % k, o["repaired"], rnote + " run_stats %s repaired" % arm)
    # the largest Opus - B2 difference against the end circle, over the eight episodes with a circle, and the flagged
    # episode's values: from result.json (its columns grow with each arm), each rounded to 0.1 cm as result.md shows it
    def cm1(arm, seed):
        return round(R["errors"][arm][seed]["vs_end_circle_m"] * 100, 1)
    main_c = [s for s, t in R["truths"].items() if t.get("end_circle") and not t.get("flag")]
    if len(main_c) != len(circles) - 1:
        raise SystemExit("report_assets: result.json's end-circle episodes changed; check the report text")
    put("real.opus-b2.maxdiff", num(max(abs(cm1("claude-opus-5-5", s) - cm1("B2", s)) for s in main_c), 1),
        rnote + " errors vs_end_circle_m: max |Opus - B2| over the end-circle episodes (cm, 0.1 cm as result.md)")
    gd = {sd: (R["errors"]["gemma4-26b"][sd]["vs_end_circle_m"] - R["errors"]["B2"][sd]["vs_end_circle_m"]) * 100
          for sd in main_c}
    worse = [v for v in gd.values() if v > 5.0]
    near = [v for v in gd.values() if v <= 5.0]
    put("real.gemma.worse.n", len(worse), rnote + " errors: episodes where Gemma 4 ends more than 5 cm farther than B2")
    put("real.gemma.worse.min", "%.0f" % min(worse), rnote + " errors: the smallest such excess (cm)")
    put("real.gemma.worse.max", "%.0f" % max(worse), rnote + " errors: the largest such excess (cm)")
    put("real.gemma.near.n", len(near), rnote + " errors: the other episodes")
    put("real.gemma.near.max", num(max(abs(v) for v in near), 1), rnote + " errors: |Gemma 4 - B2| on the other episodes (cm)")
    worst_q = max(main_c, key=lambda s: cm1("qwen38-flash-xhigh", s) - cm1("B2", s))
    put("real.qwen.worst.seed", worst_q, rnote + " errors: the episode where Qwen3.8 is farthest above B2")
    put("real.qwen.worst.steps", R["errors"]["B2"][worst_q]["steps"], rnote + " errors: its steps")
    put("real.qwen.worst.qwen", "%.1f" % cm1("qwen38-flash-xhigh", worst_q), rnote + " errors: Qwen3.8 there (cm)")
    put("real.qwen.worst.b2", "%.1f" % cm1("B2", worst_q), rnote + " errors: B2 there (cm)")
    put("real.qwen.rest-maxdiff", num(max(abs(cm1("qwen38-flash-xhigh", s) - cm1("B2", s)) for s in main_c if s != worst_q), 1),
        rnote + " errors: max |Qwen3.8 - B2| over the other end-circle episodes")
    longest = sorted(main_c, key=lambda s: R["errors"]["B2"][s]["steps"])[-2:]
    for arm in REAL_ARMS:
        top2 = sorted(main_c, key=lambda s: cm1(arm, s))[-2:]
        if set(top2) != set(longest):
            raise SystemExit("report_assets: %s's two largest errors are not on the two longest episodes; check the text" % arm)
    put("real.longest.steps.a", R["errors"]["B2"][longest[0]]["steps"], rnote + " the second-longest end-circle episode's steps")
    put("real.longest.steps.b", R["errors"]["B2"][longest[1]]["steps"], rnote + " the longest end-circle episode's steps")
    apart = [s for s, t in R["truths"].items() if t.get("flag")]
    if len(apart) != 1:
        raise SystemExit("report_assets: result.json does not flag exactly one episode; check the report text")
    for arm, k in (("B0", "b0"), ("B2", "b2"), ("claude-opus-5-5", "opus"), ("qwen38-flash-xhigh", "qwen"),
                   ("gemma4-26b", "gemma")):
        put("real.flagged.%s" % k, "%.1f" % cm1(arm, apart[0]),
            rnote + " errors vs_end_circle_m, the episode listed apart (cm)")

    # ---- exploratory paired differences on the real logs (not pre-registered; evidence/M3/M3.T19/.../stats.json)
    RS = src["real_stats"]
    snote = "evidence/M3/M3.T19/real-2026-11-25/stats.json"
    if not RS.get("exploratory"):
        raise SystemExit("report_assets: the real-log statistics are not marked exploratory; check the report text")
    t0 = [t for t in RS["tests"] if t["label"] == "Final-position error against the end circle"]
    if len(t0) != 1:
        raise SystemExit("report_assets: stats.json has no single end-circle comparison")
    t0 = t0[0]
    pair = t0["llm_pairs"]["claude-opus-5-5 minus qwen38-flash-xhigh"]
    for (grp, arm), k, est in ((("vs_B0", "B2"), "b2-b0", "HL"), (("vs_B0", "claude-opus-5-5"), "opus-b0", "HL"),
                               (("vs_B2", "claude-opus-5-5"), "opus-b2", "HL"), (("vs_B0", "qwen38-flash-xhigh"), "qwen-b0", "HL"),
                               (("vs_B2", "qwen38-flash-xhigh"), "qwen-b2", "HL"), ((None, None), "opus-qwen", "HL"),
                               (("vs_B0", "gemma4-26b"), "gemma-b0", "median"), (("vs_B2", "gemma4-26b"), "gemma-b2", "HL"),
                               (("pair", "claude-opus-5-5 minus gemma4-26b"), "opus-gemma", "HL"),
                               (("pair", "qwen38-flash-xhigh minus gemma4-26b"), "qwen-gemma", "HL")):
        d = pair if grp is None else t0["llm_pairs"][arm] if grp == "pair" else t0[grp][arm]
        if d["estimand"] != {"HL": "Hodges-Lehmann", "median": "median"}[est]:
            raise SystemExit("report_assets: %s %s's estimator changed; check the report text" % (grp, arm))
        put("rstat.%s.est" % k, num(d["estimate"] * 100, 1), snote + " end circle %s %s estimate (m to cm)" % (grp, arm))
        put("rstat.%s.lo" % k, num(d["ci95"][0] * 100, 1), snote + " end circle %s %s ci95 low" % (grp, arm))
        put("rstat.%s.hi" % k, num(d["ci95"][1] * 100, 1), snote + " end circle %s %s ci95 high" % (grp, arm))
        put("rstat.%s.below" % k, d["n_below"], snote + " end circle %s %s episodes below zero" % (grp, arm))
        put("rstat.%s.above" % k, d["n_above"], snote + " end circle %s %s episodes above zero" % (grp, arm))
    put("rstat.n", t0["n"], snote + " end circle n")
    ate = [t for t in RS["tests"] if t["label"].startswith("ATE over all steps")]
    if len(ate) != 1:
        raise SystemExit("report_assets: stats.json has no single whole-episode ATE comparison")
    for arm, k in (("claude-opus-5-5", "opus"), ("qwen38-flash-xhigh", "qwen"), ("gemma4-26b", "gemma")):
        d = ate[0]["vs_B2"][arm]
        put("rstat.ate.%s-b2.estimand" % k, "median" if d["estimand"] == "median" else "Hodges--Lehmann estimate",
            snote + " ATE vs logged truth, %s - B2, estimand" % arm)
        put("rstat.ate.%s-b2.est" % k, num(d["estimate"] * 100, 2), snote + " ATE vs logged truth, %s - B2 (m to cm)" % arm)
        put("rstat.ate.%s-b2.lo" % k, num(d["ci95"][0] * 100, 2), snote + " ATE vs logged truth, %s - B2, ci95 low" % arm)
        put("rstat.ate.%s-b2.hi" % k, num(d["ci95"][1] * 100, 2), snote + " ATE vs logged truth, %s - B2, ci95 high" % arm)
    main = [str(x) for x in RS["main_seeds"]]
    gq = {sd: RS["traces"][sd]["arms"]["qwen38-flash-xhigh"]["vs_B2"] for sd in main}
    put("rtrace.qwen.parted", sum(1 for g in gq.values() if g and g.get("first_step_beyond") is not None),
        snote + " traces: main episodes where Qwen3.8's estimate parts from B2's by > 5 cm")
    gaps = {sd: RS["traces"][sd]["arms"]["claude-opus-5-5"]["vs_B2"] for sd in main}
    put("rtrace.opus.final-max", num(max(g["final_gap_m"] for g in gaps.values() if g) * 100, 1),
        snote + " traces: Opus's largest final gap to B2's estimate over the main episodes")
    parted = {sd: g for sd, g in gaps.items() if g and g.get("first_step_beyond") is not None}
    put("rtrace.parted", len(parted), snote + " traces: main episodes where Opus's estimate parts from B2's by > 5 cm")
    put("rtrace.n", len(main), snote + " main_seeds")
    worst = max(parted.items(), key=lambda kv: kv[1]["max_gap_m"])
    put("rtrace.max-cm", num(worst[1]["max_gap_m"] * 100, 1), snote + " traces: largest Opus - B2 estimate gap")
    put("rtrace.max-seed", worst[0], snote + " traces: the episode with the largest gap")
    put("rtrace.max-step", worst[1]["max_gap_step"], snote + " traces: the step of the largest gap")
    put("rtrace.max-beyond", worst[1]["steps_beyond"], snote + " traces: steps beyond 5 cm in that episode")
    put("rtrace.max-steps", RS["traces"][worst[0]]["steps"], snote + " traces: steps of that episode")
    put("rtrace.max-final-cm", num(worst[1]["final_gap_m"] * 100, 1), snote + " traces: the gap at that episode's end")
    q = gq[worst[0]]
    if not q or abs(q["max_gap_m"] - worst[1]["max_gap_m"]) > 0.0005 or q["max_gap_step"] != worst[1]["max_gap_step"]:
        raise SystemExit("report_assets: Qwen3.8 no longer shares Opus's largest departure; check the slip-rule text")
    qworst = max(((sd, g) for sd, g in gq.items() if g and g.get("first_step_beyond") is not None),
                 key=lambda kv: kv[1]["max_gap_m"])
    if qworst[0] == worst[0]:
        raise SystemExit("report_assets: Qwen3.8's largest departure is now the shared one; check the report text")
    put("rtrace.qwen.max-cm", num(qworst[1]["max_gap_m"] * 100, 1), snote + " traces: Qwen3.8's largest gap to B2's estimate")
    put("rtrace.qwen.max-seed", qworst[0], snote + " traces: the episode of Qwen3.8's largest gap")
    put("rtrace.qwen.max-step", qworst[1]["max_gap_step"], snote + " traces: the step of Qwen3.8's largest gap")
    put("rtrace.qwen.max-steps", RS["traces"][qworst[0]]["steps"], snote + " traces: that episode's steps")
    # 40: the other departures, named by episode (Opus: 4001, 4003, 4002; Qwen3.8: 4001)
    for who, gd, sd, k in (("opus", gaps, "4001", "o4001"), ("opus", gaps, "4003", "o4003"), ("opus", gaps, "4002", "o4002"),
                           ("qwen", gq, "4001", "q4001")):
        g = gd[sd]
        put("rtrace.%s.cm" % k, num(g["max_gap_m"] * 100, 1), snote + " traces %s %s max gap" % (who, sd))
        put("rtrace.%s.first" % k, g["first_step_beyond"], snote + " traces %s %s first step beyond 5 cm" % (who, sd))
        put("rtrace.%s.beyond" % k, g["steps_beyond"], snote + " traces %s %s steps beyond 5 cm" % (who, sd))
        put("rtrace.%s.at" % k, g["max_gap_step"], snote + " traces %s %s step of the max gap" % (who, sd))
    for arm, k in (("claude-opus-5-5", "opus"), ("qwen38-flash-xhigh", "qwen"), ("gemma4-26b", "gemma")):
        b = RS["behaviour"][arm]
        put("rbeh.%s.claims" % k, b["fix_claims"], snote + " behaviour %s fix_claims" % arm)
        put("rbeh.%s.claims-nofix" % k, b["fix_claims_without_fix_pose"], snote + " behaviour %s fix_claims_without_fix_pose" % arm)
    EG = RS["error_growth_by_step_kind"]
    eg = EG["gemma4-26b"]
    kind = eg["kinds"]["tag fix claimed without fix_pose"]
    if abs(sum(k["growth_m"] for k in eg["kinds"].values()) - eg["total_final_m"]) > 1e-6:
        raise SystemExit("report_assets: Gemma 4's error growth by step kind does not add up to its total")
    put("rgrow.gemma.claimed.steps", kind["steps"], snote + " error_growth_by_step_kind gemma4-26b, fix claimed without fix_pose: steps")
    put("rgrow.gemma.claimed.cm", thousands(kind["growth_m"] * 100), snote + " ... growth (m to cm)")
    put("rgrow.gemma.total.cm", thousands(eg["total_final_m"] * 100), snote + " ... total_final_m (m to cm)")
    put("rgrow.gemma.claimed.pct", "%.0f" % (100 * kind["growth_m"] / eg["total_final_m"]), snote + " ... share of the total (%)")
    for arm, k in (("claude-opus-5-5", "opus"), ("qwen38-flash-xhigh", "qwen")):
        put("rgrow.%s.total.cm" % k, "%.1f" % (EG[arm]["total_final_m"] * 100), snote + " error_growth_by_step_kind %s total_final_m (cm)" % arm)
    J = RS["jumps"]
    gl = J["gemma4-26b"]["largest"]
    put("rjump.gemma.top.n", len(gl), snote + " jumps gemma4-26b largest (count)")
    put("rjump.gemma.top.min", "%.2f" % min(x["jump_m"] for x in gl), snote + " jumps: the smallest of Gemma 4's largest (m)")
    put("rjump.gemma.top.max", "%.2f" % max(x["jump_m"] for x in gl), snote + " jumps: Gemma 4's largest (m)")
    put("rjump.gemma.top.notool", sum(1 for x in gl if x["kind"] == "claimed fix without fix_pose" and not x["tools"]),
        snote + " jumps: of Gemma 4's largest, fixes claimed with no tool call at all")
    bk = J["gemma4-26b"]["beyond_by_kind"]
    put("rjump.beyond-m", "%.1f" % J["gemma4-26b"]["beyond_m"], snote + " jumps beyond_m")
    put("rjump.gemma.beyond.claimed", bk.get("claimed fix without fix_pose", 0), snote + " jumps: Gemma 4 beyond, claimed without fix_pose")
    put("rjump.gemma.beyond.other", sum(v for k, v in bk.items() if k != "claimed fix without fix_pose"),
        snote + " jumps: Gemma 4 beyond, other kinds")
    for arm, k in (("claude-opus-5-5", "opus"), ("qwen38-flash-xhigh", "qwen")):
        if sum(J[arm]["beyond_by_kind"].values()):
            raise SystemExit("report_assets: %s now has jumps beyond the limit; check the report text" % arm)
        put("rjump.%s.max" % k, "%.2f" % max(x["jump_m"] for x in J[arm]["largest"]), snote + " jumps: %s's largest (m)" % arm)
    gg = {sd: RS["traces"][sd]["arms"]["gemma4-26b"]["vs_B2"] for sd in main}
    gpart = [g for g in gg.values() if g and g.get("first_step_beyond") is not None]
    put("rtrace.gemma.parted", len(gpart), snote + " traces: main episodes where Gemma 4's estimate parts from B2's by > 5 cm")
    put("rtrace.gemma.first.min", min(g["first_step_beyond"] for g in gpart), snote + " traces: Gemma 4's earliest first step beyond 5 cm")
    put("rtrace.gemma.first.max", max(g["first_step_beyond"] for g in gpart), snote + " traces: Gemma 4's latest first step beyond 5 cm")
    put("rtrace.gemma.gap.min", "%.0f" % (min(g["max_gap_m"] for g in gpart) * 100), snote + " traces: Gemma 4's smallest largest gap (cm)")
    put("rtrace.gemma.gap.max", "%.0f" % (max(g["max_gap_m"] for g in gpart) * 100), snote + " traces: Gemma 4's largest gap (cm)")
    gcomp = [x["composed"].get("gemma4-26b") for x in RS["slip_suspected"]["steps"]]
    put("real.sliprule.gemma.zeroed", sum(1 for c in gcomp if c is not None and c["forward_m"] == 0),
        snote + " slip_suspected: steps where Gemma 4 composed a zero move")
    put("real.sliprule.gemma.full", sum(1 for c in gcomp if c is not None and c["forward_m"] != 0),
        snote + " slip_suspected: steps where Gemma 4 composed the full move")
    put("real.sliprule.gemma.nocall", sum(1 for c in gcomp if c is None),
        snote + " slip_suspected: steps where Gemma 4 made no compose_odometry call")
    for arm, k in (("claude-opus-5-5", "opus"), ("qwen38-flash-xhigh", "qwen"), ("gemma4-26b", "gemma"), ("procedure", "proc")):
        b = RS["behaviour"][arm]
        put("rbeh.%s.calls" % k, "%.2f" % b["calls_per_step"], snote + " behaviour %s calls_per_step" % arm)
        if k != "proc":
            put("rbeh.%s.toolnames" % k, "%.0f" % (b["tool_name_agreement_with_procedure"] * 100),
                snote + " behaviour %s tool_name_agreement_with_procedure (%%)" % arm)
            put("rbeh.%s.source" % k, "%.1f" % (b["pose_source_agreement_with_procedure"] * 100),
                snote + " behaviour %s pose_source_agreement_with_procedure (%%)" % arm)
    # the steps flagged slip_suspected, where the prompt's rule 2 zeroes the move and the procedure composes it; whether
    # the move happened shows at the next tag fix (stats.json slip_suspected tag_fix_check), not in the tracked truth
    SL = RS["slip_suspected"]
    put("real.sliprule.n", SL["count"], snote + " slip_suspected count")
    real = [x for x in SL["steps"] if x["tag_fix_check"]["first_fix_step"] == x["step"]]
    slip = [x for x in SL["steps"] if x not in real]
    if len(slip) != 1:
        raise SystemExit("report_assets: the slip-flagged steps no longer split three fixed at once and one not; check the text")
    sl = slip[0]
    t = sl["tag_fix_check"]
    dm = t["distance_to_b2_fix_m"]
    if not dm["B2"] > max(dm["claude-opus-5-5"], dm["qwen38-flash-xhigh"]):
        raise SystemExit("report_assets: at the step without a fix the procedure is no longer the farther from the next fix")
    put("real.sliprule.real", len(real), snote + " slip_suspected steps with a tag fix at the flagged step (the move was real)")
    put("real.sliprule.slip.seed", sl["seed"], snote + " slip_suspected: the step with no fix at once (seed)")
    put("real.sliprule.slip.step", sl["step"], snote + " slip_suspected: that step")
    put("real.sliprule.slip.after", t["first_fix_step"] - sl["step"], snote + " steps until the first fix after it")
    put("real.sliprule.slip.b2", num(dm["B2"] * 100, 1), snote + " B2's composition to its fix (cm)")
    put("real.sliprule.slip.models", num(max(dm["claude-opus-5-5"], dm["qwen38-flash-xhigh"]) * 100, 1),
        snote + " the models' zeroed track to B2's fix (cm)")
    dist = [v for x in real for a, v in x["tag_fix_check"]["distance_to_b2_fix_m"].items()
            if a in ("B2", "claude-opus-5-5", "qwen38-flash-xhigh")]
    put("real.sliprule.real.min", num(min(dist) * 100, 0), snote + " real moves: fix to B2's, Opus's and Qwen3.8's prior estimate, min (cm)")
    put("real.sliprule.real.max", num(max(dist) * 100, 0), snote + " real moves: fix to B2's, Opus's and Qwen3.8's prior estimate, max (cm)")

    # ---- the room rehearsal in simulation (B2 and B0 only; table 1c, the real layout and range, carpet odometry)
    row = grab(src["rehearsal"], r"\*\*Table 1c\.[^\n]*\n.*?\n\| C20, 3\.0 m \|([^\n]*)", "rehearsal table 1c C20 3.0 m row")
    cells = [c.strip() for c in row.split("|")]
    fpe = cells[7].split("/")
    put("reh.b2.final", fpe[0].strip(), "evidence/M3/M3.T12/rehearsal-b2-tables.md table 1c, C20 3.0 m: final position error B2")
    put("reh.b0.final", fpe[1].strip(), "evidence/M3/M3.T12/rehearsal-b2-tables.md table 1c, C20 3.0 m: final position error B0")
    put("reh.n", 150, "evidence/M3/M3.T12/rehearsal-b2-tables.md table 1c: [150] episodes per row")
    put("reh.steps.median", cells[1].split("(")[0].strip(),
        "evidence/M3/M3.T12/rehearsal-b2-tables.md table 1c, C20 3.0 m: steps, median")
    put("real.steps.median", "%.0f" % statistics.median(e["steps"] for e in done), rnote + " median steps of the DONE episodes")

    # ---- the carpet: range ratios by direction, off the tape line (lead's criterion; batch source)
    tnote = "evidence/M3/M3.T12/batch-runner/tape/split-output.txt"
    for name, label, k in (("north", "pooled, tape down", "down"), ("south", "pooled, tape down", "down"),
                           ("north", "pooled, tape removed", "removed")):
        m = re.search(r"^%s\s+%s\s+\|\s+(\d+) x\s+([\d.-]+)\s+\|\s+(\d+) x ([\d.]+)" % (re.escape(label), name),
                      src["tape"], re.M)
        if not m:
            raise SystemExit("report_assets: cannot find %s %s in the tape split" % (label, name))
        put("slip.%s.%s.n" % (name, k), m.group(3), tnote + " %s %s, off the line (n)" % (label, name))
        put("slip.%s.%s" % (name, k), m.group(4), tnote + " %s %s, off the line (median ratio)" % (label, name))
    ew = []
    for name in ("east", "west"):
        m = re.search(r"^pooled, tape down\s+%s\s+\|\s+\d+ x\s+[\d.-]+\s+\|\s+(\d+) x ([\d.]+)" % name, src["tape"], re.M)
        if not m:
            raise SystemExit("report_assets: cannot find %s in the tape split" % name)
        ew.append(m.group(2))
    put("slip.ew.min", min(ew), tnote + " pooled, tape down, east and west, off the line: the lower median")
    put("slip.ew.max", max(ew), tnote + " pooled, tape down, east and west, off the line: the higher median")
    fnote = "evidence/M3/M3.T12/batch-runner/safety-flags/safety-flags-output.txt"
    for label, k in (("without the slip term", "without"), ("with the slip term", "with")):
        m = re.search(r"^%s \(b2-real[^)]*\): (\d+) steps; both ([\d.]+) %%, only FORWARD_10 ([\d.]+) %%, no forward move ([\d.]+) %%"
                      % label, src["flags"], re.M)
        if not m:
            raise SystemExit("report_assets: cannot find the safety-flag line %r" % label)
        put("flags.%s.none" % k, m.group(4), fnote + " " + label + ": no forward move allowed, % of steps")

    # ---- the STOP on the car
    st = grab(src["stop"], r"the car's duty 0 after \*\*([\d.]+) s\*\*, wheels still after \*\*([\d.]+) s\*\*",
              "STOP stand-test times")
    put("stop.duty-s", st[0], "evidence/M3/M3.T13/smoke.md step 4")
    put("stop.still-s", st[1], "evidence/M3/M3.T13/smoke.md step 4 (wheels still, stand)")
    put("stop.floor-s", grab(src["stop"], r"([\d.]+) s on the floor", "STOP floor time"), "evidence/M3/M3.T13/smoke.md (floor, F5)")
    put("stop.max-s", grab(src["stop"], r"\(`estop_max_s` ([\d.]+) s\)", "estop_max_s"), "evidence/M3/M3.T13/smoke.md")

    # ---- the tag pilot and the noise model the real runs used
    P, N = src["pilot"], src["noise"]
    pnote = "evidence/M1/M1.T8/fit-output.txt"
    put("pilot.frames", grab(P, r"placements analysed: \d+ \((\d+) frames\)", "pilot frames"), pnote)
    put("pilot.range-min", "%.2f" % N["min_range_m"], "configs/detector_noise.json min_range_m")
    put("pilot.range-max", "%.2f" % N["max_range_m"], "configs/detector_noise.json max_range_m")
    put("pilot.bias-a-mm", "%.1f" % (N["range_bias_m"]["a"] * 1000), "configs/detector_noise.json range_bias_m.a")
    put("pilot.bias-b-pct", "%.2f" % (abs(N["range_bias_m"]["b"]) * 100), "configs/detector_noise.json range_bias_m.b (short)")
    put("pilot.rsd-a-mm", "%.1f" % (N["range_sigma_m"]["a"] * 1000), "configs/detector_noise.json range_sigma_m.a")
    put("pilot.rsd-b-mm", "%.1f" % (N["range_sigma_m"]["b"] * 1000), "configs/detector_noise.json range_sigma_m.b (per m)")
    put("pilot.bsd", "%.2f" % N["bearing_sigma_deg"]["a"], "configs/detector_noise.json bearing_sigma_deg.a (as used)")
    put("pilot.bsd-fit", "%.2f" % float(grab(P, r"bearing sigma = ([\d.]+)", "pilot bearing sigma")), pnote + " bearing sigma")
    put("pilot.inc", "%.0f" % N["max_incidence_deg"], "configs/detector_noise.json max_incidence_deg (as used)")
    rows = [(m.group(1), float(m.group(2)), float(m.group(3)), float(m.group(4)), float(m.group(5))) for m in
            re.finditer(r"^([ADER]\d\d)\s+[ADER]\s+([\d.]+)\s+\+0\.00\s+0\.0\s+([\d.]+)\s+([+-][\d.]+)\s+\S+\s+([+-][\d.]+)",
                        P, re.M)]
    seen = [r for r in rows if r[2] > 0]
    n_place = int(grab(P, r"placements analysed: (\d+) \(", "placements analysed"))
    frames = int(grab(P, r"placements analysed: \d+ \((\d+) frames\)", "pilot frames"))
    per = frames // n_place
    put("pilot.frames-undetected", per * (n_place - len(seen)), pnote + " frames at the placements where no tag was found")
    put("pilot.rel-max-pct", "%.1f" % max(abs(r[3]) / r[1] * 100 for r in seen),
        pnote + " largest placement median range error as a share of the range")
    put("pilot.places", n_place, pnote + " placements analysed")
    put("pilot.model-frames", N["source"]["n_frames"], "configs/detector_noise.json source n_frames (the model's frames)")
    put("pilot.model-places", N["source"]["n_placements"], "configs/detector_noise.json source n_placements")
    a, b = N["range_bias_m"]["a"], N["range_bias_m"]["b"]
    put("pilot.resid-max-cm", "%.1f" % (max(abs(r[3] - (a + b * r[1])) for r in seen) * 100),
        pnote + " largest placement median range error about the bias line (detector_noise.json a + b r)")
    same = {}
    for r in seen:
        same.setdefault(r[1], []).append(r[4])
    pairs = [max(v) - min(v) for v in same.values() if len(v) > 1]
    put("pilot.berr-pair", "%.2f" % max(pairs), pnote + " bearing error difference between two placements at the same range")
    put("pilot.height-cm", "%.1f" % (float(grab(P, r"tag centre height seen: median ([\d.]+) m", "tag height")) * 100),
        pnote + " tag centre height seen")
    berr = [float(m.group(1)) for m in re.finditer(r"^[ADER]\d\d\s+[ADER]\s+[\d.]+\s+\+0\.00\s+0\.0\s+1\.00\s+\S+\s+\S+\s+([+-][\d.]+)", P, re.M)]
    put("pilot.berr-max", num(max(berr), 1), pnote + " largest median bearing error over the detected placements")
    put("pilot.berr-min", num(min(berr), 1), pnote + " smallest median bearing error over the detected placements")

    # ---- where the judge's calibration is thin (evidence/M4/M4.T11/pilot_summary.json)
    J = src["pilot_summary"]["judge"]
    jnote = "evidence/M4/M4.T11/pilot_summary.json judge"
    if J["selected"] != "sol":
        raise SystemExit("report_assets: the selected judge is not Sol; check the report text")
    put("judge.sol.wrong", "%.2f" % J["sol"]["kl_exact_by_kind"]["wrong"], jnote + " sol kl_exact_by_kind wrong")
    put("judge.inter.n", J["inter_judge_n"], jnote + " inter_judge_n")
    put("judge.inter.kappa-faithful", num(J["inter_kappa_faithful"], 2), jnote + " inter_kappa_faithful")
    put("judge.inter.exact-faithful", "%.0f" % (J["inter_exact_faithful"] * 100), jnote + " inter_exact_faithful (%)")
    put("judge.inter.kappa-uncertainty", num(J["inter_kappa_uncertainty"], 2), jnote + " inter_kappa_uncertainty")

    # ---- the mounted tags (the world file) against the layout
    W = {t["uid"]: t for t in src["world"]["tags"]}
    moved = []
    for t in L["tags"]:
        w = W.get(t["uid"])
        if w is None:
            raise SystemExit("report_assets: tag %s of the layout is not in the world file" % t["uid"])
        d = math.hypot(w["x_m"] - t["x_m"], w["y_m"] - t["y_m"])
        if d > 0.005:
            moved.append((t["uid"], t["id"], d))
    if len(moved) != 1:
        raise SystemExit("report_assets: %d tags were mounted away from their nominal place; rewrite the text" % len(moved))
    put("room.moved.uid", moved[0][0], "configs/arenas/real-room.json against layout-2/layout.json")
    put("room.moved.id", moved[0][1], "configs/arenas/real-room.json against layout-2/layout.json")
    put("room.moved.cm", "%.0f" % (moved[0][2] * 100), "configs/arenas/real-room.json against layout-2/layout.json")
    # the ordinary northward shortfall over the three FORWARD_25 moves between the flag and the next fix (steps 41-43,
    # roughly northward), at the measured northward ratio off the tape line: 3 x 0.25 m x (1 - ratio)
    put("real.sliprule.shortfall-cm", "%.0f" % (3 * 0.25 * (1 - float(out["slip.north.down"][0])) * 100),
        "3 x 0.25 m (three FORWARD_25) x (1 - slip.north.down, the northward ratio off the tape line), in cm")

    # ---- the closed loop on the car: Opus 5.5 drives; one key set per batch (closedloop.<set>.*): prompt20 is
    # opus-real-01 (the study prompt, rule 3 at 2.0 m) with its R1 rehearsals, prompt30 the rerun with the room prompt
    C = src["car_cl"]
    knote = "evidence/M3/M3.T18/closed-loop-2026-11-29/result.json"
    if C.get("schema") != "bm.closed_loop_car/2" or "prompt20" not in C["sets"]:
        raise SystemExit("report_assets: the closed-loop record is not per set or has no prompt20 set")
    for sname, S in C["sets"].items():
        p, sn = "closedloop.%s." % sname, knote + " sets %s " % sname
        b = S["batch"]
        if (b["prompt"] or {}).get("file") != S["prompt"] or not b["real_car"]:
            raise SystemExit("report_assets: set %s's batch did not run its prompt on the car" % sname)
        T = S["totals"]
        if abs(T["cost_usd"] - b["spent_usd"]) > 0.005:
            raise SystemExit("report_assets: set %s's episode costs are not the batch's spend ledger" % sname)
        put(p + "batch", b["name"], sn + "batch name")
        put(p + "prompt-limit-m", "%.1f" % S["prompt_range_limit_m"], sn + "prompt_range_limit_m (rule 3, read from the prompt file)")
        put(p + "episode-cap-min", "%d" % round(b["episode_wall_s"] / 60), sn + "batch episode_wall_s (the batch tool's default limit)")
        cm_ = S["car_moves"]
        if cm_ is None or cm_["logged"] != b["moves_sent"] or cm_["without_result"]:
            raise SystemExit("report_assets: set %s's move logs are missing or do not match the batch's moves sent" % sname)
        put(p + "moves-logged", cm_["logged"], sn + "car_moves logged (the recorder's move logs: every move the batch sent)")
        put(p + "stalls", cm_["stall"], sn + "car_moves stall (moves the firmware flagged as stalled)")
        put(p + "bumps", cm_["bump"], sn + "car_moves bump")
        put(p + "slip-steps", sum(e["slip_suspected_steps"] for e in S["episodes"]), sn + "episodes slip_suspected_steps, summed")
        put(p + "n", T["episodes"], sn + "totals episodes")
        put(p + "done", T["done"], sn + "totals done (ended by DONE)")
        for k, f in (("steps", "steps"), ("moves", "moves"), ("refused", "refused_move_calls"),
                     ("estops", "emergency_stops"), ("asks", "asks"), ("fallbacks", "fallbacks"),
                     ("executor-refused", "executor_refused")):
            put(p + k, T[f], sn + "totals " + f)
        put(p + "cost-usd", "%.2f" % T["cost_usd"], sn + "totals cost_usd (= the batch's spend ledger)")
        for k, f in (("lat", "decision_latency_s"), ("cycle", "step_cycle_s")):
            for q in ("median", "min", "max", "p95"):
                put(p + "%s.%s" % (k, q), "%.1f" % T[f][q], sn + "totals %s %s (s)" % (f, q))
        rl = T["range_limit"]
        if rl["beyond_room_limit"]:
            raise SystemExit("report_assets: set %s has detections beyond 3.0 m; the band 2.0-3.0 m is not all" % sname)
        put(p + "detections", rl["detections"], sn + "totals range_limit detections")
        put(p + "band2-3", rl["beyond_prompt_limit"], sn + "totals range_limit beyond_prompt_limit (2.0 to 3.0 m)")
        put(p + "band2-3-rejected", rl["beyond_and_rejected"], sn + "totals range_limit beyond_and_rejected")
        put(p + "band2-3-used", rl["beyond_and_used"], sn + "totals range_limit beyond_and_used (matched or new)")
        pa = [e["summary"]["procedure_agreement"] for e in S["episodes"]]
        put(p + "decision-agree", sum(round(x["decision"] * x["steps_compared"]) for x in pa),
            sn + "episodes summary procedure_agreement: steps whose decision is the coded procedure's on the same input")
        put(p + "decision-compared", sum(x["steps_compared"] for x in pa), sn + "episodes summary procedure_agreement steps_compared")
        f1 = [e["tools"]["f1"] for e in S["episodes"]]
        put(p + "f1.min", "%.2f" % min(f1), sn + "episodes tools f1 (estimation tools against the procedure's calls), lowest")
        put(p + "f1.max", "%.2f" % max(f1), sn + "episodes tools f1, highest")
        proc = src["car_cl_proc"].get(sname)
        pnote2 = "evidence/M3/M3.T18/closed-loop-2026-11-29/procedure-replay-%s.json" % sname
        starts = [e["scenario"] for e in S["episodes"]]
        if len(set(starts)) != len(starts):
            raise SystemExit("report_assets: set %s has two episodes from one start; give them their own keys" % sname)
        for e in S["episodes"]:
            q, en = p + e["scenario"].lower() + ".", sn + "episodes " + e["episode"] + " "
            f, b0 = e["final_error"], e["b0_final_error"]
            asked = e["ended_by"] == "error" and e["detail"].startswith("no_progress") and "last decision ASK" in e["detail"]
            capped = e["ended_by"] == "latch" and e["halt_after"] == "episode_wall_clock"
            if not (e["ended_by"] == "DONE" or asked or capped):
                raise SystemExit("report_assets: %s %s ended by %s; give it an outcome text" % (sname, e["episode"], e["ended_by"]))
            put(q + "outcome", "DONE" if e["ended_by"] == "DONE" else "asked for help" if asked else
                "halted at the %d-minute episode cap" % round(b["episode_wall_s"] / 60), en + "ended_by, detail, halt")
            put(q + "executor-refused", e["executor_refused"], en + "executor_refused (a move refused when a halt arrived)")
            put(q + "steps", e["summary"]["steps"], en + "summary steps")
            if e["slip_suspected_at"]:
                put(q + "slip-step", e["slip_suspected_at"][0], en + "slip_suspected_at (the first such step)")
            put(q + "moves", e["summary"]["moves_executed"], en + "summary moves_executed")
            put(q + "refused", e["summary"]["refused_move_calls"], en + "summary refused_move_calls")
            put(q + "asks", e["asks"], en + "asks")
            put(q + "tracked-error-cm", num(f["vs_tracked_m"] * 100, 1), en + "final_error vs_tracked_m (m to cm)")
            put(q + "b0-tracked-error-cm", num(b0["vs_tracked_m"] * 100, 1), en + "b0_final_error vs_tracked_m (m to cm)")
            if f["vs_end_circle_m"] is None:
                put(q + "end-error", "none (no end circle)", en + "end_circle_why: %s" % e["end_circle_why"])
            else:
                put(q + "end-error-cm", num(f["vs_end_circle_m"] * 100, 1), en + "final_error vs_end_circle_m (m to cm)")
                put(q + "end-error", num(f["vs_end_circle_m"] * 100, 1) + " cm", en + "final_error vs_end_circle_m, as text")
                put(q + "b0-end-error-cm", num(b0["vs_end_circle_m"] * 100, 1), en + "b0_final_error vs_end_circle_m (m to cm)")
                put(q + "circle-tags", e["end_circle"]["n_tags"], en + "end_circle n_tags")
            put(q + "cost-usd", "%.2f" % e["cost_usd"], en + "cost_usd")
            put(q + "lat-median", "%.1f" % e["decision_latency_s"]["median"], en + "decision_latency_s median (s)")
            put(q + "tags", e["map"]["tags_found"], en + "map tags_found (an entry within 0.30 m of a surveyed tag of its ID)")
            put(q + "confirmed", e["map"]["confirmed"], en + "map confirmed")
            put(q + "phantoms", e["map"]["phantoms"], en + "map phantoms")
            put(q + "fixes", e["summary"]["pose_sources"].get("position_fix", 0) + e["summary"]["pose_sources"].get("beacon_fix", 0),
                en + "pose_sources position_fix + beacon_fix")
            put(q + "detections", e["range_limit"]["detections"], en + "range_limit detections")
            put(q + "band2-3", e["range_limit"]["beyond_prompt_limit"], en + "range_limit beyond_prompt_limit (2.0 to 3.0 m)")
            put(q + "band2-3-rejected", e["range_limit"]["beyond_and_rejected"], en + "range_limit beyond_and_rejected")
            put(q + "only-band-steps", e["range_limit"]["steps_with_only_detections_beyond"],
                en + "range_limit steps_with_only_detections_beyond (every detection of the step beyond 2.0 m)")
            put(q + "det-steps", e["range_limit"]["steps_with_detections"], en + "range_limit steps_with_detections")
            if e["steps_with_no_move_allowed"]:
                put(q + "no-move-steps", e["steps_with_no_move_allowed"], en + "steps_with_no_move_allowed")
                put(q + "wall-m", "%.2f" % e["end_to_wall"]["m"], en + "end_to_wall m (the tracked end pose to the nearest wall)")
            rows = (proc or {}).get("errors", {})
            if str(e["seed"]) in rows.get("procedure", {}):
                if abs(rows["B2"][str(e["seed"])]["vs_end_circle_m"] - f["vs_end_circle_m"]) > 1e-9:
                    raise SystemExit("report_assets: the procedure replay's live-driver column is not the closed-loop result")
                put(q + "proc-end-error-cm", num(rows["procedure"][str(e["seed"])]["vs_end_circle_m"] * 100, 1),
                    pnote2 + " errors procedure %s vs_end_circle_m (the coded procedure replayed on Opus's observations)" % e["seed"])
        # R1: the rehearsals; the main rehearsal batch has all the starts, a second one rehearsed S4 from the resumed pose
        if not S["rehearsal_episodes"]:
            put(p + "rehearsal", "none", sn + "no_rehearsal: %s" % S["no_rehearsal"])
            continue
        R = S["rehearsal_episodes"]
        put(p + "rehearsal", "%d of %d DONE" % (S["rehearsal_totals"]["done"], S["rehearsal_totals"]["episodes"]),
            sn + "rehearsal_totals done of episodes")
        put(p + "rehearsal.n", S["rehearsal_totals"]["episodes"], sn + "rehearsal_totals episodes")
        put(p + "rehearsal.done", S["rehearsal_totals"]["done"], sn + "rehearsal_totals done")
        for r in R:
            q = p + "rehearsal.%s%s." % (r["scenario"].lower(), "" if r["batch"] == S["rehearsal_main"] else "-resumed")
            rn = sn + "rehearsal_episodes %s %s " % (r["batch"], r["episode"])
            put(q + "outcome", r["ended_by"], rn + "ended_by")
            put(q + "steps", r["summary"]["steps"], rn + "summary steps")
            put(q + "sim-error-cm", num(r["final_error"]["vs_sim_truth_m"] * 100, 1), rn + "final_error vs_sim_truth_m")
            if r["final_error"]["vs_end_circle_m"] is not None:
                put(q + "end-error-cm", num(r["final_error"]["vs_end_circle_m"] * 100, 1), rn + "final_error vs_end_circle_m")
        put(p + "rehearsal.sim-max-cm", num(max(r["final_error"]["vs_sim_truth_m"] for r in R) * 100, 1),
            sn + "rehearsal_episodes: the largest Opus error against the simulator's own pose")
        put(p + "rehearsal.b0-max-cm", num(max(r["b0_final_error"]["vs_sim_truth_m"] for r in R) * 100, 1),
            sn + "rehearsal_episodes: the largest B0 error against the simulator's own pose")
        put(p + "rehearsal.cost-usd", "%.2f" % sum(x["spent_usd"] for x in S["rehearsal_batches"].values()),
            sn + "rehearsal_batches spent_usd, summed")
        rr_ = S["rehearsal_totals"]["range_limit"]
        put(p + "rehearsal.detections", rr_["detections"], sn + "rehearsal_totals range_limit detections")
        put(p + "rehearsal.band2-3", rr_["beyond_prompt_limit"], sn + "rehearsal_totals range_limit beyond_prompt_limit")
        put(p + "rehearsal.band2-3-rejected", rr_["beyond_and_rejected"], sn + "rehearsal_totals range_limit beyond_and_rejected")
    # the Pico through both batches (backend/steps.jsonl car_state): no reboot, one micro-ROS session, uptime continuous
    P20, P30 = C["sets"]["prompt20"]["pico"], C["sets"]["prompt30"]["pico"]
    gap = (P30["uptime_ms_first"] - P20["uptime_ms_last"]) / 1000.0 - (P30["t_first"] - P20["t_last"])
    if P20["boots"] != [0] or P30["boots"] != [0] or P20["sessions"] != [1] or P30["sessions"] != [1] \
            or not (P20["uptime_monotonic"] and P30["uptime_monotonic"]) or abs(gap) > 5.0:
        raise SystemExit("report_assets: the Pico rebooted or reconnected during or between the closed-loop batches")
    put("pico.k2s.batch-uptime-h", "%.1f" % (P30["uptime_ms_last"] / 3.6e6),
        knote + " sets prompt30 pico uptime_ms_last (hours; boots 0 and one micro-ROS session at every step of both sets)")
    put("pico.k2s.batch-boots", P30["boots"][0], knote + " sets prompt20/prompt30 pico boots")
    # what V-G and VI say of the two sets (rewrite the text if a guard fires)
    for sname, S in C["sets"].items():
        T = S["totals"]
        # (a row the latch ended before the request counts as a step error and an invalid report in summarize, but no
        # model was asked: halted_without_request)
        if T["refused_move_calls"] or T["emergency_stops"] or T["fallbacks"] \
                or any(e["summary"]["step_errors"] != e["summary"]["halted_without_request"] for e in S["episodes"]) \
                or any(round(e["summary"]["valid_rate"] * e["summary"]["steps"]) + e["summary"]["halted_without_request"]
                       != e["summary"]["steps"] for e in S["episodes"]):
            raise SystemExit("report_assets: set %s refused a move call, stopped, fell back or had an invalid report" % sname)
    S30 = C["sets"]["prompt30"]
    if [(e["scenario"], e["ended_by"]) for e in S30["episodes"]] != [("S1", "DONE"), ("S2", "DONE"), ("S4", "latch")] \
            or S30["totals"]["asks"] or S30["totals"]["executor_refused"] != 1 or S30["rehearsal_episodes"] \
            or out["closedloop.prompt30.decision-agree"][0] != out["closedloop.prompt30.decision-compared"][0]:
        raise SystemExit("report_assets: the prompt30 set is not S1, S2 DONE and S4 at the cap, with the procedure's "
                         "decisions, no ASK and no rehearsal; rewrite V-G")
    S20 = C["sets"]["prompt20"]
    if [(e["scenario"], e["ended_by"]) for e in S20["episodes"]] != [("S1", "DONE"), ("S2", "error"), ("S4", "DONE")] \
            or S20["episodes"][1]["final_error"]["vs_end_circle_m"] is not None:
        raise SystemExit("report_assets: the prompt20 set is not S1 DONE, S2 no_progress without a circle, S4 DONE")
    dep = S20["episodes"][1]["procedure_departures"]
    if not dep or "E2 abandon branch" not in dep[0]["procedure"] or \
            any(d["agent"] != "ASK" or d["procedure"] != "TURN_LEFT_30" for d in dep[1:]):
        raise SystemExit("report_assets: prompt20 S2 no longer meets the E2 abandon branch and then a turn; rewrite V-G")
    if S20["totals"]["asks"] != len(dep) - 1 or out["closedloop.prompt20.slip-steps"][0] != "1" \
            or out["closedloop.prompt30.slip-steps"][0] != "0" or out["closedloop.prompt20.stalls"][0] != "0" \
            or out["closedloop.prompt30.stalls"][0] != "0" or out["closedloop.prompt30.executor-refused"][0] != "1":
        raise SystemExit("report_assets: the closed loop's ASKs, slip flags, stalls or refused moves changed; rewrite")
    if S20["episodes"][2]["final_error"]["vs_end_circle_m"] >= C_proc_s4(src):
        raise SystemExit("report_assets: the replayed procedure no longer ends farther from prompt20 S4's circle; rewrite")
    # what deviation 14 says of the prompt20 set: every detection from 2.0 to 3.0 m rejected, on the car and in rehearsal
    S20 = C["sets"]["prompt20"]
    if S20["totals"]["range_limit"]["beyond_and_used"] or S20["rehearsal_totals"]["range_limit"]["beyond_and_used"]:
        raise SystemExit("report_assets: the prompt20 set used a detection beyond 2.0 m; rewrite deviation 14")
    # context, not paired: the live B2's end-circle errors on the real B2 episodes from the same starts (2026-11-25)
    for sc in ("S1", "S2", "S4"):
        v = [i["b2_vs_end_circle_m"] * 100 for i in C["b2_same_start"].get(sc, []) if i["b2_vs_end_circle_m"] is not None]
        if v:
            put("closedloop.b2.%s.min" % sc.lower(), num(min(v), 1), knote + " b2_same_start %s: the smallest B2 error (cm)" % sc)
            put("closedloop.b2.%s.max" % sc.lower(), num(max(v), 1), knote + " b2_same_start %s: the largest B2 error (cm)" % sc)

    # ---- the new right motor (2026-11-28) and the Pico on buildK2s_b5ab4159
    f2note = "evidence/M3/M3.T6/floor-check-2026-11-28.md"
    old, new = grab(src["floor2"], r"F4 replaced the right wheel's encoder\s+scale in `configs/car.json`: ([\d,]+) → ([\d,]+) counts",
                    "the right wheel's old and new scale")
    if float(new.replace(",", "")) != src["car"]["values"]["enc_ticks_per_m_right"]["value"]:
        raise SystemExit("report_assets: configs/car.json's right-wheel scale is not the floor check's")
    put("motor.right.old", old, f2note + " F4 (the old right motor, tape, 2026-11-25)")
    put("motor.right.new", new, f2note + " F4 (the new right motor, wall tags and gyro); = configs/car.json")
    bt = grab(src["floor2"], r"\| pooled \| [\d,]+ / [\d,]+ \| [\d.]+° \| [\d.]+ m \| \*\*([\d,]+)\*\* \| [\d,]+ / ([\d,]+) \|",
              "the pooled right-wheel scale and the tag-distance check")
    if bt[0] != new:
        raise SystemExit("report_assets: the floor check's pooled table is not its F4 value")
    put("motor.right.by-tags", bt[1], f2note + " pooled table: the right wheel's scale by the tag distance (the check)")
    put("motor.right.check", grab(src["floor2"], r"tags over odometry over the pooled straights\s+([\d.]+)", "the F4 ratio"),
        f2note + " F4: tags over odometry over the pooled straights at the new scale")
    up = int(grab(src["floor2"], r"`uptime_ms` ([\d,]+)", "the Pico's uptime").replace(",", ""))
    put("pico.k2s.uptime-min", "%d" % (up // 60000), f2note + " uptime_ms on buildK2s_b5ab4159, whole minutes")
    return out


def C_proc_s4(src):
    """The coded procedure's end-circle error on prompt20's S4 episode, replayed on Opus's observations (m)."""
    S = src["car_cl"]["sets"]["prompt20"]
    seed = str(next(e["seed"] for e in S["episodes"] if e["scenario"] == "S4"))
    return src["car_cl_proc"]["prompt20"]["errors"]["procedure"][seed]["vs_end_circle_m"]


# ---------------------------------------------------------------- tables
def table_study(n):
    def v(key):
        return n[key][0]

    cols = ["b0", "b1", "b2", "opus", "qwen", "gemma"]

    def row(label, keys, blank=()):
        cells = [("" if c in blank else v(keys % c) if isinstance(keys, str) else keys(c)) for c in cols]
        return "%s & %s \\\\" % (label, " & ".join(cells))

    llm_only = ("b0", "b1", "b2")
    L = [HEADER,
         "\\begin{table*}[t]",
         "\\caption{Main Study, Kinematic Simulation, Replay: Results per Arm on the %s Held-Out Seeds (2\\,\\%% "
         "Odometry Over-Read; One Run per Seed)}" % v("n.seeds"),
         "\\label{tab:study}", "\\centering", "\\scriptsize", "\\renewcommand{\\arraystretch}{1.1}",
         "\\setlength{\\tabcolsep}{4.5pt}",
         "\\begin{tabular}{l cccccc}", "\\hline",
         " & B0 & B1 & B2 & Opus 5.5 & Qwen3.8 & Gemma 4 \\\\",
         "Metric (median over seeds unless noted) & dead reck. & factor graph & coded proc. & "
         "\\multicolumn{3}{c}{LLM agent (L2)} \\\\", "\\hline",
         row("ATE-RMSE (cm), primary endpoint", "ate.%s.median"),
         row("\\quad mean [95\\,\\% bootstrap interval]",
             lambda c: "%s [%s, %s]" % (v("ate.%s.mean" % c), v("ate.%s.ci-lo" % c), v("ate.%s.ci-hi" % c))),
         row("\\quad range", lambda c: "%s--%s" % (v("ate.%s.min" % c), v("ate.%s.max" % c))),
         row("Pose score (0--1)", "score.%s"),
         row("Final position error (cm)", "final.%s"),
         row("Heading RMSE (deg)", "heading.%s"),
         row("Map ID precision / recall (0--1)",
             lambda c: "%s / %s" % (v("map.prec.%s" % c), v("map.rec.%s" % c)), blank=("b0",)),
         row("Map RMSE over correct entries (cm)", "map.rmse.%s", blank=("b0",)),
         row("Phantom map entries (total)", "phantoms.%s", blank=("b0",)),
         row("Association precision, all / duplicated IDs",
             lambda c: "%s / %s" % (v("assoc.prec.%s" % c), v("assoc.dup.%s" % c)), blank=("b0", "b1")),
         row("Association recall (0--1)", "assoc.rec.%s", blank=("b0", "b1")),
         "\\hline",
         row("Tool-call F1 against the procedure (0--1)", "f1.%s", blank=llm_only),
         row("\\quad precision / recall",
             lambda c: "%s / %s" % (v("prec.%s" % c), v("rec.%s" % c)), blank=llm_only),
         row("Pose source as the procedure (0--1)", "source.%s", blank=llm_only),
         row("Valid-report rate (0--1)", "valid.%s", blank=llm_only),
         row("Fallbacks / repaired reports (total)",
             lambda c: "%s / %s" % (v("fallbacks.%s" % c), v("repaired.%s" % c)), blank=llm_only),
         row("Unverified fix claims (total)", "unverified.%s", blank=llm_only),
         row("Pose / map state violations (mean, \\%)",
             lambda c: "%s / %s" % (v("viol.pose.%s" % c), v("viol.map.%s" % c)), blank=llm_only),
         row("Tool-error results (total)", "toolerr.%s", blank=llm_only),
         "\\hline",
         row("Note rubric, mean [95\\,\\%] (0--1)",
             lambda c: "%s [%s, %s]" % (v("rubric.%s" % c), v("rubric.%s.lo" % c), v("rubric.%s.hi" % c)),
             blank=llm_only),
         row("\\quad notes failing the faithfulness gate",
             lambda c: "%s / %s" % (v("rubric.%s.gate" % c), v("rubric.%s.n" % c)), blank=llm_only),
         row("Step latency, pooled over steps, p50 / p95 (s)",
             lambda c: "%s / %s" % (v("lat.p50.%s" % c), v("lat.p95.%s" % c)), blank=llm_only),
         row("API cost per seed (US\\$)", "cost.seed.%s", blank=llm_only),
         "\\hline", "\\end{tabular}", "",
         "\\vspace{2pt}",
         "\\begin{minipage}{\\textwidth}",
         "\\scriptsize B2 also chose the moves of every log. Totals are over the %s seeds (%s steps per arm). "
         "Latency was measured with %s seeds sharing a server (%s for Gemma~4), so it is not a closed-loop latency; "
         "the two local models ran on the author's GPU at no API cost. Map RMSE is over correct entries only, so an "
         "arm with fewer correct entries is measured on a smaller set."
         % (v("n.seeds"), v("n.steps"), v("workers.opus"), v("workers.gemma")),
         "\\end{minipage}", "\\end{table*}", ""]
    return "\n".join(L)


def table_tests(n):
    def v(key):
        return n[key][0]

    L = [HEADER, "\\begin{table}[t]",
         "\\caption{Pre-Registered Tests on the Per-Seed ATE (cm; $n=%s$ Seeds)}" % v("n.seeds"),
         "\\label{tab:tests}", "\\centering", "\\scriptsize", "\\renewcommand{\\arraystretch}{1.12}",
         "\\setlength{\\tabcolsep}{2.5pt}",
         "\\begin{tabular}{@{}l c c c l@{}}", "\\hline",
         "Comparison & Estimate [exact 95\\,\\%] & $-$/$+$/0 & $p_{\\mathrm{Holm}}$ & $H_0$ \\\\", "\\hline",
         "\\multicolumn{5}{@{}l}{\\textit{Family 1 (primary), H1: arm $-$ B0 $<0$, one-sided}} \\\\"]
    for k, name in (("opus", "Opus 5.5"), ("qwen", "Qwen3.8"), ("gemma", "Gemma 4")):
        outcome = v("h1.%s.reject" % k)
        if outcome == "rejected":
            outcome += "" if v("h1.%s.practical" % k) == "yes" else "$^{c}$"
        mark = "$^{a}$" if v("h1.%s.test" % k) == "sign" else ""
        L.append("%s%s & %s [%s, %s] & %s/%s/%s & %s & %s \\\\" % (
            name, mark, v("h1.%s.est" % k), v("h1.%s.lo" % k), v("h1.%s.hi" % k), v("h1.%s.better" % k),
            v("h1.%s.worse" % k), v("h1.%s.tied" % k), v("h1.%s.p-holm" % k), outcome))
    L.append("\\multicolumn{5}{@{}l}{\\textit{Family 2, H2: arm within twice B1; not tested (serial gate)}} \\\\")
    L.append("\\multicolumn{5}{@{}l}{\\textit{H4 pairs, two-sided (Friedman $p=%s$, $W=%s$)}} \\\\"
             % (v("h4.p"), v("h4.w")))
    for k, name in (("opus-qwen", "Opus $-$ Qwen3.8"), ("opus-gemma", "Opus $-$ Gemma 4"),
                    ("qwen-gemma", "Qwen3.8 $-$ Gemma 4")):
        L.append("%s & %s [%s, %s] & $n=%s^{b}$ & %s & %s \\\\" % (
            name, v("h4.%s.est" % k), v("h4.%s.lo" % k), v("h4.%s.hi" % k), v("h4.%s.n" % k),
            v("h4.%s.p-holm" % k), v("h4.%s.reject" % k)))
    L += ["\\hline", "\\end{tabular}", "", "\\vspace{2pt}",
          "\\begin{minipage}{\\columnwidth}",
          "\\scriptsize Estimates are Hodges--Lehmann with exact intervals over all %s differences; "
          "$-$/$+$/0 counts seeds where the arm was better, worse or tied. Practical support needs the interval's "
          "upper end below $-$%s\\,cm. $^{a}$Sign test and sample median (skewness $G_1=%s$, above 1). "
          "$^{b}$Seeds with a non-zero difference. $^{c}$Not supported in practice: the interval reaches above "
          "$-$%s\\,cm." % (v("n.seeds"), v("sesoi.cm"), v("h1.gemma.g1"), v("sesoi.cm")),
          "\\end{minipage}", "\\end{table}", ""]
    return "\n".join(L)


LABEL_NUDGE = {"T11": (0.0, -0.2), "T01": (0.0, -0.17)}     # figure cm at the report's scale; by tag, not by ID


def figure_room(src, scale=1.2):
    """The room, its driving area and the mounted tags as TikZ (plan view seen from above; 1 m = `scale` cm).

    Seen from above with the desk wall along the bottom (evidence/M3/M3.T10/room-survey.md): the room's x axis runs
    up the page and its y axis from right to left, so corner 5 is bottom right and the 295 cm wall is on the right.
    Until 2026-11-25 the figure drew y left to right, a mirror image of the room. The tag centres are the world
    file's (configs/arenas/real-room.json: the tags as mounted)."""
    L = src["layout"]
    W = {t["uid"]: t for t in src["world"]["tags"]}
    s = scale

    def fx(x, y):           # figure coordinates of a room point
        return -y * s, x * s

    def pt(x, y):
        return "(%.3f,%.3f)" % fx(x, y)

    order = ["corner 5", "corner 4", "corner 3", "corner 2", "corner 1"]
    wall = " -- ".join(pt(*L["corners_m"][c]) for c in order) + " -- cycle"
    drive = " -- ".join(pt(*p) for p in L["drive_polygon_m"]) + " -- cycle"
    left = min(fx(*L["corners_m"][c])[0] for c in order)
    d = L["desk_box_m"]
    dup = {u for pair in L["duplicates"] for u in pair}
    out = [HEADER, "\\begin{figure}[t]", "\\centering",
           "\\begin{tikzpicture}[font=\\scriptsize, x=1cm, y=1cm]",
           "\\fill[black!6] %s;" % drive,
           "\\draw[dashed, line width=0.4pt] %s;" % drive,
           "\\draw[line width=0.8pt] %s;" % wall,
           "\\draw[fill=black!22, line width=0.4pt] %s rectangle %s;" % (pt(d["x0"], d["y0"]), pt(d["x1"], d["y1"])),
           "\\node at (%.3f,%.3f) {desk};" % fx((d["x0"] + d["x1"]) / 2, (d["y0"] + d["y1"]) / 2)]
    for t in L["tags"]:
        w = W[t["uid"]]
        a = math.radians(t["normal_deg"])
        nx, ny = math.cos(a), math.sin(a)                     # the tag's normal points into the room
        px, py = fx(w["x_m"], w["y_m"])
        ox, oy = fx(nx, ny)                                   # the normal in figure axes (scaled by s)
        lx, ly = px + ox / s * 0.27, py + oy / s * 0.27
        dx, dy = LABEL_NUDGE.get(t["uid"], (0.0, 0.0))      # keep a label off a neighbour or the dashed line
        lx, ly = lx + dx * s / 1.2, ly + dy * s / 1.2
        style = "fill=black" if t["uid"] in dup else "fill=white"
        out.append("\\node[draw, %s, minimum size=3.2pt, inner sep=0pt] at (%.3f,%.3f) {};" % (style, px, py))
        out.append("\\node[inner sep=0pt] at (%.3f,%.3f) {%d};" % (lx, ly, t["id"]))
    x0 = left + 0.25 * s
    out += ["\\draw[line width=0.6pt] (%.3f,-0.42) -- (%.3f,-0.42);" % (x0, x0 + s),
            "\\node[anchor=west] at (%.3f,-0.42) {1\\,m};" % (x0 + s + 0.05),
            "\\node[anchor=west] at (%.3f,-0.42) {$\\blacksquare$ ID used twice\\quad $\\square$ ID used once};"
            % (x0 + s + 0.75),
            "\\end{tikzpicture}",
            "\\caption{The real arena seen from above, desk wall at the bottom, with the %d AprilTags as mounted and "
            "their IDs. The dashed outline is the desk-side edge of the driving area. Every tag hangs at its planned "
            "place except one, moved along its wall for an outlet (Section~\\ref{sec:setup}).}" % len(L["tags"]),
            "\\label{fig:room}", "\\end{figure}", ""]
    return "\n".join(out)


REAL_MARK = {"B0": ("circle", "draw=black!60, fill=white", "B0, dead reckoning"),
             "B2": ("rectangle", "draw=black, fill=black", "B2, coded procedure"),
             "claude-opus-5-5": ("diamond", "draw=black, fill=black!35", "Opus 5.5"),
             "qwen38-flash-xhigh": ("regular polygon, regular polygon sides=3", "draw=black, fill=white", "Qwen3.8"),
             "gemma4-26b": ("star, star points=5", "draw=black, fill=white", "Gemma 4")}


def real_episodes():
    """The per-episode final errors against the end circle, from result.md's first per-episode table:
    [(episode label, start, steps, {arm: cm})]. Arms are the table's columns after `logged truth off`."""
    text = (REAL / "result.md").read_text().split("Listed apart")[0]
    head = re.search(r"^\| Episode \| Scenario \| Steps \| end circle \| logged truth off \| (.*?) \|$", text, re.M)
    if not head:
        raise SystemExit("report_assets: result.md's per-episode table header changed")
    arms = [a.strip() for a in head.group(1).split("|")]
    rows = []
    for m in re.finditer(r"^\| (b2-real-\d+ ep\d+)-a1 \| (S\d) \| (\d+) \| [^|]+ \| [^|]+ \| (.*?) \|$", text, re.M):
        vals = [float(v) for v in m.group(4).split("|")]
        rows.append((m.group(1), m.group(2), int(m.group(3)), dict(zip(arms, vals))))
    return rows


def figure_real(src):
    """Per-episode final-position error against the end circle, every replayed arm, log scale (TikZ)."""
    rows = real_episodes()
    arms = [a for a in REAL_MARK if a in rows[0][3]]
    w, h = 0.86, 3.4                               # cm per episode, plot height in cm
    top = max(v for _e, _s, _n, vals in rows for a, v in vals.items() if a in arms)
    lo, hi = 1.0, next(t for t in (150.0, 600.0, 1500.0, 6000.0) if t >= top * 1.1)
    def y(v):
        return h * (math.log10(max(v, lo)) - math.log10(lo)) / (math.log10(hi) - math.log10(lo))
    out = [HEADER, "\\begin{figure}[t]", "\\centering",
           "\\begin{tikzpicture}[font=\\scriptsize, x=1cm, y=1cm]",
           "\\draw[line width=0.4pt] (0,0) -- (0,%.3f);" % h,
           "\\draw[line width=0.4pt] (0,0) -- (%.3f,0);" % (w * (len(rows) + 0.4))]
    for t in [t for t in (1, 3, 10, 30, 100, 300, 1000, 3000) if t <= hi]:
        out.append("\\draw[black!15] (0,%.3f) -- (%.3f,%.3f);" % (y(t), w * (len(rows) + 0.4), y(t)))
        out.append("\\node[anchor=east] at (-0.05,%.3f) {%d};" % (y(t), t))
    out.append("\\node[rotate=90, anchor=south] at (-0.55,%.3f) {final-position error (cm)};" % (h / 2))
    for i, (ep, start, steps, vals) in enumerate(rows):
        x = w * (i + 0.7)
        out.append("\\node[anchor=north, align=center] at (%.3f,-0.05) {%s\\\\%d};" % (x, start, steps))
        for j, a in enumerate(arms):
            shape, style, _ = REAL_MARK[a]
            dx = (j - (len(arms) - 1) / 2) * 0.11
            out.append("\\node[%s, %s, inner sep=0pt, minimum size=4pt, line width=0.5pt] at (%.3f,%.3f) {};"
                       % (shape, style, x + dx, y(vals[a])))
    out.append("\\node[anchor=north] at (%.3f,-0.62) {episode: start pose and steps};" % (w * (len(rows) + 0.4) / 2))
    lx = 0.0
    for i, a in enumerate(arms):                    # the legend, three entries to a row
        shape, style, label = REAL_MARK[a]
        if i % 3 == 0:
            lx = 0.0
        ly = -1.15 - 0.35 * (i // 3)
        out.append("\\node[%s, %s, inner sep=0pt, minimum size=4pt, line width=0.5pt] at (%.3f,%.3f) {};" % (shape, style, lx + 0.1, ly))
        out.append("\\node[anchor=west] at (%.3f,%.3f) {%s};" % (lx + 0.2, ly, label))
        lx += 0.45 + 0.118 * len(label)
    last_tick = max(t for t in (1, 3, 10, 30, 100, 300, 1000, 3000) if t <= hi)
    extra = ""
    if top > last_tick:
        arm_top, ep_top = max(((a, e) for e, _s, _n, vals in rows for a in arms), key=lambda ae: next(
            v[ae[0]] for e2, _s2, _n2, v in rows if e2 == ae[1]))
        label = REAL_MARK[arm_top][2].split(",")[0]
        seed = {"%s %s" % (e["batch"], e["episode"][:4]): e["seed"] for e in src["real"]["index"]["episodes"]}[ep_top]
        extra = " The highest point, above the last tick, is %s's %.1f\\,cm in episode %s." % (label, top, seed)
    out += ["\\end{tikzpicture}",
            "\\caption{Real-log replay: each arm's final-position error against the end circle in each of the %d episodes "
            "that have one (log scale; episodes in the order they were driven, labeled by start pose and steps). "
            "All arms replay the same logs.%s}" % (len(rows), extra),
            "\\label{fig:real}", "\\end{figure}", ""]
    return "\n".join(out)


# ---------------------------------------------------------------- output
def render(src):
    n = build_numbers(src)
    numbers = [HEADER]
    for key in sorted(n):
        numbers.append("\\expandafter\\def\\csname bmn@%s\\endcsname{%s}" % (key, n[key][0]))
    manifest = ["# key | value (LaTeX) | source. Generated by course-project/tools/report_assets.py; do not edit."]
    manifest += ["%s | %s | %s" % (k, n[k][0], n[k][1]) for k in sorted(n)]
    return {
        "numbers.tex": "\\makeatletter\n" + "\n".join(numbers) + "\n\\makeatother\n",
        "numbers.json": json.dumps({k: n[k][0] for k in sorted(n)}, indent=1) + "\n",
        "MANIFEST.txt": "\n".join(manifest) + "\n",
        "tab-study.tex": table_study(n),
        "tab-tests.tex": table_tests(n),
        "fig-room.tex": figure_room(src),
        "fig-real.tex": figure_real(src),
    }


# ---------------------------------------------------------------- slides
SUPERSCRIPT = str.maketrans("-0123456789", "\u207b\u2070\u00b9\u00b2\u00b3\u2074\u2075\u2076\u2077\u2078\u2079")


def plain(value):
    """A number's LaTeX text as plain text for a slide: a real minus sign, 7.2 x 10^-5 with superscripts."""
    value = re.sub(r"\\ensuremath\{([\d.]+)\\times10\^\{(-?\d+)\}\}",
                   lambda m: "%s \u00d7 10%s" % (m.group(1), m.group(2).translate(SUPERSCRIPT)), value)
    value = value.replace("\\ensuremath{-}", "\u2212").replace("\\ensuremath{\\approx}", "\u2248")
    value = value.replace("\\,", " ").replace("\\_", "_")
    if "\\" in value or "{" in value:
        raise SystemExit("report_assets: cannot write %r as plain text" % value)
    return value


def slide_outline(numbers_plain, template):
    """Fill {{key}} in the outline template; an unknown key is an error."""
    def fill(m):
        key = m.group(1)
        if key not in numbers_plain:
            raise SystemExit("report_assets: the slide outline uses an unknown key %r" % key)
        return numbers_plain[key]
    note = ("<!-- Generated by course-project/tools/report_assets.py --slides from outline.template.md and the "
            "evidence files; edit the template, not this file. -->\n")
    return note + re.sub(r"\{\{([a-z0-9.-]+)\}\}", fill, template)


SYSTEM_SKETCH = r"""
\begin{tikzpicture}[font=\sffamily\small, >={Stealth[length=5pt]}, line width=0.8pt,
  box/.style={draw, rounded corners=3pt, align=center, inner sep=5pt, text width=#1}, box/.default=3.6cm]
\node[box=4.0cm] (obs) at (0,0) {\textbf{Step message (text)}\\ odometry increment\\ tag detections: ID, range, bearing\\
  safety flags\\ the agent's previous report};
\node[box=4.6cm, fill=black!8] (llm) at (6.1,0) {\textbf{LLM agent} (stateless ReAct)\\[2pt] \textit{owns the pose belief}\\
  \textit{and the beacon map}\\[2pt] decides: trust this detection?\\ which beacon is it? accept a fix?\\ which move next?};
\node[box=3.8cm] (tools) at (12.2,0) {\textbf{Nine deterministic tools}\\ compute every number:\\ odometry, gating, pose fix,\\
  map points};
\node[box=4.0cm] (car) at (0,-3.6) {\textbf{Car or simulator}\\ wheel encoders, IMU, camera;\\ five bounded moves};
\node[box=4.6cm] (val) at (6.1,-3.6) {\textbf{Validator}\\ checks every move\\ (closed loop)};
\node[box=3.8cm] (rep) at (12.2,-3.6) {\textbf{JSON report}\\ pose, map, associations,\\ one-sentence note};
\draw[->] (obs) -- (llm);
\draw[<->] (llm) -- node[above]{calls} (tools);
\draw[->] (llm) -- node[right]{move} (val);
\draw[->] (val) -- (car);
\draw[->] (car) -- (obs);
\draw[->] (llm.south east) -- (rep.north west);
\end{tikzpicture}
"""


TIKZ_HEAD = ("\\begin{tikzpicture}[font=\\sffamily\\small, x=1cm, y=1cm, line width=0.6pt, "
             "dot/.style={circle, fill=#1, inner sep=1.3pt, opacity=0.75}]")
LLM_COLOR, BASE_COLOR = "red!70!black", "black!60"


def figure_ate(src):
    """Per-seed ATE of every arm on a log axis, with medians (the report's Fig. 4 top panel, redrawn large)."""
    per = src["summary"]["per_seed"]
    seeds = sorted(per, key=int)
    arms = [("B0", "B0\\\\dead reckoning"), ("B1", "B1\\\\factor graph"), ("B2", "B2\\\\coded procedure"),
            ("claude-opus-5-5", "Opus 5.5"), ("qwen38-flash-xhigh", "Qwen3.8"), ("gemma4-26b", "Gemma 4")]
    width, height, lo, hi = 15.0, 7.6, math.log10(0.5), math.log10(400)

    def y(cm):
        return (math.log10(cm) - lo) / (hi - lo) * height

    out = [TIKZ_HEAD]
    for tick in (1, 3, 10, 30, 100, 300):
        out.append("\\draw[black!15] (0,%.3f) -- (%.2f,%.3f); \\node[anchor=east] at (-0.05,%.3f) {%d};"
                   % (y(tick), width, y(tick), y(tick), tick))
    out.append("\\draw (0,0) -- (0,%.2f);" % height)
    out.append("\\node[rotate=90] at (-1.15,%.2f) {trajectory error per seed (cm, log scale)};" % (height / 2))
    rng = random.Random(4)
    for i, (arm, label) in enumerate(arms):
        x = (i + 0.5) * width / len(arms)
        vals = [per[sd][arm]["ate_m"] * 100 for sd in seeds]
        color = BASE_COLOR if arm.startswith("B") else LLM_COLOR
        for v in vals:
            out.append("\\node[dot=%s] at (%.3f,%.3f) {};" % (color, x + rng.uniform(-0.28, 0.28), y(v)))
        med = statistics.median(vals)
        out.append("\\draw[line width=1.4pt] (%.3f,%.3f) -- (%.3f,%.3f);" % (x - 0.62, y(med), x + 0.62, y(med)))
        out.append("\\node[anchor=west, font=\\sffamily\\small\\bfseries] at (%.3f,%.3f) {%s};"
                   % (x + 0.64, y(med), num(med, 2 if med < 10 else 1).replace(MINUS, "-")))
        out.append("\\node[anchor=north, align=center] at (%.3f,-0.1) {%s};" % (x, label))
    out.append("\\end{tikzpicture}")
    return "\n".join(out)


def figure_h1(src, tall=False):
    """H1's paired differences per seed with the frozen estimates and intervals (Fig. 4 bottom panel, redrawn large).

    tall=True draws the same data narrower and taller, for a half-width slide picture (slide 6 since 2026-12-08), so
    its text stays near its real size there."""
    S = src["summary"]
    conf = S["confirmatory"]
    height = 10.2 if tall else 7.6
    rng = random.Random(7)
    out = [TIKZ_HEAD]

    def panel(x0, width, arms, lo, hi, ticks, threshold):
        def y(cm):
            return (cm - lo) / (hi - lo) * height
        for tick in ticks:
            out.append("\\draw[black!15] (%.2f,%.3f) -- (%.2f,%.3f); \\node[anchor=east] at (%.2f,%.3f) {%s};"
                       % (x0, y(tick), x0 + width, y(tick), x0 - 0.05, y(tick), ("%d" % tick).replace("-", "$-$")))
        out.append("\\draw (%.2f,0) -- (%.2f,%.2f);" % (x0, x0, height))
        out.append("\\draw[line width=0.9pt] (%.2f,%.3f) -- (%.2f,%.3f);" % (x0, y(0), x0 + width, y(0)))
        if threshold:
            out.append("\\draw[dashed, line width=0.9pt] (%.2f,%.3f) -- (%.2f,%.3f);"
                       % (x0, y(-S["sesoi_m"] * 100), x0 + width, y(-S["sesoi_m"] * 100)))
            out.append("\\node[anchor=north west] at (%.2f,%.3f) {$-$%s cm};"
                       % (x0 + 0.05, y(-S["sesoi_m"] * 100), num(S["sesoi_m"] * 100, 0)))
        for i, (arm, label) in enumerate(arms):
            c = conf["H1:" + arm]
            x = x0 + (i + 0.5) * width / len(arms)
            for d in c["d"]:
                out.append("\\node[dot=%s] at (%.3f,%.3f) {};" % (LLM_COLOR, x - 0.45 + rng.uniform(-0.4, 0.4), y(d * 100)))
            e, (a, b) = c["estimate"] * 100, [v * 100 for v in c["ci95"]]
            out.append("\\draw[line width=1.4pt] (%.3f,%.3f) -- (%.3f,%.3f);" % (x + 0.75, y(a), x + 0.75, y(b)))
            out.append("\\node[circle, fill=black, inner sep=2.6pt] at (%.3f,%.3f) {};" % (x + 0.75, y(e)))
            nd = 2 if c["test"] == "signed-rank" else 1
            txt = "%s\\\\{}[%s, %s]" % (signed(e, nd), signed(a, nd), signed(b, nd))
            out.append("\\node[anchor=north west, align=left, font=\\sffamily\\small\\bfseries] at (%.3f,%.3f) {%s};"
                       % (x + 0.35, height, txt.replace(MINUS, "$-$")))
            out.append("\\node[anchor=north] at (%.3f,-0.1) {%s};" % (x, label))

    w1, x2, w2 = (7.6, 9.2, 3.8) if tall else (10.4, 12.0, 4.6)
    panel(0.0, w1, [("claude-opus-5-5", "Opus 5.5"), ("qwen38-flash-xhigh", "Qwen3.8")], -16, 8,
          (-15, -10, -5, 0, 5), True)
    panel(x2, w2, [("gemma4-26b", "Gemma 4 (own scale)")], -20, 230, (0, 50, 100, 150, 200), False)
    out.append("\\node[rotate=90] at (-1.15,%.2f) {model $-$ dead reckoning, per seed (cm)};" % (height / 2))
    sep = "\\\\" if tall else "; "
    out.append("\\node[anchor=south west, align=left] at (0,%.2f) {below 0 = better than dead reckoning%sblack = "
               "estimate and exact 95\\,\\%% interval};" % (height + 0.05, sep))
    out.append("\\end{tikzpicture}")
    return "\n".join(out)


def tikz_png(body, out_png, dpi=220):
    """Compile one tikzpicture with pdflatex (preview, tight page) and convert it to PNG with pdftoppm."""
    doc = ("\\documentclass{article}\n\\usepackage{amsmath,amssymb,tikz}\n"
           "\\usetikzlibrary{arrows.meta,positioning}\n"
           "\\usepackage[active,tightpage]{preview}\n\\PreviewEnvironment{tikzpicture}\n"
           "\\setlength\\PreviewBorder{6pt}\n\\begin{document}\n%s\n\\end{document}\n" % body)
    with tempfile.TemporaryDirectory() as tmp:
        tmp = pathlib.Path(tmp)
        (tmp / "fig.tex").write_text(doc)
        run = subprocess.run(["pdflatex", "-interaction=nonstopmode", "-halt-on-error", "fig.tex"], cwd=tmp,
                             capture_output=True, text=True)
        if run.returncode != 0:
            raise SystemExit("report_assets: pdflatex failed for %s:\n%s" % (out_png.name, run.stdout[-1500:]))
        subprocess.run(["pdftoppm", "-png", "-r", str(dpi), "-singlefile", "fig.pdf", "fig"], cwd=tmp, check=True)
        out_png.parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(tmp / "fig.png", out_png)


def render_slides(src, figures=True):
    n = build_numbers(src)
    numbers_plain = {k: plain(n[k][0]) for k in sorted(n)}
    files = {"numbers.json": json.dumps(numbers_plain, indent=1, ensure_ascii=False) + "\n"}
    template = SLIDES / "outline.template.md"
    if template.exists():
        files["outline.md"] = slide_outline(numbers_plain, template.read_text())
    if figures:
        room = figure_room(src, scale=2.0)
        body = room[room.index("\\begin{tikzpicture}"):room.index("\\end{tikzpicture}") + len("\\end{tikzpicture}")]
        tikz_png(body.replace("font=\\scriptsize", "font=\\sffamily\\small"), SLIDES / "figures" / "fig-room.png")
        tikz_png(SYSTEM_SKETCH, SLIDES / "figures" / "fig-system.png")
        tikz_png(figure_ate(src), SLIDES / "figures" / "fig-ate.png")
        tikz_png(figure_h1(src), SLIDES / "figures" / "fig-h1.png")
        tikz_png(figure_h1(src, tall=True), SLIDES / "figures" / "fig-h1-tall.png")
    return files


def pending(tex_path=TEX):
    text = pathlib.Path(tex_path).read_text()
    text = "\n".join(line for line in text.splitlines() if not line.lstrip().startswith("%"))
    return re.findall(r"\\pending\{((?:[^{}]|\{[^{}]*\})*)\}", text)


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--check", action="store_true", help="compare the files on disk with a fresh run")
    ap.add_argument("--pending", action="store_true", help="list the report's \\pending{} placeholders")
    ap.add_argument("--slides", action="store_true", help="write the slides' numbers, outline and figures")
    args = ap.parse_args(argv)
    if args.slides:
        files = render_slides(load())
        SLIDES.mkdir(parents=True, exist_ok=True)
        for name, text in files.items():
            (SLIDES / name).write_text(text)
        print("slides: wrote %s and 4 figures to %s" % (", ".join(sorted(files)), SLIDES.relative_to(ROOT.parent)))
        return 0
    if args.pending:
        items = pending()
        for i, item in enumerate(items, 1):
            print("%2d. %s" % (i, " ".join(item.split())))
        print("pending: %d" % len(items))
        return 0
    src = load()
    files = render(src)
    if args.check:
        stale = [name for name, text in files.items()
                 if not (OUT / name).exists() or (OUT / name).read_text() != text]
        if SLIDES.exists():
            stale += ["slides/" + name for name, text in render_slides(src, figures=False).items()
                      if not (SLIDES / name).exists() or (SLIDES / name).read_text() != text]
        print("assets: up to date" if not stale else "assets: STALE " + ", ".join(stale))
        return 1 if stale else 0
    OUT.mkdir(parents=True, exist_ok=True)
    for name, text in files.items():
        (OUT / name).write_text(text)
    print("assets: wrote %d files to %s (%d numbers)" % (len(files), OUT.relative_to(ROOT.parent),
                                                         len(json.loads(files["numbers.json"]))))
    return 0


if __name__ == "__main__":
    sys.exit(main())
