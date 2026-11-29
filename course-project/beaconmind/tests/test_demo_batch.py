"""Tests of beaconmind.demo.batch (a car batch's episode for the video) and beaconmind.demo.captions.

A two-step batch is written by hand in tmp_path (manifest, episode rows, moves, backend sensings, truth, the batch's
spend, the recorder's markers and move logs); the two real episodes the video shows are checked against their
manifests when their git-ignored folders are present (skipped otherwise).

AI-assisted: Claude Opus 5.5 via Claude Code, 2026-11-29: wrote these tests.
"""
import json
import os

import pytest

import beaconmind
from beaconmind.demo import batch as B
from beaconmind.demo import captions as CAP
from beaconmind.demo import episode as E
from beaconmind.demo import numbers as N

ROOT = str(beaconmind.course_root())
START = {"x_m": 2.0, "y_m": 1.5, "theta_deg": 90.0}
CMD = {"TURN_LEFT_30": {"distance_m": 0.0, "angle_deg": 30.0, "v_max_mps": 0.15, "w_max_dps": 45.0},
       "FORWARD_25": {"distance_m": 0.25, "angle_deg": 0.0, "v_max_mps": 0.15, "w_max_dps": 45.0}}
WORLD = {"schema": "bm.world/1", "world_id": "test-room",
         "arena": {"polygon_m": [[0, 0], [4, 0], [4, 4], [0, 4]], "drive_polygon_m": [[0, 0], [4, 0], [4, 4], [0, 4]]},
         "tags": [{"uid": "T00", "id": 7, "x_m": 2.0, "y_m": 4.0, "z_m": 0.2, "normal_deg": -90.0, "wall": "n",
                   "black_size_m": 0.16},
                  {"uid": "T01", "id": 9, "x_m": 4.0, "y_m": 2.0, "z_m": 0.2, "normal_deg": 180.0, "wall": "e",
                   "black_size_m": 0.16}],
         "start_pose": START}


def _w(path, rows):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "w") as fh:
        fh.writelines(json.dumps(r) + "\n" for r in rows)


def _row(k, move, calls, report_src, mapping, decision=None, end=None, truth=None):
    rep = {"pose": {"x_m": 0.0, "y_m": 0.1 * k, "theta_deg": 0.0}, "pose_source": report_src, "map": mapping,
           "decision": decision or move, "note": "n"}
    turns = [{"seconds": 2.0, "tool_uses": len(calls), "cost_usd": 0.5, "model": "claude-opus-5-5"},
             {"seconds": 1.0, "tool_uses": 0, "cost_usd": 0.25, "model": "claude-opus-5-5"}]
    return {"step": k, "seconds": 3.0, "turns": turns, "calls": calls, "report": rep, "next_prev": rep,
            "decision": decision or move, "fallback": False, "estimate_pose": rep["pose"],
            "harness_prior": rep["pose"], "truth": truth or {"x_m": 0.0, "y_m": 0.1 * k, "theta_deg": 0.0},
            "observation": {"detections": [{"det": 0, "id": 7, "range_m": 2.5, "bearing_deg": 0.0}]},
            "executed_move": {"action": move, "result": "done", "command": dict(CMD[move], action=move)} if move else None,
            "move_calls": [{"action": move, "tool_result": "done", "validator_ok": True}] if move else [],
            "violations": [], "episode_end": end}


