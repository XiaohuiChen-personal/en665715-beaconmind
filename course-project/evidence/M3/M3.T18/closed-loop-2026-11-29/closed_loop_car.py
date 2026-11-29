#!/usr/bin/env python3
"""The closed-loop Claude Opus 5.5 episodes on the real car (2026-11-29), one set per batch, and their rehearsals.

    python3 course-project/evidence/M3/M3.T18/closed-loop-2026-11-29/closed_loop_car.py \\
        [--data course-project/data] [--set prompt20] [--set prompt30] \\
        [--out course-project/evidence/M3/M3.T18/closed-loop-2026-11-29/result]

A set is one batch of three episodes (S1, S2, S4) and the rehearsals that rehearse them (SETS below):
- prompt20: batches/opus-real-01, run with the study prompt v3.3, whose rule 3 rejects detections beyond 2.0 m (a
  launch error: tools/car_batch.py defaults --prompt to it). Its R1 rehearsals are batches/opus-real-01-dry (the three
  starts) and batches/opus-real-01-dry-ep3 (S4 again from the pose where the car was put down before episode 3).
- prompt30: batches/opus-real-02, the rerun with the room variant (rule 3 at 3.0 m, as the real-log replays and the
  simulated closed loop). It has no rehearsal (the author's decision, a deviation from R1).
Without --set, every set whose car batch exists under --data. Each set's prompt is checked against its manifest's
config hash (prompt_of). Writes <out>.json and <out>.md (per set, and the sets side by side by start) and prints the
Markdown.

Descriptive only (n = 3 per set, not pre-registered): no test, no interval, no verdict.

The same definitions and code paths as the real B2 analysis (evidence/M3/M3.T19/real-2026-11-25/), so the numbers can
be set beside it:
- each episode is converted by beaconmind.real_replay.episode_to_obslog, and its truths come from
  real_replay.independent_truths: the end circle (end_circle_truth: the manifest's end_fix.pose in the episode's map
  frame, only when the episode ended by DONE, so that no move ran after the last report) as the primary truth; the
  batch's tracked truth at the last step and the same truth recomputed by tools/recompute_truth.py (slip sigma 0.3 per
  m, the setting these batches ran) as secondary, tracker-dependent truths;
- the errors come from real_replay.final_errors: its "B2" column is the live driver's own last estimate (here Opus:
  the episode's last estimate_pose), and B0 is dead reckoning on the episode's own odometry;
- moves, refused `move` calls, emergency stops, fallbacks, map scores, tool-call agreement and the procedure's
  decision agreement come from beaconmind.metrics.closed_loop.summarize (the simulated closed loop's summary,
  evidence/M2/M2.T7/closed-loop/), run under the real runs' design values (configs/dv-real.json, as the batch ran).
  On the car the detections carry no true tag, so summarize's association scores and "tags ever detected" are not
  defined there and are left out; the map is scored against the surveyed tags moved into the episode's map frame
  (C10.3: same ID within 0.30 m), so the start circle's own error enters it.
Added here (not in the B2 analysis): ASK decisions; steps on which the safety flags allowed no move at all; the
detections from 2.0 to 3.0 m (beyond the study prompt's range limit, within the room prompt's and the batch's
--max-range) and what the agent's report did with them (rejected or used); the decision latency per step (the row's
`seconds`: the model's turns and tool calls, as in the replays) and the step cycle (from one sensing to the next,
backend/steps.jsonl t_unix: decision, move and sensing).

AI-assisted: Claude Opus 5.5 via Claude Code, 2026-11-29: wrote this analysis for the report's closed loop on the car;
made it per set for the rerun with the room prompt.
"""
import argparse
import hashlib
import importlib.util
import json
import math
import os
import pathlib
import re
import statistics
import sys
import time

ROOT = pathlib.Path(__file__).resolve().parents[4]          # course-project/
sys.path.insert(0, str(ROOT / "beaconmind" / "src"))
from beaconmind import dv_real  # noqa: E402
from beaconmind import real_replay as rr  # noqa: E402
from beaconmind.envs import kinsim_room as kr  # noqa: E402
from beaconmind.metrics import closed_loop as mc  # noqa: E402

