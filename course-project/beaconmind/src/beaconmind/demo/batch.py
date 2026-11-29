"""One episode of a car batch (tools/car_batch.py: data/batches/<label>/episodes/<id>/) as an Episode for the video.

A batch episode folder holds the harness's rows (seed_<n>.jsonl, seed_<n>.moves.jsonl), backend/steps.jsonl and
truth.jsonl, but no world.json or summary.json: the batch keeps those in its manifest.json (the episode's start pose in
the room, its result, its final pose error) and its model turns in the batch-wide spend.jsonl. This module reads them
and builds what the video needs:

- the room drawn in the episode's map frame (the surveyed world file moved to the start pose the batch measured);
- the model turns placed on the host clock (spend.jsonl rows inside the episode's window, from the recorder's
  batch_markers.jsonl or the manifest's started/ended times);
- for a real car, the windows in which the wheels actually turned, from the recorder's move logs (moves/*.jsonl:
  from the driver's start event to its stop event or the last encoder change, whichever is later), instead of the
  harness's commanded -> result times, which also hold the stop confirmation and the odometry read-back;
- for a dry run (simulated car), the simulator's own pose (truth.jsonl sim_truth_world, moved into the map frame);
- the checks against the manifest and the batch's spend (check_batch) and the numbers the cards print (batch_numbers),
  each with its source.

Reads, and never writes, every input.

AI-assisted: Claude Opus 5.5 via Claude Code, 2026-11-29: wrote this module.
"""
import datetime
import glob
import json
import math
import os

from . import episode as E


def _jsonl(path):
    with open(path, encoding="utf-8") as fh:
        return [json.loads(line) for line in fh if line.strip()]


def _epoch(iso):
    """'2026-11-29T05:58:34Z' -> host epoch seconds."""
    return datetime.datetime.strptime(iso, "%Y-%m-%dT%H:%M:%SZ").replace(tzinfo=datetime.timezone.utc).timestamp()


def manifest_entry(manifest_path, episode_id):
    """(manifest, the episode's entry) from a batch manifest.json."""
    with open(manifest_path, encoding="utf-8") as fh:
        m = json.load(fh)
    for e in m.get("episodes") or []:
        if e.get("id") == episode_id:
            return m, e
    raise ValueError("%s has no episode %r" % (manifest_path, episode_id))


def episode_window(entry, markers_path=None):
    """(start, end) host epoch of the episode: the recorder's batch_markers.jsonl when given (to the millisecond),
    else the manifest's started/ended (to the second)."""
    if markers_path and os.path.exists(markers_path):
        t0 = t1 = None
        for r in _jsonl(markers_path):
            if r.get("episode") != entry["id"]:
                continue
            if r.get("event") == "episode_start" and t0 is None:
                t0 = float(r["t_unix"])
            elif r.get("event") == "episode_end":
                t1 = float(r["t_unix"])
        if t0 is not None and t1 is not None:
            return t0, t1
    return _epoch(entry["started"]), _epoch(entry["ended"]) + 1.0


def spend_in_window(spend_path, t0, t1):
    """The batch's spend.jsonl rows (one per model turn) inside [t0, t1]."""
    return [r for r in _jsonl(spend_path) if t0 <= float(r["t"]) <= t1]


def to_map_pose(start, pose):
    """A room-frame pose in the episode's map frame (the start pose is the origin; plan C1)."""
    from beaconmind.envs import kinsim_room as kr
    x, y = kr.to_map(start, pose["x_m"], pose["y_m"])
    return {"x_m": x, "y_m": y, "theta_deg": E.wrap_deg(pose["theta_deg"] - start["theta_deg"])}


def sim_truth(truth_path, start):
    """[map-frame pose or None] per row of a dry run's truth.jsonl (sim_truth_world: the simulator's own pose)."""
    out = []
    for r in _jsonl(truth_path):
        w = r.get("sim_truth_world")
        out.append(to_map_pose(start, w) if w else None)
    return out