@pytest.fixture
def batch(tmp_path):
    """A two-step batch: step 0 turns (commanded at 1003.0, result 1005.5), step 1 decides DONE."""
    ep = tmp_path / "b" / "episodes" / "ep01-a1"
    m1 = [{"beacon": "B7", "id": 7, "x_m": 2.5, "y_m": 0.0, "state": "confirmed"}]
    gate = {"tool": "gate_detection", "args": {"det": 0},
            "result": {"candidates": [{"beacon": "B7", "in_gate": True, "point_distance_m": 0.01}]}}
    fix = {"tool": "fix_pose", "args": {}, "result": {"position": {"delta_m": 0.01}}}
    mp = {"tool": "map_point", "args": {"det": 0}, "result": {"x_m": 2.5, "y_m": 0.0}}
    rows = [_row(0, "TURN_LEFT_30", [mp], "odometry", m1),
            _row(1, None, [gate, fix], "position_fix", m1, decision="DONE",
                 end={"ended_by": "DONE", "detail": "decision"})]
    _w(str(ep / "seed_1.jsonl"), rows)
    _w(str(ep / "seed_1.moves.jsonl"), [{"step": 0, "phase": "commanded", "action": "TURN_LEFT_30", "t": 1003.0},
                                        {"step": 0, "phase": "result", "action": "TURN_LEFT_30", "t": 1005.5}])
    _w(str(ep / "backend" / "steps.jsonl"), [
        {"type": "step", "step": 0, "t_unix": 1000.0, "frames": [{"file": "a.jpg", "t_resp_ns": 999_500_000_000}],
         "sense": {"detections": [{"det": 0, "id": 7, "range_m": 2.5}]},
         "detections_internal": [{"det": 0, "id": 7, "base_xyz_m": [2.5, 0.0, 0.2]}]},
        {"type": "step", "step": 1, "t_unix": 1006.0, "frames": [{"file": "b.jpg", "t_resp_ns": 1_005_800_000_000}]}])
    _w(str(ep / "truth.jsonl"), [{"row": 0, "sim_truth_world": {"x_m": 2.0, "y_m": 1.5, "theta_deg": 90.0}},
                                 {"row": 1, "sim_truth_world": {"x_m": 1.9, "y_m": 1.5, "theta_deg": 90.0}}])
    _w(str(tmp_path / "b" / "spend.jsonl"), [{"t": 1002.0, "usd": 0.5}, {"t": 1003.0, "usd": 0.25},
                                             {"t": 1008.0, "usd": 0.5}, {"t": 1009.0, "usd": 0.25},
                                             {"t": 2000.0, "usd": 9.0}])       # another episode's turn
    manifest = {"real_car": True, "params": {"world_path": "w.json", "max_range_m": 3.0},
                "episodes": [{"id": "ep01-a1", "seed": 1, "started": "1970-01-01T00:16:30Z",
                              "ended": "1970-01-01T00:16:59Z", "start_pose_world": START,
                              "target_start": {"x_m": 2.0, "y_m": 1.5, "theta_deg": 90.0, "id": "S9"},
                              "result": {"ended_by": "DONE", "steps": 2},
                              "agent_final_pose_map": rows[-1]["estimate_pose"],
                              "truth_at_that_step_map": rows[-1]["truth"],
                              "final_pose_error": {"m": 0.0, "deg": 0.0, "truth_sigma_xy_m": 0.05}}]}
    (tmp_path / "b" / "manifest.json").write_text(json.dumps(manifest))
    (tmp_path / "w.json").write_text(json.dumps(WORLD))
    sess = tmp_path / "s"
    _w(str(sess / "batch_markers.jsonl"), [{"event": "episode_start", "episode": "ep01-a1", "t_unix": 999.0},
                                           {"event": "episode_end", "episode": "ep01-a1", "t_unix": 1010.0}])
    # the driver started at 1003.3 (monotonic 50.3), stopped at 1004.0, the encoders last changed at 1004.1
    _w(str(sess / "moves" / "move_1_TURN_LEFT_30.jsonl"), [
        {"ev": "header", "cmd": {"action": "TURN_LEFT_30", "obs_id": "ep01-a1-s001"}, "t_unix": 1003.2,
         "t_monotonic": 50.2},
        {"ev": "start", "t": 50.3},
        {"ev": "tel", "t_rx": 50.35, "l": 0, "r": 0}, {"ev": "tel", "t_rx": 50.6, "l": -10, "r": 20},
        {"ev": "stop", "t": 51.0},
        {"ev": "tel", "t_rx": 51.1, "l": -12, "r": 24}, {"ev": "tel", "t_rx": 51.3, "l": -12, "r": 24},
        {"ev": "result", "t": 51.4, "result": {"duration_s": 1.1}}])
    return {"root": str(tmp_path), "spec": {"run_dir": "b/episodes/ep01-a1", "manifest": "b/manifest.json",
                                            "episode": "ep01-a1", "spend": "b/spend.jsonl", "world": "w.json",
                                            "recorder_session": "s"}}


def test_movelog_window_runs_from_the_start_to_the_last_encoder_change(batch):
    logs = B.movelog_windows(os.path.join(batch["root"], "s"))
    assert len(logs) == 1
    a, b, act, oid = logs[0]
    assert (round(a, 3), round(b, 3), act, oid) == (1003.3, 1004.1, "TURN_LEFT_30", "ep01-a1-s001")


def test_the_episode_window_comes_from_the_markers_else_the_manifest(batch):
    _m, entry = B.manifest_entry(os.path.join(batch["root"], "b", "manifest.json"), "ep01-a1")
    assert B.episode_window(entry, os.path.join(batch["root"], "s", "batch_markers.jsonl")) == (999.0, 1010.0)
    assert B.episode_window(entry) == (990.0, 1020.0)
    assert len(B.spend_in_window(os.path.join(batch["root"], "b", "spend.jsonl"), 999.0, 1010.0)) == 4
    with pytest.raises(ValueError):
        B.manifest_entry(os.path.join(batch["root"], "b", "manifest.json"), "ep09-a1")