DV_REAL = ROOT / "configs" / "dv-real.json"
PROMPT_STUDY = ROOT / "prompts" / "robot_system_prompt_v3.3.txt"
PROMPT_ROOM = ROOT / "prompts" / "robot_system_prompt_v3.3-room.txt"
STUDY_LIMIT_M, ROOM_LIMIT_M = 2.0, 3.0     # rule 3 of the study prompt v3.3 and of its room variant
# per set: the car batch, the prompt it must have run (checked against the config hash), and for each start the
# rehearsal episodes (batch, episode id) that rehearse it: same start, agent, prompt, tools and arguments (rule R1)
SETS = {
    "prompt20": {"car": "opus-real-01", "prompt": "prompts/robot_system_prompt_v3.3.txt",
                 "sessions": ["20261128-235828-batch-opus-real-01", "20261129-004646-batch-opus-real-01"],
                 "rehearsals": {"S1": [("opus-real-01-dry", "ep01-a1")], "S2": [("opus-real-01-dry", "ep02-a1")],
                                "S4": [("opus-real-01-dry-ep3", "ep01-a1"), ("opus-real-01-dry", "ep03-a1")]},
                 "rehearsal_main": "opus-real-01-dry"},      # the rehearsal batch of all three starts
    "prompt30": {"car": "opus-real-02", "prompt": "prompts/robot_system_prompt_v3.3-room.txt",
                 "sessions": ["20261129-012602-batch-opus-real-02"], "rehearsals": {}},
}
SUMMARY_KEYS = ("steps", "ended_by", "detail", "moves_executed", "moves_by_type", "move_results", "move_calls",
                "refused_move_calls", "refused_by_reason", "violations_by_code", "steps_without_move", "fallbacks",
                "halted_without_request", "repaired_reports", "valid_rate", "step_errors", "emergency_stops",
                "path_length_m", "pose_sources", "fix_share", "procedure_agreement", "state_violations", "tokens",
                "cost_usd")


def _jsonl(path):
    with open(path, encoding="utf-8") as fh:
        return [json.loads(line) for line in fh if line.strip()]


def sha12(path):
    return hashlib.sha256(pathlib.Path(path).read_bytes()).hexdigest()[:12]


def load_tool(name):
    spec = importlib.util.spec_from_file_location(name, ROOT / "tools" / ("%s.py" % name))
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def prompt_of(manifest):
    """The prompt whose sha12 reproduces the manifest's config hash (car/batch.py BatchRunner.config, with the
    config_extra tools/car_batch.py builds): the prompt is in the hash but not written out in the manifest."""
    from beaconmind.car import batch as B
    tool = load_tool("closed_loop_run")
    p = manifest["params"]
    fields = set(B.BatchParams.__dataclass_fields__)
    kw = {k: v for k, v in p.items() if k in fields}
    kw["drive_map"] = tuple(kw["drive_map"])
    params = B.BatchParams(**kw)
    driver, cfg, _, _ = tool.build_driver(p["policy"], with_client=False, room=True)
    dry = not manifest.get("real_car")
    found = None
    for prompt in (PROMPT_STUDY, PROMPT_ROOM):
        extra = {"prompt": tool.sha12(prompt), "dv": tool.sha12(ROOT / "configs" / "dv.json"), "dv_file": params.dv_file,
                 "world": sha12(ROOT / p["world_path"]), "provider_entry": cfg, "agent": driver.header(),
                 "harness": {f: tool.sha12(tool.SRC / f) for f in tool.HASHED},
                 "batch_code": tool.sha12(ROOT / "beaconmind" / "src" / "beaconmind" / "car" / "batch.py"),
                 "dry_run": dry, "dry_seed": 1 if dry else None}
        h = hashlib.sha256(json.dumps([params.digest(), extra], sort_keys=True, default=str).encode()).hexdigest()[:12]
        if h == manifest["config"]:
            found = {"file": str(prompt.relative_to(ROOT)), "sha12": tool.sha12(prompt), "config_reproduced": h}
    return found


def p95(values):
    s = sorted(values)
    return s[max(0, math.ceil(0.95 * len(s)) - 1)]


def spread(values, nd=1):
    return {"n": len(values), "median": round(statistics.median(values), nd), "min": round(min(values), nd),
            "max": round(max(values), nd), "mean": round(statistics.fmean(values), nd), "p95": round(p95(values), nd)}


def edge_distance(point, polygon):
    """Distance from a point to the nearest edge of a polygon, and that edge's index."""
    best = None
    for i, a in enumerate(polygon):
        b = polygon[(i + 1) % len(polygon)]
        dx, dy = b[0] - a[0], b[1] - a[1]
        t = max(0.0, min(1.0, ((point[0] - a[0]) * dx + (point[1] - a[1]) * dy) / (dx * dx + dy * dy)))
        d = math.hypot(point[0] - a[0] - t * dx, point[1] - a[1] - t * dy)
        if best is None or d < best[0]:
            best = (d, i)
    return {"m": round(best[0], 3), "edge": best[1]}


def procedure_departures(rows):
    """Steps (valid reports) where the frozen procedure, run on the agent's own input, decides otherwise or stops at a
    branch it does not implement (metrics.closed_loop.procedure_decision returns None there; this names the branch)."""
    from beaconmind.envs import kinsim_lite as ks
    out = []
    for r in rows:
        if not r["checks"]["valid"]:
            continue
        obs, prev = r["observation"], r["prev_report"]
        try:
            est = ks.estimate_step(obs, prev)
            mem = ks.initial_memory() if prev is None else prev["memory"]
            want = ks.decide_step(est, mem, obs["safety"], obs["counters"]["steps_left"])[0]
        except NotImplementedError as exc:
            want = "not implemented: %s" % exc
        if want != r["report"].get("decision"):
            out.append({"step": r["step"], "agent": r["report"].get("decision"), "procedure": want})
    return out