def movelog_windows(session_dir):
    """[(start, end, action, obs_id)] host epoch of every move log in the recorder session's moves/ folder: from the
    driver's start event to the later of its stop event and the last change of either encoder (the wheels coasting)."""
    out = []
    for path in sorted(glob.glob(os.path.join(session_dir, "moves", "*.jsonl"))):
        rows = _jsonl(path)
        head = next((r for r in rows if r.get("ev") == "header"), None)
        start = next((r for r in rows if r.get("ev") == "start"), None)
        if not head or not start:
            continue
        off = float(head["t_unix"]) - float(head["t_monotonic"])
        end = max([float(r["t"]) for r in rows if r.get("ev") == "stop"] or [float(start["t"])])
        prev = None
        for r in rows:
            if r.get("ev") != "tel":
                continue
            if prev is not None and (r.get("l") != prev.get("l") or r.get("r") != prev.get("r")):
                end = max(end, float(r["t_rx"]))
            prev = r
        cmd = head.get("cmd") or {}
        out.append((float(start["t"]) + off, end + off, cmd.get("action"), cmd.get("obs_id")))
    return sorted(out)


def wheel_windows(steps, logs, slack_s=0.5):
    """{step k: (start, end)}: the move log whose start falls inside step k's commanded -> result window (slack_s
    before the command for clock rounding) and whose action is the step's executed move."""
    out = {}
    for s in steps:
        if not s.move or s.move_t1 <= s.move_t0:
            continue
        hits = [(a, b) for a, b, act, _o in logs
                if s.move_t0 - slack_s <= a <= s.move_t1 and act == s.move.get("action")]
        if len(hits) == 1:
            out[s.k] = hits[0]
    return out


def use_wheel_windows(ep, windows):
    """Move each step's drawn motion to the wheels' window (steps without one keep the harness's times)."""
    for s in ep.steps:
        if s.k in windows:
            s.move_t0, s.move_t1 = windows[s.k]
    ep.move_windows = [(s.move_t0, s.move_t1) for s in ep.steps if s.move and s.move_t1 > s.move_t0]
    return ep


def load_batch_episode(root, spec, draw_motion=True):
    """Episode of one batch episode. spec (paths relative to root): run_dir, manifest, episode, world, spend;
    time_base "steps" (a dry run, the simulated car: the step durations, motion drawn at the commanded speed) or
    "epoch" (the real car: the host clock); recorder_session (epoch: markers and move logs); truth "sim" (a dry
    run's simulator pose) or "rows" (the batch's tag fix, tracked between fixes; the default)."""
    rel = lambda p: p if (p is None or os.path.isabs(p)) else os.path.join(root, p)  # noqa: E731
    run_dir = rel(spec["run_dir"])
    manifest, entry = manifest_entry(rel(spec["manifest"]), spec["episode"])
    session = rel(spec.get("recorder_session"))
    markers = os.path.join(session, "batch_markers.jsonl") if session else None
    w0, w1 = episode_window(entry, markers)
    spend = spend_in_window(rel(spec["spend"]), w0, w1) if spec.get("spend") else None
    base = spec.get("time_base", "steps")
    if base == "epoch":
        bpath = os.path.join(run_dir, "backend", "steps.jsonl")
        backend = _jsonl(bpath) if os.path.exists(bpath) else []
        ep = E.load_episode(run_dir, entry.get("seed"), time_base="epoch", backend_steps=backend, spend_rows=spend)
        if session and spec.get("wheel_motion", True):
            use_wheel_windows(ep, wheel_windows(ep.steps, movelog_windows(session)))
    else:
        ep = E.load_episode(run_dir, entry.get("seed"), time_base="steps", draw_motion=draw_motion)
    from beaconmind.envs import kinsim_room as kr
    start = {k: float(entry["start_pose_world"][k]) for k in ("x_m", "y_m", "theta_deg")}
    scene = kr.room_scene(kr.load_world(rel(spec["world"])), start, drive_inset_m=float(spec.get("drive_inset_m", 0.0)))
    ep.scene = scene
    ep.tags = [{k: t.get(k) for k in ("tag", "id", "x_m", "y_m", "normal_deg", "uid", "wall")} for t in scene["tags"]]
    ep.start_pose_world = start
    rows_truth_last = ep.steps[-1].truth if ep.steps else None
    if spec.get("truth") == "sim":
        poses = sim_truth(os.path.join(run_dir, "truth.jsonl"), start)
        if len(poses) != len(ep.steps):
            raise ValueError("truth.jsonl has %d rows for %d steps" % (len(poses), len(ep.steps)))
        for s, p in zip(ep.steps, poses):
            s.truth = p
    params = manifest.get("params") or {}
    ep.run = {"started": entry.get("started"), "seeds": [entry.get("seed")],
              "env": {"max_range": params.get("max_range_m"), "start_world": start},
              "world_file": params.get("world_path"), "real_car": bool(manifest.get("real_car"))}
    res = entry.get("result") or {}
    ep.summary = {"steps": res.get("steps"), "ended_by": res.get("ended_by"),
                  "cost_usd": sum(float(r["usd"]) for r in spend) if spend is not None else None,
                  "final_pose_error": entry.get("final_pose_error")}
    ep.batch = {"manifest": manifest, "entry": entry, "window": (w0, w1), "spend_rows": spend,
                "source": os.path.relpath(run_dir, root), "rows_truth_last": rows_truth_last}
    return ep