def test_a_real_episode_draws_its_move_while_the_wheels_turned(batch):
    ep = B.load_batch_episode(batch["root"], dict(batch["spec"], time_base="epoch"))
    s0 = ep.steps[0]
    assert (round(s0.move_t0, 3), round(s0.move_t1, 3)) == (1003.3, 1004.1)       # not 1003.0 -> 1005.5
    assert [tuple(round(x, 3) for x in w) for w in ep.move_windows] == [(1003.3, 1004.1)]
    assert ep.steps[0].t0 == 1000.0 and ep.steps[1].t0 == 1006.0
    assert ep.cost_total == pytest.approx(1.5)                    # the other episode's turn is outside the window
    assert all(ok for *_x, ok in B.check_batch(ep))
    # the room is in the map frame of the start pose: the tag on the north wall is 2.5 m straight ahead
    t7 = [t for t in ep.tags if t["id"] == 7][0]
    assert (round(t7["x_m"], 6), round(t7["y_m"], 6)) == (2.5, 0.0)
    ep.batch["entry"]["result"]["steps"] = 3
    assert {w for w, *_x, ok in B.check_batch(ep) if not ok} == {"steps"}


def test_a_dry_run_uses_the_simulator_pose_in_the_map_frame(batch):
    ep = B.load_batch_episode(batch["root"], dict(batch["spec"], time_base="steps", truth="sim",
                                                  recorder_session=None), draw_motion=True)
    assert ep.steps[0].truth == pytest.approx({"x_m": 0.0, "y_m": 0.0, "theta_deg": 0.0})
    assert ep.steps[1].truth["y_m"] == pytest.approx(0.1)          # 0.1 m west in the room = 0.1 m left of a car facing north
    assert ep.move_windows == [pytest.approx((3.0, 3.0 + 30.0 / 45.0))]
    assert ep.batch["rows_truth_last"]["y_m"] == pytest.approx(0.1)


def test_batch_numbers_are_counted_from_the_rows(batch):
    ep = B.load_batch_episode(batch["root"], dict(batch["spec"], time_base="epoch"))
    n = B.batch_numbers(N.Numbers(), ep, "car")
    got = {k: n[k] for k in ("car.steps", "car.moves", "car.tags-mapped", "car.phantoms", "car.refused",
                             "car.start-id", "car.model", "car.ref-sigma-cm", "car.final-err-cm", "car.cost")}
    assert got == {"car.steps": "2", "car.moves": "1", "car.tags-mapped": "1", "car.phantoms": "0", "car.refused": "0",
                   "car.start-id": "S9", "car.model": "claude-opus-5-5", "car.ref-sigma-cm": "5",
                   "car.final-err-cm": "0.0", "car.cost": "1.50"}
    assert "seed_1.jsonl" in n.source("car.steps")


def _calls(*items):
    return [E.Call(t, a, r, 0.0, ok) for t, a, r, ok in items]


def test_captions_grow_through_the_step_from_the_logged_calls():
    obs = {"detections": [{"det": 0, "id": 12}, {"det": 1, "id": 5}]}
    gate = ("gate_detection", {"det": 0}, {"candidates": [{"beacon": "B12", "in_gate": True}]}, True)
    fix = ("fix_pose", {}, {"position": {"delta_m": 0.01}}, True)
    err = ("fix_pose", {}, {"status": "error", "error": "x"}, False)
    mp = ("map_point", {"det": 1}, {"x_m": 1.0, "y_m": 0.0}, True)
    step = E.Step(k=3, t0=0, t1=10, t_report=6, move_t0=7, move_t1=8, seconds=6, turn_ends=[], turn_costs=[],
                  calls=[], observation=obs, raw_dets=[], report={"pose_source": "beacon_fix"}, decision="TURN_LEFT_30",
                  move={"action": "TURN_LEFT_30", "command": {"angle_deg": 15.0, "distance_m": 0.0}})
    assert CAP.caption(step, 1.0, [], False, False) == "Sees 2 tags"
    assert CAP.caption(step, 3.0, _calls(err), False, False) == "Sees 2 tags"                # an error adds nothing
    assert CAP.caption(step, 4.0, _calls(gate, fix, mp), False, False) == \
        "Sees 2 tags · matches a tag to its map · position fix · maps tag ID 5"
    # once the report is written its pose_source names the fix; the angle is the command's, never typed
    assert CAP.caption(step, 6.5, _calls(gate, fix), True, False) == \
        "Sees 2 tags · matches a tag to its map · full fix · decides: turn left 15°"
    assert CAP.caption(step, 7.5, _calls(gate, fix), True, True) == "Turning left 15°"
    fwd = {"action": "FORWARD_25", "command": {"distance_m": 0.25, "angle_deg": 0.0}}
    assert CAP.move_phrase(fwd) == "Driving 25 cm forward" and CAP.move_phrase(fwd, False) == "drive 25 cm"
    assert CAP.observation_phrase({"detections": []}) == "No tag in view"
    assert CAP.observation_phrase({"detections": [{"id": 4}]}) == "Sees tag ID 4"
    done = E.Step(k=9, t0=0, t1=1, t_report=1, move_t0=1, move_t1=1, seconds=1, turn_ends=[], turn_costs=[], calls=[],
                  observation={}, raw_dets=[], report={"pose_source": "odometry"}, decision="DONE")
    assert CAP.caption(done, 1.0, [], True, False) == "No tag in view · decides DONE"