def range_limit(rows):
    """Detections the agent saw, split at the study prompt's 2.0 m (the band up to the room prompt's 3.0 m), and what
    its report did with them (the association result: rejected, or used: matched or new)."""
    out = {"detections": 0, "beyond_prompt_limit": 0, "beyond_and_rejected": 0, "beyond_and_used": 0,
           "within_and_rejected": 0, "beyond_room_limit": 0, "max_range_m": None, "steps_with_detections": 0,
           "steps_with_only_detections_beyond": 0}
    for r in rows:
        dets = (r.get("observation") or {}).get("detections") or []
        assoc = {a.get("det"): a.get("result") for a in ((r.get("report") or {}).get("associations") or [])
                 if isinstance(a, dict)}
        if dets:
            out["steps_with_detections"] += 1
            if all(d["range_m"] > STUDY_LIMIT_M for d in dets):
                out["steps_with_only_detections_beyond"] += 1
        for d in dets:
            out["detections"] += 1
            out["max_range_m"] = max(out["max_range_m"] or 0.0, d["range_m"])
            out["beyond_room_limit"] += d["range_m"] > ROOM_LIMIT_M
            res = assoc.get(d["det"])
            if d["range_m"] > STUDY_LIMIT_M:
                out["beyond_prompt_limit"] += 1
                out["beyond_and_rejected"] += res == "rejected"
                out["beyond_and_used"] += res in ("matched", "new")
            else:
                out["within_and_rejected"] += res == "rejected"
    return out