# ---------------------------------------------------------------- checks and numbers

def check_batch(ep):
    """[(what, from the step rows, from the manifest or spend.jsonl, agrees)] (the batch analogue of
    episode.check_against_summary)."""
    entry = ep.batch["entry"]
    out = []

    def add(what, mine, theirs, tol=0.0):
        ok = theirs is not None and (abs(mine - theirs) <= tol if isinstance(mine, float) else mine == theirs)
        out.append((what, mine, theirs, ok))

    res = entry.get("result") or {}
    add("steps", len(ep.steps), res.get("steps"))
    add("ended by", (ep.end or {}).get("ended_by"), res.get("ended_by"))
    if ep.summary.get("cost_usd") is not None:
        add("cost (US$)", round(ep.cost_total, 4), round(ep.summary["cost_usd"], 4), 0.001)
    fe = entry.get("final_pose_error") or {}
    s = ep.steps[-1]
    fin = entry.get("agent_final_pose_map")
    if fin and s.estimate:
        add("final carried pose (m)", round(E.pose_error_m(s.estimate, fin), 3), 0.0, 0.006)
    ref, rows_truth = entry.get("truth_at_that_step_map"), ep.batch.get("rows_truth_last")
    if ref and rows_truth:
        add("final reference pose (m)", round(E.pose_error_m(rows_truth, ref), 3), 0.0, 0.001)
    if fe.get("m") is not None and fin and entry.get("truth_at_that_step_map"):
        add("final pose error (m)", round(E.pose_error_m(fin, entry["truth_at_that_step_map"]), 3), float(fe["m"]),
            0.0015)
    return out


def phantom_entries(entries, tags, radius=E.MAP_RADIUS_M):
    """Map entries whose nearest tag with the same ID is further than radius (or that have no such tag)."""
    n = 0
    for b in entries or []:
        if not isinstance(b, dict) or not E._finite(b.get("x_m")) or not E._finite(b.get("y_m")):
            n += 1
            continue
        d = [math.hypot(b["x_m"] - t["x_m"], b["y_m"] - t["y_m"]) for t in tags if t["id"] == b.get("id")]
        n += (not d or min(d) > radius)
    return n


def prompt_numbers(nums, root, prompt_path, prefix, note=None):
    """The system prompt the episode ran with: prefix.prompt-version from its file name (robot_system_prompt_<v>.txt)
    and prefix.prompt-range-m from its rule 3 (a detection is rejected when range_m > <limit>). The batch logs only a
    hash of the prompt inside its config hash, so the file is named in the configuration, with `note` saying why."""
    import re
    path = prompt_path if os.path.isabs(prompt_path) else os.path.join(root, prompt_path)
    with open(path, encoding="utf-8") as fh:
        text = fh.read()
    m = re.fullmatch(r"robot_system_prompt_(v[0-9.]+(?:-[a-z]+)?)\.txt", os.path.basename(path))
    if not m:
        raise ValueError("%s is not a robot_system_prompt_<version>.txt file" % path)
    lim = re.findall(r"Per detection: rejected if [^\n]*?range_m > ([0-9]+(?:\.[0-9]+)?)", text)
    if len(lim) != 1:
        raise ValueError("%s: expected one range rule, found %d" % (path, len(lim)))
    src = os.path.relpath(path, root) + ((" (" + note + ")") if note else "")
    nums.put(prefix + ".prompt-version", m.group(1), src + ": file name")
    nums.put(prefix + ".prompt-range-m", lim[0], src + ": rule 3, rejected if range_m > the limit")
    return nums