def _cfg():
    with open(os.path.join(ROOT, "configs", "demo_video.json")) as fh:
        return json.load(fh)


@pytest.mark.parametrize("part", ["sim", "car"])
def test_the_video_s_episodes_agree_with_their_batch(part):
    cfg = _cfg()
    spec = dict(cfg["sim"], time_base="steps") if part == "sim" else \
        dict((cfg.get("car") or {}).get("inputs") or {}, time_base="epoch")
    if not spec.get("manifest") or not os.path.exists(os.path.join(ROOT, spec["manifest"])):
        pytest.skip("the batch folders are git-ignored and not here")
    ep = B.load_batch_episode(ROOT, spec)
    rows = B.check_batch(ep)
    assert [w for w, *_x, ok in rows if not ok] == []
    assert {w for w, *_x in rows} >= {"steps", "ended by", "cost (US$)", "final pose error (m)"}
    if part == "car":
        # every executed move found its wheel window in the recorder's move logs, inside the harness's own window
        moves = [s for s in ep.steps if s.move]
        assert len(ep.move_windows) == len(moves)
        assert all(0.2 < s.move_t1 - s.move_t0 < 4.0 for s in moves)


def test_the_prompt_numbers_come_from_its_file_name_and_its_range_rule(tmp_path):
    p = tmp_path / "prompts" / "robot_system_prompt_v9.1-room.txt"
    p.parent.mkdir()
    p.write_text("RULES\n3 Per detection: rejected if quality < 0.5, range_m > 3.0, or an id outside 0-29.\n")
    n = B.prompt_numbers(N.Numbers(), str(tmp_path), "prompts/robot_system_prompt_v9.1-room.txt", "car", "why")
    assert (n["car.prompt-version"], n["car.prompt-range-m"]) == ("v9.1-room", "3.0")
    assert n.source("car.prompt-range-m").startswith("prompts/robot_system_prompt_v9.1-room.txt (why)")
    p.write_text("no range rule here")
    with pytest.raises(ValueError):
        B.prompt_numbers(N.Numbers(), str(tmp_path), str(p), "car")
    for name in ("robot_system_prompt_v3.3.txt", "robot_system_prompt_v3.3-room.txt"):
        if os.path.exists(os.path.join(ROOT, "prompts", name)):
            m = B.prompt_numbers(N.Numbers(), ROOT, os.path.join("prompts", name), "x")
            assert m["x.prompt-range-m"] == ("3.0" if "room" in name else "2.0")


def test_the_final_error_comes_from_the_report_s_evidence_only_for_the_same_logs(batch):
    import hashlib
    ep = B.load_batch_episode(batch["root"], dict(batch["spec"], time_base="epoch"))
    sha = hashlib.sha256(open(os.path.join(ep.run_dir, "seed_1.jsonl"), "rb").read()).hexdigest()[:12]
    res = {"inputs": {"b": {"seed_logs_sha12": {"ep01-a1": sha}}},
           "sets": {"p": {"batch": {"prompt": {"file": "prompts/x.txt"}},
                          "episodes": [{"batch": "b", "episode": "ep01-a1",
                                        "final_error": {"vs_end_circle_m": 0.0912, "vs_sim_truth_m": None}}]}}}
    path = os.path.join(batch["root"], "result.json")
    with open(path, "w") as fh:
        json.dump(res, fh)
    spec = {"result": "result.json", "set": "p", "list": "episodes", "key": "vs_end_circle_m", "prompt": "prompts/x.txt"}
    n = B.evidence_final_error(N.Numbers(), batch["root"], ep, spec, "car")
    assert n["car.final-err-truth-cm"] == "9.1" and sha in n.source("car.final-err-truth-cm")
    with pytest.raises(ValueError):                                   # no such truth for this episode
        B.evidence_final_error(N.Numbers(), batch["root"], ep, dict(spec, key="vs_sim_truth_m"), "car")
    with pytest.raises(ValueError):                                   # the evidence names another prompt
        B.evidence_final_error(N.Numbers(), batch["root"], ep, dict(spec, prompt="prompts/y.txt"), "car")
    res["inputs"]["b"]["seed_logs_sha12"]["ep01-a1"] = "000000000000"  # the evidence is about other logs
    with open(path, "w") as fh:
        json.dump(res, fh)
    with pytest.raises(ValueError):
        B.evidence_final_error(N.Numbers(), batch["root"], ep, spec, "car")