def episode(data, batch, label, entry, world_doc, recompute, car):
    """One episode of `batch` (label: "car" or "rehearsal")."""
    bdir = os.path.join(data, "batches", batch)
    seed = int(entry["seed"])
    ep_dir = os.path.join(bdir, "episodes", entry["id"])
    rows = sorted(_jsonl(os.path.join(ep_dir, "seed_%d.jsonl" % seed)), key=lambda r: r["step"])
    doc = rr.episode_to_obslog(bdir, entry, world_doc)
    truths = rr.independent_truths({seed: doc}, os.path.join(data, "batches"), recompute)[seed]
    err = rr.final_errors({seed: doc}, {}, {seed: truths})
    live, b0 = err["B2"][seed], err["B0"][seed]        # "B2" is the live driver's column: here Opus
    if any(abs(live["estimate"][k] - rows[-1]["estimate_pose"][k]) > 1e-9 for k in ("x_m", "y_m", "theta_deg")):
        raise SystemExit("%s %s: the live driver's estimate is not the last row's" % (label, entry["id"]))
    world_map = kr.room_scene(world_doc, start_pose=entry["start_pose_world"])["world"]
    with dv_real.use_dv(DV_REAL):
        s = mc.summarize(rows, world_map)
        departures = procedure_departures(rows)
    m = s["map"]
    mp = {k: m[k] for k in ("n_entries", "confirmed", "tags_found", "phantoms", "map_rmse_m", "map_precision", "map_recall")}
    if not car:
        mp.update({k: m[k] for k in ("tags_ever_detected", "assoc_precision", "assoc_recall")})
    # the model's time per step, over the steps it was asked (a row the latch ended before the request has 0 s)
    secs = [float(r.get("seconds") or 0.0) for r in rows if r.get("agent_called") is not False]
    t = [r["t_unix"] for r in _jsonl(os.path.join(ep_dir, "backend", "steps.jsonl"))]
    cycle = [b - a for a, b in zip(t, t[1:])]
    decisions = {}
    for r in rows:
        decisions[r["decision"]] = decisions.get(r["decision"], 0) + 1
    no_move = sum(1 for r in rows if r.get("agent_called") is not False and not (r["observation"]["safety"].get("forward_allowed")
                                         or r["observation"]["safety"].get("turn_allowed")
                                         or r["observation"]["safety"].get("backward_allowed")))
    ec = truths["end_circle"]
    why = truths["end_circle_why"]
    if ec is None and not entry.get("end_fix") and entry["result"]["ended_by"] not in ("DONE", "budget"):
        # real_replay's wording ("the batch halted in it") is for a halt inside the end circle; here the episode
        # itself was ended (no_progress, or a halt during the episode), and no end circle was turned or it was refused
        why = "no end circle: the episode ended by %s (%s)%s" % (
            entry["result"]["ended_by"], entry["result"]["detail"].split(":")[0] if entry["result"]["ended_by"] == "error"
            else (entry.get("halt") or {}).get("code") if isinstance(entry.get("halt"), dict) else entry["result"]["detail"],
            "; the batch's end circle was then refused (%s)" % entry["halt"]["code"]
            if isinstance(entry.get("halt"), dict) and entry["result"]["ended_by"] == "error" else "")
    end_world = entry.get("end_pose_world") or _jsonl(os.path.join(ep_dir, "truth.jsonl"))[-1]["tracked_world"]["pose"]
    out = {"batch": batch, "label": label, "episode": entry["id"], "scenario": entry["scenario"], "seed": seed,
           "status": entry["status"], "ended_by": entry["result"]["ended_by"], "detail": entry["result"]["detail"],
           "halt_after": (entry.get("halt") or {}).get("code") if isinstance(entry.get("halt"), dict) else entry.get("halt"),
           "halt_detail": (entry.get("halt") or {}).get("detail") if isinstance(entry.get("halt"), dict) else None,
           "started": entry["started"], "ended": entry["ended"],
           "start_pose_world": entry["start_pose_world"], "target_start": entry["target_start"],
           "summary": {k: s[k] for k in SUMMARY_KEYS}, "map": mp,
           "tools": {k: s["tools"][k] for k in ("f1", "precision", "recall", "calls", "calls_per_step", "by_tool")},
           "decisions": decisions, "asks": decisions.get("ASK", 0), "steps_with_no_move_allowed": no_move,
           "procedure_departures": departures,
           "slip_suspected_steps": sum(1 for r in rows if ((r["observation"].get("odometry") or {}).get("quality"))
                                       == "slip_suspected"),
           "slip_suspected_at": [r["step"] for r in rows
                                 if ((r["observation"].get("odometry") or {}).get("quality")) == "slip_suspected"],
           "range_limit": range_limit(rows),
           "decision_latency_s": spread(secs), "step_cycle_s": spread(cycle) if cycle else None,
           "steps_span_min": round((t[-1] - t[0] + secs[-1]) / 60.0, 1),
           "cost_usd": round(sum(float(r.get("cost_usd") or 0.0) for r in rows), 4),
           "end_circle": None if ec is None else {k: ec[k] for k in ("n_tags", "rms_m", "sigma_xy_m", "logged_truth_off_m",
                                                                        "logged_truth_off_deg")},
           "end_circle_why": why,
           "truth_last_step": {"sigma_xy_m": live["truth_sigma_xy_m"], "is_a_fix": live["truth_is_a_fix"],
                               "steps_since_fix": rows[-1]["truth"].get("steps_since_fix")},
           "recomputed_equals_logged_m": None,
           "final_error": {"vs_end_circle_m": live.get("vs_end_circle_m"), "vs_end_circle_deg": live.get("vs_end_circle_deg"),
                           "vs_tracked_m": live["final_m"], "vs_tracked_deg": live["final_deg"],
                           "vs_recomputed_m": live.get("vs_recomputed_m"), "vs_sim_truth_m": live.get("vs_sim_truth_m")},
           "b0_final_error": {"vs_end_circle_m": b0.get("vs_end_circle_m"), "vs_tracked_m": b0["final_m"],
                              "vs_sim_truth_m": b0.get("vs_sim_truth_m")},
           "batch_summary_final_pose_error": entry.get("final_pose_error"),
           "start_fix": {k: (entry.get("start_fix") or {}).get(k) for k in ("n_tags", "rms_m", "sigma_xy_m")},
           # where the episode ended, by the batch's tracked pose (arena frame; the manifest's end_pose_world, or the
           # last truth row's tracked pose for an episode a halt ended): the nearest wall and driving-area edge
           "end_tracked_world": end_world,
           "end_to_wall": edge_distance((end_world["x_m"], end_world["y_m"]), world_doc["arena"]["polygon_m"]),
           "end_to_drive_edge": edge_distance((end_world["x_m"], end_world["y_m"]), world_doc["arena"]["drive_polygon_m"]),
           # a move the executor refused after the model's call was accepted (a halt arriving during the step)
           "executor_refused": s["move_results"].get("refused", 0),
           "dead_reckoning_episode": {k: (entry.get("dead_reckoning_episode") or {}).get(k)
                                      for k in ("by_odometry_m", "by_tags_m", "miss_m", "path_m", "tags_over_odometry")}}
    if truths.get("recomputed"):
        rp = truths["recomputed"]["pose"]
        last = rows[-1]["truth"]
        out["recomputed_equals_logged_m"] = round(math.hypot(rp["x_m"] - last["x_m"], rp["y_m"] - last["y_m"]), 6)
        out["recompute_halts"] = truths["recomputed"]["replay_halts"]
    # the batch's own end-of-episode number must be what final_errors gives against the tracked truth
    bpe = entry.get("final_pose_error") or {}
    if bpe and abs(bpe["m"] - live["final_m"]) > 0.0006:
        raise SystemExit("%s %s: final error %.3f against the tracked truth, the batch says %.3f" % (
            label, entry["id"], live["final_m"], bpe["m"]))
    return out