def evidence_final_error(nums, root, ep, spec, prefix):
    """prefix.final-err-truth-cm: the episode's final pose error as the report's evidence gives it (spec: result, the
    closed-loop result.json of evidence/M3/M3.T18; set, e.g. prompt20; list, "episodes" for the car or
    "rehearsal_episodes" for a dry run; key, e.g. vs_end_circle_m or vs_sim_truth_m). The entry is the one of this
    batch and episode, and it is used only when the result's hash of this episode's seed log matches the file read here
    and the result names the same prompt file (spec prompt), so the number cannot belong to another run."""
    import hashlib
    path = spec["result"] if os.path.isabs(spec["result"]) else os.path.join(root, spec["result"])
    with open(path, encoding="utf-8") as fh:
        res = json.load(fh)
    src = ep.batch["source"]
    batch, episode = os.path.normpath(src).split(os.sep)[-3], ep.batch["entry"]["id"]
    seed_log = os.path.join(ep.run_dir, "seed_%d.jsonl" % ep.seed)
    with open(seed_log, "rb") as fh:
        mine = hashlib.sha256(fh.read()).hexdigest()[:12]
    theirs = ((res.get("inputs") or {}).get(batch) or {}).get("seed_logs_sha12", {}).get(episode)
    if mine != theirs:
        raise ValueError("%s: the seed log of %s %s is %s here, %s there" % (path, batch, episode, mine, theirs))
    st = res["sets"][spec["set"]]
    rows = [e for e in st[spec["list"]] if e.get("batch") == batch and e.get("episode") == episode]
    if len(rows) != 1:
        raise ValueError("%s: %d entries for %s %s in sets.%s.%s" % (path, len(rows), batch, episode, spec["set"],
                                                                     spec["list"]))
    if spec.get("prompt"):
        pb = st["batch"] if spec["list"] == "episodes" else st["rehearsal_batches"][batch]
        if (pb.get("prompt") or {}).get("file") != spec["prompt"]:
            raise ValueError("%s: %s ran prompt %s, not %s" % (path, batch, (pb.get("prompt") or {}).get("file"),
                                                                spec["prompt"]))
    v = rows[0]["final_error"][spec["key"]]
    if v is None:
        raise ValueError("%s: %s %s has no final_error.%s" % (path, batch, episode, spec["key"]))
    rel = os.path.relpath(path, root)
    nums.put(prefix + ".final-err-truth-cm", "%.1f" % (100 * float(v)),
             "%s sets.%s.%s[%s %s].final_error.%s (m to cm; seed log sha12 %s matches)"
             % (rel, spec["set"], spec["list"], batch, episode, spec["key"], mine))
    return nums