def cm(v, nd=1):
    return "—" if v is None else "%.*f" % (nd, 100 * v)


def ended(e):
    return e["ended_by"] + ("" if e["ended_by"] == "DONE" else " (%s)" % e["detail"].split(":")[0])


def set_markdown(name, S):
    car, reh = S["episodes"], {(e["batch"], e["episode"]): e for e in S["rehearsal_episodes"]}
    b = S["batch"]
    L = ["## Set %s: batch `%s` (config %s), prompt `%s`" % (name, b["name"], b["config"], b["prompt"]["file"]), ""]
    L += ["| Episode | Start | Ended | Steps | Moves | Refused move calls | Emergency stops | ASKs | "
          "Steps with no move allowed | Final error vs end circle (cm / deg) | vs tracked truth (cm / deg) | "
          "B0 vs end circle / tracked (cm) | Decision latency median (min–max) s | Step cycle median (min–max) s | "
          "Cost US$ | Map entries / confirmed / tags within 0.30 m / phantoms |",
          "| --- |" * 1 + " --- |" * 15]
    for e in car:
        s, f, b0, lat, cyc, mp = e["summary"], e["final_error"], e["b0_final_error"], e["decision_latency_s"], \
            e["step_cycle_s"], e["map"]
        L.append("| %s | %s | %s | %d | %d | %d | %d | %d | %d | %s | %s / %.1f | %s / %s | %.1f (%.1f–%.1f) | "
                 "%.1f (%.1f–%.1f) | %.2f | %d / %d / %d / %d |" % (
                     e["episode"], e["scenario"], ended(e), s["steps"], s["moves_executed"], s["refused_move_calls"],
                     s["emergency_stops"], e["asks"], e["steps_with_no_move_allowed"],
                     "none (%s)" % e["end_circle_why"] if f["vs_end_circle_m"] is None else
                     "%s / %.1f" % (cm(f["vs_end_circle_m"]), f["vs_end_circle_deg"]),
                     cm(f["vs_tracked_m"]), f["vs_tracked_deg"], cm(b0["vs_end_circle_m"]), cm(b0["vs_tracked_m"]),
                     lat["median"], lat["min"], lat["max"], cyc["median"], cyc["min"], cyc["max"], e["cost_usd"],
                     mp["n_entries"], mp["confirmed"], mp["tags_found"], mp["phantoms"]))
    t = S["totals"]
    L += ["", "All %d: %d steps, %d moves, US$%.2f (the batch's spend ledger: US$%.2f); decision latency median %.1f s "
          "(%.1f–%.1f), step cycle median %.1f s (%.1f–%.1f)." % (
              t["episodes"], t["steps"], t["moves"], t["cost_usd"], S["batch"]["spent_usd"],
              t["decision_latency_s"]["median"], t["decision_latency_s"]["min"], t["decision_latency_s"]["max"],
              t["step_cycle_s"]["median"], t["step_cycle_s"]["min"], t["step_cycle_s"]["max"]), ""]
    L += ["### More per episode", "",
          "| Episode | Pose sources of the reports | Map RMSE (cm) | Estimation-tool F1 vs the procedure (P / R) | "
          "Decision = procedure's | slip_suspected steps | Tokens in (cached) / out | Steps span (min) | "
          "Tracked truth at the end: sigma (cm), steps since a fix | Tracked truth − end circle (cm) |",
          "| --- |" + " --- |" * 9]
    for e in car:
        s, mp, tl = e["summary"], e["map"], e["tools"]
        pa = s["procedure_agreement"]
        L.append("| %s | %s | %s | %.2f (%.2f / %.2f) | %d of %d | %d | %d (%d) / %d | %.1f | %s, %s | %s |" % (
            e["episode"], ", ".join("%s %d" % kv for kv in s["pose_sources"].items()), cm(mp["map_rmse_m"]),
            tl["f1"], tl["precision"], tl["recall"], round(pa["decision"] * pa["steps_compared"]), pa["steps_compared"],
            e["slip_suspected_steps"], s["tokens"]["in"], s["tokens"]["cached_in"], s["tokens"]["out"],
            e["steps_span_min"], cm(e["truth_last_step"]["sigma_xy_m"]), e["truth_last_step"]["steps_since_fix"],
            "—" if not e["end_circle"] else cm(e["end_circle"]["logged_truth_off_m"])))
    L += ["", "### Detections from 2.0 to 3.0 m (beyond the study prompt's limit, within the room prompt's)", "",
          "| Episode | Detections (largest range, m) | 2.0–3.0 m | of them rejected by the agent | used | "
          "steps whose every detection was beyond 2.0 m |", "| --- | --- | --- | --- | --- | --- |"]
    for e in car:
        r = e["range_limit"]
        L.append("| %s | %d (%.2f) | %d | %d | %d | %d of %d |" % (
            e["episode"], r["detections"], r["max_range_m"] or 0.0, r["beyond_prompt_limit"], r["beyond_and_rejected"],
            r["beyond_and_used"], r["steps_with_only_detections_beyond"], r["steps_with_detections"]))
    L += ["", "### R1: each car episode against its rehearsal in simulation", ""]
    if not S["rehearsal_episodes"]:
        L += ["No rehearsal for this set (%s)." % S["no_rehearsal"], ""]
        return L
    L += ["| Car episode | Rehearsal | Start | Ended (car / rehearsal) | Steps (car / rehearsal) | Moves | "
          "Final error vs end circle, cm (car / rehearsal) | vs tracked truth, cm | rehearsal vs the simulator's truth, cm | "
          "B0 vs end circle, cm (car / rehearsal) | Detections 2.0–3.0 m (car / rehearsal) | "
          "Map: tags within 0.30 m (car / rehearsal) | Cost US$ (car / rehearsal) |", "| --- |" + " --- |" * 12]
    for e in car:
        for rb, rep in SETS[name]["rehearsals"].get(e["scenario"], []):
            r = reh[(rb, rep)]
            L.append("| %s | %s %s | %s | %s / %s | %d / %d | %d / %d | %s / %s | %s / %s | %s | %s / %s | %d of %d / "
                     "%d of %d | %d / %d | %.2f / %.2f |" % (
                         e["episode"], rb, rep, e["scenario"], e["ended_by"], r["ended_by"], e["summary"]["steps"],
                         r["summary"]["steps"], e["summary"]["moves_executed"], r["summary"]["moves_executed"],
                         cm(e["final_error"]["vs_end_circle_m"]), cm(r["final_error"]["vs_end_circle_m"]),
                         cm(e["final_error"]["vs_tracked_m"]), cm(r["final_error"]["vs_tracked_m"]),
                         cm(r["final_error"]["vs_sim_truth_m"]), cm(e["b0_final_error"]["vs_end_circle_m"]),
                         cm(r["b0_final_error"]["vs_end_circle_m"]), e["range_limit"]["beyond_prompt_limit"],
                         e["range_limit"]["detections"], r["range_limit"]["beyond_prompt_limit"],
                         r["range_limit"]["detections"], e["map"]["tags_found"], r["map"]["tags_found"],
                         e["cost_usd"], r["cost_usd"]))
            if r["end_circle_why"]:
                L.append("|  | (no end-circle truth in this rehearsal: %s) |" % r["end_circle_why"] + " |" * 11)
    L.append("")
    return L


def markdown(doc):
    L = ["# Closed-loop Opus 5.5 episodes on the car: numbers (generated by closed_loop_car.py)", "",
         "Descriptive only: n = 3 per set, not pre-registered. Errors in cm; the end circle is the primary truth.", ""]
    for name, S in doc["sets"].items():
        L += set_markdown(name, S)
    if len(doc["sets"]) > 1:
        names = list(doc["sets"])
        L += ["## The sets side by side, by start", "",
              "| Start | " + " | ".join("%s: ended, steps, vs end circle / tracked (cm), B0 vs end circle (cm), "
                                       "detections 2.0–3.0 m rejected / used, US$" % n for n in names) + " |",
              "| --- |" + " --- |" * len(names)]
        starts = sorted({e["scenario"] for S in doc["sets"].values() for e in S["episodes"]})
        for sc in starts:
            cells = []
            for n in names:
                e = next((x for x in doc["sets"][n]["episodes"] if x["scenario"] == sc), None)
                cells.append("—" if e is None else "%s, %d, %s / %s, %s, %d / %d, %.2f" % (
                    ended(e), e["summary"]["steps"], cm(e["final_error"]["vs_end_circle_m"]),
                    cm(e["final_error"]["vs_tracked_m"]), cm(e["b0_final_error"]["vs_end_circle_m"]),
                    e["range_limit"]["beyond_and_rejected"], e["range_limit"]["beyond_and_used"], e["cost_usd"]))
            L.append("| %s | %s |" % (sc, " | ".join(cells)))
        L.append("")
    L += ["## The real B2 episodes from the same starts (evidence/M3/M3.T19/real-2026-11-25/result.json; not paired)", "",
          "| Start | B2 episodes (seed: steps, B2 vs end circle cm) |", "| --- | --- |"]
    for sc, items in sorted(doc["b2_same_start"].items()):
        L.append("| %s | %s |" % (sc, "; ".join("%s: %d steps, %s" % (i["seed"], i["steps"], cm(i["b2_vs_end_circle_m"]))
                                                for i in items)))
    return "\n".join(L) + "\n"