def batch_numbers(nums, ep, prefix):
    """Put the episode's numbers under prefix.* with their sources (every one read or counted from the logs)."""
    src = ep.batch["source"]
    entry = ep.batch["entry"]
    rows = "%s/seed_%d.jsonl" % (src, ep.seed)
    man = "%s manifest.json episode %s" % (os.path.dirname(os.path.dirname(src)), entry["id"])
    # the local date (CST, UTC-6) on which the episode ran
    local = (datetime.datetime.strptime(entry["started"], "%Y-%m-%dT%H:%M:%SZ") - datetime.timedelta(hours=6)).date()
    nums.put(prefix + ".date", local.isoformat(), man + " started (UTC-6)")
    nums.put(prefix + ".date-long", "%d %s %d" % (local.day, local.strftime("%B"), local.year),
             man + " started (UTC-6)")
    ts = entry.get("target_start") or {}
    if ts:
        nums.put(prefix + ".start-id", str(ts.get("id")), man + " target_start id")
        nums.put(prefix + ".start", "(%.2f, %.2f, %d°)" % (ts["x_m"], ts["y_m"], round(ts["theta_deg"])),
                 man + " target_start (room frame)")
    nums.put(prefix + ".steps", str(len(ep.steps)), rows + " rows")
    nums.put(prefix + ".last-step", str(len(ep.steps) - 1), rows + " rows")
    moves = [s for s in ep.steps if s.move and s.move.get("result") != "refused"]
    nums.put(prefix + ".moves", str(len(moves)), rows + " executed_move, counted")
    fwd = [s for s in moves if str(s.move.get("action", "")).startswith("FORWARD")]
    nums.put(prefix + ".forward-moves", str(len(fwd)), rows + " executed FORWARD moves, counted")
    nums.put(prefix + ".turn-moves", str(len(moves) - len(fwd)), rows + " executed turns, counted")
    nums.put(prefix + ".tags", str(len(ep.tags)), "%s tags" % ep.run.get("world_file"))
    final_map = ep.steps[-1].report.get("map") or []
    nums.put(prefix + ".tags-mapped", str(len(E.mapped_tags(final_map, ep.tags))),
             rows + " last report's map against the world file's tags (within %.2f m, plan C10.3)" % E.MAP_RADIUS_M)
    nums.put(prefix + ".map-entries", str(len(final_map)), rows + " last report's map, counted")
    nums.put(prefix + ".phantoms", str(phantom_entries(final_map, ep.tags)),
             rows + " last report's map entries with no same-ID tag within %.2f m" % E.MAP_RADIUS_M)
    refused = sum(1 for s in ep.steps for m in s.move_calls if m.get("tool_result") in ("refused", "error"))
    nums.put(prefix + ".refused", str(refused), rows + " move_calls refused, counted")
    nums.put(prefix + ".estops", str(sum(1 for s in ep.steps for c in s.calls if c.tool == "emergency_stop")),
             rows + " emergency_stop calls, counted")
    calls = [c for s in ep.steps for c in s.calls]
    nums.put(prefix + ".tool-calls", str(len(calls)), rows + " calls, counted")
    nums.put(prefix + ".tool-errors", str(sum(1 for c in calls if not c.ok)), rows + " calls answered with an error")
    nums.put(prefix + ".fallbacks", str(sum(1 for s in ep.steps if s.fallback)), rows + " fallback rows, counted")
    nums.put(prefix + ".turns", str(sum(len(s.turn_ends) for s in ep.steps)), rows + " model turns, counted")
    fixes = sum(1 for s in ep.steps if s.report.get("pose_source") in ("position_fix", "beacon_fix", "relocalised"))
    nums.put(prefix + ".fix-steps", str(fixes), rows + " reports whose pose came from a fix, counted")
    nums.put(prefix + ".ended-by", str((ep.end or {}).get("ended_by")), rows + " last row episode_end")
    fe = entry.get("final_pose_error") or {}
    if fe.get("truth_sigma_xy_m") is not None:
        nums.put(prefix + ".ref-sigma-cm", "%.0f" % (100 * float(fe["truth_sigma_xy_m"])),
                 man + " final_pose_error truth_sigma_xy_m (to cm)")
    models = sorted({t.get("model") for s in ep.steps for t in (s.turn_models or []) if t})
    if len(models) == 1:
        nums.put(prefix + ".model", models[0], rows + " turns model")
    if fe.get("m") is not None:
        nums.put(prefix + ".final-err-cm", "%.1f" % (100 * float(fe["m"])), man + " final_pose_error m (to cm)")
        nums.put(prefix + ".final-err-deg", "%.0f" % float(fe["deg"]), man + " final_pose_error deg")
    if ep.time_base == "steps":
        total = sum(s.seconds for s in ep.steps)
        how = rows + " seconds, summed"
    else:
        total = ep.steps[-1].t1 - ep.steps[0].t0
        how = rows + " host clock, first sensing to the last step's end"
    nums.put(prefix + ".time-min", "%.0f" % (total / 60.0), how)
    nums.put(prefix + ".time-mmss", "%d:%02d" % divmod(int(total + 0.5), 60), how)
    nums.put(prefix + ".step-mean-s", "%.0f" % (sum(s.seconds for s in ep.steps) / len(ep.steps)),
             rows + " seconds, mean")
    nums.put(prefix + ".cost", "%.2f" % ep.cost_total, rows + " turns cost_usd, summed")
    cmds = [(s.move or {}).get("command") or {} for s in moves]
    for key, name, fmt in (("v_max_mps", "v-max", "%.2f"), ("w_max_dps", "w-max", "%.0f")):
        vals = {c.get(key) for c in cmds if c.get(key) is not None}
        if len(vals) == 1:
            nums.put(prefix + "." + name, fmt % vals.pop(), rows + " executed_move command " + key)
    if ep.move_windows and ep.time_base == "epoch":
        drive = sum(b - a for a, b in ep.move_windows)
        nums.put(prefix + ".wheels-s", "%.0f" % drive, "recorder move logs: wheel motion, summed")
    return nums