def b2_same_start(scenarios):
    res = json.loads((ROOT / "evidence" / "M3" / "M3.T19" / "real-2026-11-25" / "result.json").read_text())
    out = {}
    for seed, row in sorted(res["errors"]["B2"].items(), key=lambda kv: int(kv[0])):
        if row.get("scenario") in scenarios and row.get("complete") and not row.get("flag"):
            out.setdefault(row["scenario"], []).append({"seed": int(seed), "steps": row["steps"],
                                                       "b2_vs_end_circle_m": row.get("vs_end_circle_m"),
                                                       "b0_vs_end_circle_m": res["errors"]["B0"][seed].get("vs_end_circle_m")})
    return out


def batch_record(data, name):
    bdir = os.path.join(data, "batches", name)
    man = json.loads(pathlib.Path(bdir, "manifest.json").read_text(encoding="utf-8"))
    rec = {"name": name, "config": man["config"], "real_car": man.get("real_car"), "status": man["status"],
           "halt": man.get("halt"), "resumes": man.get("resumes"), "moves_sent": man["moves_sent"],
           "spent_usd": round(man["spent_usd"], 2), "policy": man["params"]["policy"], "driver": man.get("driver"),
           "initial_poses": man.get("initial_poses"), "cleared": man.get("cleared"),
           "rig_session": (man.get("rig") or {}).get("session"), "max_range_m": man["params"]["max_range_m"],
           "dv_file": man["params"]["dv_file"], "slip_sigma_per_m": man["params"]["odometry_slip_sigma_per_m"],
           "episode_wall_s": man["params"].get("episode_wall_s"), "max_steps": man["params"].get("max_steps"),
           "prompt": prompt_of(man)}
    inputs = {"manifest_sha12": sha12(pathlib.Path(bdir, "manifest.json")),
              "seed_logs_sha12": {e["id"]: sha12(pathlib.Path(bdir, "episodes", e["id"], "seed_%d.jsonl" % e["seed"]))
                                  for e in man["episodes"]
                                  if pathlib.Path(bdir, "episodes", e["id"], "seed_%d.jsonl" % e["seed"]).exists()}}
    return man, rec, inputs


def totals(data, eps):
    secs, cyc = [], []
    for e in eps:
        bdir = os.path.join(data, "batches", e["batch"], "episodes", e["episode"])
        rows = _jsonl(os.path.join(bdir, "seed_%d.jsonl" % e["seed"]))
        secs += [float(r.get("seconds") or 0.0) for r in rows if r.get("agent_called") is not False]
        t = [r["t_unix"] for r in _jsonl(os.path.join(bdir, "backend", "steps.jsonl"))]
        cyc += [b - x for x, b in zip(t, t[1:])]
    return {"episodes": len(eps), "done": sum(e["ended_by"] == "DONE" for e in eps),
            "steps": sum(e["summary"]["steps"] for e in eps), "moves": sum(e["summary"]["moves_executed"] for e in eps),
            "refused_move_calls": sum(e["summary"]["refused_move_calls"] for e in eps),
            "emergency_stops": sum(e["summary"]["emergency_stops"] for e in eps),
            "asks": sum(e["asks"] for e in eps), "fallbacks": sum(e["summary"]["fallbacks"] for e in eps),
            "executor_refused": sum(e["executor_refused"] for e in eps),
            "halted_without_request": sum(e["summary"]["halted_without_request"] for e in eps),
            "cost_usd": round(sum(e["cost_usd"] for e in eps), 2),
            "decision_latency_s": spread(secs), "step_cycle_s": spread(cyc),
            "range_limit": {k: (max if k == "max_range_m" else sum)(e["range_limit"][k] or 0 for e in eps)
                            for k in eps[0]["range_limit"]}}


def prompt_range_limit(prompt_file):
    """Rule 3's range limit, read from the prompt text ("range_m > X")."""
    m = re.search(r"rejected if quality < [\d.]+, range_m > ([\d.]+)", (ROOT / prompt_file).read_text(encoding="utf-8"))
    return float(m.group(1)) if m else None


def car_moves(data, sessions):
    """The recorder's move logs of a set's sessions (data/real/<session>/moves/*.jsonl): every move the batch sent,
    transits and circles included, with the firmware's stall and bump flags. None when a session is not under --data."""
    out = {"sessions": list(sessions), "logged": 0, "results": {}, "stall": 0, "bump": 0, "without_result": 0}
    for s in sessions:
        folder = os.path.join(data, "real", s, "moves")
        if not os.path.isdir(folder):
            return None
        for f in sorted(os.listdir(folder)):
            if not f.endswith(".jsonl"):
                continue
            res = [r["result"] for r in _jsonl(os.path.join(folder, f)) if r.get("ev") == "result"]
            out["logged"] += 1
            if not res:
                out["without_result"] += 1
            for r in res:
                out["results"][r.get("result")] = out["results"].get(r.get("result"), 0) + 1
                out["stall"] += bool(r.get("stall"))
                out["bump"] += bool(r.get("bump"))
    return out


def pico_state(data, batch, eps):
    """The car's own telemetry at every step of a set's episodes (backend/steps.jsonl car_state): uptime, boots and
    micro-ROS sessions, so a reboot or a reconnection during the batch would show."""
    up, boots, sess = [], set(), set()
    for e in eps:
        for r in _jsonl(os.path.join(data, "batches", batch, "episodes", e["episode"], "backend", "steps.jsonl")):
            cs = r.get("car_state") or {}
            if cs.get("uptime_ms") is not None:
                up.append((r["t_unix"], cs["uptime_ms"]))
            boots.add(cs.get("boots"))
            sess.add(cs.get("sessions"))
    up.sort()
    return {"rows": len(up), "uptime_ms_first": up[0][1], "uptime_ms_last": up[-1][1], "t_first": up[0][0],
            "t_last": up[-1][0], "uptime_monotonic": all(b[1] > a[1] for a, b in zip(up, up[1:])),
            "boots": sorted(x for x in boots if x is not None), "sessions": sorted(x for x in sess if x is not None)}


def run_set(data, name, recompute, inputs):
    cfg = SETS[name]
    man, rec, inputs[cfg["car"]] = batch_record(data, cfg["car"])
    if rec["prompt"] is None or rec["prompt"]["file"] != cfg["prompt"]:
        raise SystemExit("set %s: batch %s did not run %s (config hash reproduced with: %s)" % (
            name, cfg["car"], cfg["prompt"], rec["prompt"]))
    world_doc = json.loads((ROOT / man["params"]["world_path"]).read_text(encoding="utf-8"))
    eps = [episode(data, cfg["car"], "car", entry, world_doc, recompute, True) for entry in man["episodes"]
           if entry.get("result") and entry.get("ended")]
    out = {"prompt": cfg["prompt"], "prompt_range_limit_m": prompt_range_limit(cfg["prompt"]), "batch": rec,
           "episodes": eps, "car_moves": car_moves(data, cfg["sessions"]), "pico": pico_state(data, cfg["car"], eps),
           "rehearsal_batches": {}, "rehearsal_episodes": [],
           "rehearsal_main": cfg.get("rehearsal_main"),
           "no_rehearsal": None if cfg["rehearsals"] else "not run, by the author's decision (a deviation from R1)"}
    wanted = {}
    for pairs in cfg["rehearsals"].values():
        for rb, rep in pairs:
            wanted.setdefault(rb, set()).add(rep)
    for rb, ids in wanted.items():
        rman, rrec, inputs[rb] = batch_record(data, rb)
        if rrec["prompt"] is None or rrec["prompt"]["file"] != cfg["prompt"]:
            raise SystemExit("set %s: rehearsal %s did not run %s" % (name, rb, cfg["prompt"]))
        out["rehearsal_batches"][rb] = rrec
        rworld = json.loads((ROOT / rman["params"]["world_path"]).read_text(encoding="utf-8"))
        out["rehearsal_episodes"] += [episode(data, rb, "rehearsal", entry, rworld, recompute, False)
                                      for entry in rman["episodes"] if entry["id"] in ids]
    out["totals"] = totals(data, eps)
    if out["rehearsal_episodes"]:
        out["rehearsal_totals"] = {"episodes": len(out["rehearsal_episodes"]),
                                   "done": sum(e["ended_by"] == "DONE" for e in out["rehearsal_episodes"]),
                                   "range_limit": {k: sum(e["range_limit"][k] or 0 for e in out["rehearsal_episodes"])
                                                   for k in ("detections", "beyond_prompt_limit", "beyond_and_rejected",
                                                             "beyond_and_used")}}
    return out


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--data", default=str(ROOT / "data"))
    ap.add_argument("--set", action="append", choices=sorted(SETS),
                    help="a set to analyse (repeatable); default: every set whose car batch exists under --data")
    ap.add_argument("--out", default=str(pathlib.Path(__file__).with_name("result")))
    a = ap.parse_args(argv)
    names = a.set or [n for n, c in SETS.items() if os.path.exists(os.path.join(a.data, "batches", c["car"], "manifest.json"))]
    recompute = load_tool("real_replay").recompute_with_tool(0.3, 0.0)
    doc = {"schema": "bm.closed_loop_car/2", "sets": {}, "inputs": {}}
    for name in names:
        doc["sets"][name] = run_set(a.data, name, recompute, doc["inputs"])
    doc["b2_same_start"] = b2_same_start({e["scenario"] for S in doc["sets"].values() for e in S["episodes"]})
    doc["created"] = time.strftime("%Y-%m-%dT%H:%M:%S%z")
    pathlib.Path(a.out + ".json").write_text(json.dumps(doc, indent=1) + "\n", encoding="utf-8")
    md = markdown(doc)
    pathlib.Path(a.out + ".md").write_text(md, encoding="utf-8")
    sys.stdout.write(md)
    return 0


if __name__ == "__main__":
    sys.exit(main())
