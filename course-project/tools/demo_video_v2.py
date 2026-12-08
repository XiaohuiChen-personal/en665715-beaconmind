#!/usr/bin/env python3
"""The narrated demo video for the Canvas assignment "Final Project Demo Recording" (read 2026-12-08).

The assignment asks for 3 to 5 minutes, narrated, showing: the project, its goal and the robot; the command given to
the agent in a readable terminal; the ReAct loop (Thought -> Action -> Observation) with the tool calls and results;
the real robot doing the task, terminal and robot together; human approval and safety behaviour; one failure and why;
waiting time edited out, and said so; no secrets. This tool builds data/video/BeaconMind-demo.mp4 from:

- the silent video that tools/demo_video.py renders from the logs (data/video/BeaconMind-demo-silent.mp4): its real-car
  part (the filmed episode, batch opus-real-01 ep01-a1, phone video beside the car's camera), cut once (steps 37-46);
- new segments drawn here from the logs of the same batch: the launch command and the mission text; step 28 of the
  filmed episode up close (the step message, every tool call and result, the report's note, the move), with the
  car's camera frame and the phone video of that moment; the safety stop of episode ep02-a1 (steps 42-45: the guard's
  flags, the agent's request for help, the halt and the operator's clearance);
- cards rendered with beaconmind.demo.cards; numbers from course-project/slides/numbers.json (generated from the
  evidence by tools/report_assets.py) and from the logs;
- a narration in a synthesized voice, said so on the title and disclosure cards: Google Cloud Text-to-Speech
  (Chirp 3 HD voice Charon; API key in ~/.config/google-tts/google-tts.env, never in the repository) by default,
  or macOS `say` (--tts say).

Usage (Mac, repository root; needs the git-ignored data/ folders and Pillow):
    python3 course-project/tools/demo_video_v2.py [--tts google|say] [--voice NAME] [--rate R]
Outputs in course-project/data/video/v2/ (segments, narration clips, timeline.json) and
course-project/data/video/BeaconMind-demo.mp4.

AI-assisted: Claude Opus 5.5 via Claude Code, 2026-12-08: wrote this tool and the narration script; added the Google
Cloud Text-to-Speech backend the same day.
"""
import argparse
import base64
import bisect
import hashlib
import json
import math
import os
import pathlib
import shutil
import subprocess
import sys
import urllib.request
import wave

ROOT = pathlib.Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "beaconmind" / "src"))

from PIL import Image, ImageDraw  # noqa: E402

from beaconmind.demo import cards as C  # noqa: E402
from beaconmind.demo import draw as D  # noqa: E402
from beaconmind.demo import ffmpeg as F  # noqa: E402
from beaconmind.demo import panels as P  # noqa: E402

FPS, W, H = 25, 1920, 1080
SR = 24000
VIDEO = ROOT / "data" / "video"
OUT = VIDEO / "v2"
SRC = VIDEO / "BeaconMind-demo-silent.mp4"
EDL = VIDEO / "edl.json"
B1 = ROOT / "data" / "batches" / "opus-real-01"
SESSION = ROOT / "data" / "real" / "20261128-235828-batch-opus-real-01"
FRAMES = SESSION / "frames_backend"
PHONE = SESSION / "phone" / "IMG_8465-proxy-1080x1920-25fps.mp4"
NUMBERS = ROOT / "slides" / "numbers.json"
CFG = ROOT / "configs" / "demo_video.json"
ENC = F.ENCODE

TERM_BG, TERM_FG = (18, 20, 24), (225, 228, 232)
C_OBS, C_ACT, C_RES, C_THINK, C_DIM, C_NO, C_OK = (120, 180, 255), (255, 196, 64), (120, 220, 140), (240, 240, 240), \
    (140, 148, 158), (255, 110, 110), (120, 220, 140)


# ---------------------------------------------------------------- data
def jsonl(path):
    with open(path, encoding="utf-8") as fh:
        return [json.loads(line) for line in fh if line.strip()]


def frames_index():
    out = []
    for f in os.listdir(FRAMES):
        if f.endswith(".jpg") and "_" in f:
            out.append((int(f.split("_")[1].split(".")[0]) / 1e9, f))
    return sorted(out)


def look_frame(frames, moves, step):
    """The last camera frame of the look that made step `step`'s observation: the frames grabbed at the end of the
    previous step's move (the batch reads the camera as a move ends)."""
    prev = [m for m in moves if m["step"] == step - 1]
    c = [m["t"] for m in prev if m["phase"] == "commanded"][0]
    r = [m["t"] for m in prev if m["phase"] == "result"][0]
    sel = [f for t, f in frames if c < t <= r + 0.5]
    if not sel:
        raise SystemExit("no camera frame for the look of step %d" % step)
    return FRAMES / sel[-1]


def frames_after(frames, t0):
    return [(t, FRAMES / f) for t, f in frames if t > t0]


def backend_step(episode, step):
    rows = jsonl(B1 / "episodes" / episode / "backend" / "steps.jsonl")
    return [r for r in rows if r.get("step") == step][0]


def dets_for(episode, step):
    """The fused detections of a step's look (backend), with the agent's ranges, for panels.camera_view."""
    b = backend_step(episode, step)
    rng = {d["id"]: d["range_m"] for d in b["sense"]["detections"]}
    out = []
    for d in b.get("detections_internal") or []:
        dd = dict(d)
        dd["range_m"] = rng.get(d["id"])
        out.append(dd)
    return out


def load():
    num = json.load(open(NUMBERS, encoding="utf-8"))
    edl = json.load(open(EDL, encoding="utf-8"))
    cfg = json.load(open(CFG, encoding="utf-8"))
    man = json.load(open(B1 / "manifest.json", encoding="utf-8"))
    rows1 = jsonl(B1 / "episodes" / "ep01-a1" / "seed_1.jsonl")
    moves1 = jsonl(B1 / "episodes" / "ep01-a1" / "seed_1.moves.jsonl")
    rows2 = jsonl(B1 / "episodes" / "ep02-a1" / "seed_2.jsonl")
    moves2 = jsonl(B1 / "episodes" / "ep02-a1" / "seed_2.moves.jsonl")
    cleared = jsonl(B1 / "HALT.LATCH.cleared.jsonl")
    return dict(num=num, edl=edl, cfg=cfg, man=man, rows1=rows1, moves1=moves1, rows2=rows2, moves2=moves2,
                cleared=cleared, frames=frames_index())


# ---------------------------------------------------------------- drawing helpers
def text_block(dr, x, y, lines, font, fill, width, gap=8):
    for line in lines:
        for w in D.wrap(dr, line, font, width):
            dr.text((x, y), w, font=font, fill=fill)
            y += font.size + gap
    return y


def header(img, text, sub=None):
    dr = ImageDraw.Draw(img)
    dr.rectangle([0, 0, W, 64], fill=D.HEADER_BG)
    dr.text((30, 16), text, font=D.sans(30, "bold"), fill=(255, 255, 255))
    if sub:
        f = D.sans(24)
        dr.text((W - 30 - D.text_w(dr, sub, f), 20), sub, font=f, fill=(190, 205, 230))


def terminal(size, title, lines, font_size=24):
    """A terminal-style panel: `lines` are (text, colour, indent) and wrap inside the panel."""
    w, h = size
    img = Image.new("RGB", size, TERM_BG)
    dr = ImageDraw.Draw(img)
    dr.rectangle([0, 0, w, 40], fill=(48, 52, 60))
    for i, c in enumerate(((255, 95, 86), (255, 189, 46), (39, 201, 63))):
        dr.ellipse([16 + 26 * i, 12, 32 + 26 * i, 28], fill=c)
    dr.text((110, 9), title, font=D.mono(20), fill=(200, 205, 212))
    f = D.mono(font_size)
    y = 58
    for text, colour, indent in lines:
        if text == "":
            y += font_size // 2
            continue
        x = 22 + indent * int(font_size * 0.62)
        for k, wline in enumerate(D.wrap(dr, text, f, w - x - 20)):
            dr.text((x, y), wline, font=f, fill=colour)
            y += font_size + 9
        if y > h - font_size:
            break
    return img


def phone_frame(t_phone, size, crop):
    """One frame of the phone proxy at t_phone, cropped (the car part's zoom) and fitted to size."""
    tmp = OUT / "tmp_phone.png"
    subprocess.run([FF, "-hide_banner", "-loglevel", "error", "-y", "-ss", "%.3f" % t_phone, "-i", str(PHONE),
                    "-frames:v", "1", str(tmp)], check=True)
    return fit_phone(Image.open(tmp).convert("RGB"), size, crop)


def fit_phone(im, size, crop):
    if crop:
        x0, y0, x1, y1 = crop
        im = im.crop((int(x0 * im.width), int(y0 * im.height), int(x1 * im.width), int(y1 * im.height)))
    return im.resize(size, Image.LANCZOS)


def label(img, xy, text, size=20):
    dr = ImageDraw.Draw(img)
    f = D.sans(size, "bold")
    w = D.text_w(dr, text, f)
    x, y = xy
    dr.rectangle([x, y, x + w + 16, y + size + 12], fill=(0, 0, 0))
    dr.text((x + 8, y + 5), text, font=f, fill=(255, 255, 255))


# ---------------------------------------------------------------- the new segments
def robot_card(d):
    img, dr = D.canvas((W, H), D.BG)
    photo = Image.open(ROOT / "evidence" / "M1" / "M1.T16" / "photos" / "car-from-rear.jpg").convert("RGB")
    photo = photo.resize((660, 880), Image.LANCZOS)
    img.paste(photo, (90, 120))
    dr.text((98, 1010), "The car (photo from evidence/M1/M1.T16)", font=D.sans(22), fill=D.MUTED)
    x, wtxt = 830, W - 830 - 90
    dr.text((x, 140), "THE ROBOT AND THE GOAL", font=D.sans(28, "bold"), fill=D.JHU_BLUE)
    y = text_block(dr, x, 190, ["A small car whose pose and map are kept by a language model"], D.sans(54, "bold"),
                   D.INK, wtxt, 10) + 26
    n = d["num"]
    bullets = [
        "Raspberry Pi Pico 2 W on micro-ROS over Wi-Fi: two geared motors with wheel encoders, a BNO055 IMU.",
        "An ESP32-CAM: the agent receives the AprilTags it detects (ID, range, bearing), never images.",
        "%s tags on the room's walls; %s IDs are used twice, so an ID alone does not identify a tag." % (
            n["room.tags"], n["room.dup"]),
        "Agent: Claude Opus 5.5 in a stateless ReAct loop with nine geometry tools; a validator checks every move.",
        "Goal: while the car explores the room, the model keeps the car's pose and tag map itself, closer to the "
        "truth than dead reckoning, and every move stays bounded and safe.",
    ]
    f = D.sans(34)
    for b in bullets:
        dr.ellipse([x, y + 14, x + 12, y + 26], fill=D.JHU_BLUE)
        y = text_block(dr, x + 30, y, [b], f, D.INK, wtxt - 30, 8) + 18
    return img


def command_images(d):
    p = d["man"]["params"]
    ip = p["initial_pose"]
    starts = ",".join(s["id"] for s in p["start_poses"])
    cmd = [
        ("$ bash course-project/tools/car_batch.sh opus-real-01 run \\", TERM_FG, 0),
        ("--policy %s --cap-usd %g \\" % (p["policy"], p["cap_usd"]), TERM_FG, 4),
        ("--world course-project/%s \\" % p["world_path"], TERM_FG, 4),
        ("--scenarios course-project/configs/arenas/real-room-scenarios.json \\", TERM_FG, 4),
        ("--scenario-ids %s --episodes %d \\" % (starts, p["episodes"]), TERM_FG, 4),
        ("--initial-pose %g,%g,%g --max-range %g --slip-sigma %g \\" % (
            ip["x_m"], ip["y_m"], ip["theta_deg"], p["max_range_m"], p["odometry_slip_sigma_per_m"]), TERM_FG, 4),
        ("--detector-noise course-project/configs/detector_noise.json --dv course-project/configs/dv-real.json",
         TERM_FG, 4),
    ]
    note = ("Reconstructed from the batch's manifest (data/batches/opus-real-01/manifest.json): the terminal text "
            "itself was not recorded. The batch tool then starts the recorder, finds the car from the tags and runs "
            "the episodes.")
    msg = [
        ("# every step, the harness sends the model one message:", C_DIM, 0),
        ('{"mission": "EXPLORE", "operator_request": null,', C_OBS, 0),
        (' "OBSERVATION": {odometry, tag detections, safety flags, ...},', C_OBS, 0),
        (' "PREVIOUS_REPORT": {its own last pose, map and memory}}', C_OBS, 0),
        ("", None, 0),
        ("# and its system prompt defines the mission in plain English:", C_DIM, 0),
        ('"EXPLORE: map the beacons; DONE per E1 or E5."', C_THINK, 0),
        ('"E1 ... scans_without_new >= 2 ... -> DONE"   (no new tags in two scans)', C_THINK, 0),
    ]
    imgs = []
    for k in (1, 2):
        img, dr = D.canvas((W, H), D.BG)
        dr.text((90, 70), "THE COMMAND AND THE TASK", font=D.sans(28, "bold"), fill=D.JHU_BLUE)
        dr.text((90, 112), "One command in the host's terminal; the task reaches the agent in plain English",
                font=D.sans(44, "bold"), fill=D.INK)
        t = terminal((W - 180, 400), "spark host · terminal", cmd, 26)
        img.paste(t, (90, 190))
        dr2 = ImageDraw.Draw(img)
        text_block(dr2, 92, 600, [note], D.sans(22), D.MUTED, W - 184, 6)
        if k == 2:
            t2 = terminal((W - 180, 330), "what the agent receives", msg, 26)
            img.paste(t2, (90, 690))
        else:
            dr2.text((92, 700), "Waiting time (the model thinking, about 17 s a step) is edited out of every "
                     "real-car clip that follows; the speed is always on screen.", font=D.sans(26), fill=D.INK)
        imgs.append(img)
    return imgs


def closeup_images(d, crop, clock):
    """Step 28 of the filmed episode, one beat per image (the last beat is animated by the caller)."""
    rows, moves = d["rows1"], d["moves1"]
    r = [x for x in rows if x["step"] == 28][0]
    calls = r["calls"]
    det = r["raw"]["detections"]
    odo = r["raw"]["odometry"]
    saf = r["raw"]["safety"]
    rep = r["report"]
    cmd_t = [m["t"] for m in moves if m["step"] == 28 and m["phase"] == "commanded"][0]
    res_t = [m["t"] for m in moves if m["step"] == 28 and m["phase"] == "result"][0]
    by = {}
    for c in calls:
        by.setdefault(c["tool"], []).append(c)
    co = by["compose_odometry"][0]["result"]
    g = by["gate_detection"]
    fp = by["fix_pose"][0]
    ub = by["update_beacon"][0]
    es = by["exploration_summary"][0]["result"]
    mv = by["move"][0]

    def dist(c):
        return c["result"]["candidates"][0]["point_distance_m"] * 100

    obs = [("OBSERVATION   step %d message (the agent's only input with its last report)" % r["step"], C_OBS, 0)]
    for x in det:
        obs.append(("tag %d: %.2f m, bearing %+.1f deg" % (x["id"], x["range_m"], x["bearing_deg"]), C_OBS, 2))
    obs.append(("odometry since the last step: turned %+.1f deg" % odo["dtheta_deg"], C_OBS, 2))
    obs.append(("safety flags: forward %s, backward %s, turn %s" % (
        "ok" if saf["forward_allowed"] else "NO", "ok" if saf["backward_allowed"] else "NO",
        "ok" if saf["turn_allowed"] else "NO"), C_OBS, 2))
    act1 = [("", None, 0),
            ("ACTION  compose_odometry(last pose, %+.1f deg)" % odo["dtheta_deg"], C_ACT, 0),
            ("-> pose (%.2f, %.2f), heading %.1f deg" % (co["x_m"], co["y_m"], co["theta_deg"]), C_RES, 2)]
    for c in g:
        cand = c["args"]["candidates"][0]
        did = det[c["args"]["det"]]["id"]
        act1.append(("ACTION  gate_detection(tag %d -> %s)" % (did, cand), C_ACT, 0))
        act1.append(("-> in gate: %.1f cm from the mapped point" % dist(c), C_RES, 2))
    pos = fp["result"]["position"]
    act2 = [("ACTION  fix_pose(%s)" % ", ".join(m["beacon"] for m in fp["args"]["matches"]), C_ACT, 0),
            ("-> position fix: moved %.1f cm; heading kept" % (pos["delta_m"] * 100), C_RES, 2),
            ("ACTION  update_beacon(tag %d -> %s)" % (det[ub["args"]["det"]]["id"], ub["args"]["beacon"]), C_ACT, 0),
            ("-> %d views, %.2f m apart: %s confirmed" % (ub["result"]["n_obs"], ub["result"]["baseline_m"],
                                                         ub["args"]["beacon"]), C_RES, 2),
            ("ACTION  exploration_summary(pose)", C_ACT, 0),
            ("-> %s: the scan in progress goes on" % ("new place" if es.get("new_place") else "no new place"),
             C_RES, 2)]
    note = rep["note"]
    think = [("", None, 0), ("THOUGHT   the note in its report", C_THINK, 0), ('"%s"' % note, C_THINK, 2)]
    move = [("", None, 0), ("ACTION  move(%s)" % mv["args"]["action"], C_ACT, 0),
            ("-> validator: allowed    car: %s in %.1f s" % (mv["result"]["result"], res_t - cmd_t), C_RES, 2)]
    beats = [obs, obs + act1, obs + act1 + act2, obs + act1 + act2 + think, obs + act1 + act2 + think + move]

    cam = P.camera_view((560, 420), str(look_frame(d["frames"], moves, 28)), dets_for("ep01-a1", 28),
                        _camera(), label="car camera: the look of step 28", sub="what the detector used")
    off, rate = clock
    t_obs = (cmd_t - 0.8 - off) / rate
    ph = phone_frame(t_obs, (405, 720), crop)
    imgs = []
    for lines in beats:
        img, dr = D.canvas((W, H), D.BG)
        header(img, "REAL CAR · Claude Opus 5.5 · episode S1, step 28 of %d · one step up close" % len(rows),
               "slowed down: this step took %.0f s of model time" % r["seconds"])
        img.paste(ph, (30, 90))
        label(img, (40, 100), "phone video, 1.75x, no sound")
        img.paste(cam, (455, 90))
        dr = ImageDraw.Draw(img)
        dr.text((458, 525), "The camera on the car", font=D.sans(26, "bold"), fill=D.INK)
        text_block(dr, 458, 562, ["Amber outlines: the tags the detector reported, with their range. The agent never "
                                  "sees this image, only the numbers in the message on the right."],
                   D.sans(22), D.MUTED, 540, 6)
        t = terminal((870, 960), "agent trace · step %d" % r["step"], lines, 22)
        img.paste(t, (1025, 90))
        imgs.append(img)
    return imgs, (cmd_t, res_t), ph


def _camera():
    from beaconmind.camera_model import load_camera
    return load_camera(str(ROOT / "configs" / "camera.json"))


def safety_images(d):
    rows, moves = d["rows2"], d["moves2"]
    R = {r["step"]: r for r in rows}
    cleared = d["cleared"][-1]
    halt_t = cleared["latch"]["t"][11:16]
    clear_t = cleared["t"][11:16]

    def flags(s):
        f = R[s]["raw"]["safety"]
        return "forward %s · backward %s · turn %s" % ("ok" if f["forward_allowed"] else "NO",
                                                     "ok" if f["backward_allowed"] else "NO",
                                                     "ok" if f["turn_allowed"] else "NO")
    last = max(R)
    msg44 = R[44]["report"]["message"]
    note43 = R[43]["report"]["note"]
    end = rows[-1]["episode_end"]
    b1 = [("step 42   flags: %s" % flags(42), C_OBS, 0),
          ("ACTION  move(%s) -> %s" % (R[42]["decision"], (R[42].get("executed_move") or {}).get("result")), C_ACT, 2)]
    b2 = b1 + [("", None, 0), ("step 43   flags: %s" % flags(43), C_NO, 0),
               ("decision NONE: no move was sent", C_ACT, 2),
               ('"%s"' % note43.split("; ", 1)[-1], C_THINK, 2)]
    b3 = b2 + [("", None, 0), ("step 44   flags: %s" % flags(44), C_NO, 0),
               ("decision ASK, message to the operator:", C_ACT, 2), ('"%s"' % msg44, C_THINK, 2),
               ("step %d   decision ASK again (nobody at the car)" % last, C_ACT, 0)]
    b4 = b3 + [("", None, 0),
               ("harness   %s" % end["detail"].split(" (")[0].replace("no_progress: ", "no progress: "), C_DIM, 0),
               ("guard     refused the turn that measures the end pose: HALT, latch set (%s UTC)" % halt_t, C_NO, 0),
               ("operator  looked at the car, cleared the halt by name (%s UTC)" % clear_t, C_OK, 0)]
    cam_frames = [look_frame(d["frames"], moves, 42), look_frame(d["frames"], moves, 43)]
    later = frames_after(d["frames"], [m["t"] for m in moves if m["step"] == 42 and m["phase"] == "result"][0])
    cam_frames += [later[4][1], later[-1][1]]
    dets = [dets_for("ep02-a1", 42), dets_for("ep02-a1", 43), (), ()]
    subs = ["the look of step 42", "the look of step 43", "a look at step 44", "the last look before the halt"]
    imgs = []
    for k, lines in enumerate((b1, b2, b3, b4)):
        img, dr = D.canvas((W, H), D.BG)
        header(img, "REAL CAR · first batch, episode S2 · steps 42 to %d · safety: the guard and a request for help"
               % last, "no move is ever forced")
        cam = P.camera_view((960, 720), str(cam_frames[k]), dets[k], _camera(), label="car camera",
                            sub=subs[k])
        img.paste(cam, (30, 90))
        dr = ImageDraw.Draw(img)
        text_block(dr, 34, 830, ["The guard below the model checks every move against the room's walls, allowing "
                                 "for the pose's uncertainty, and sends the result as safety flags. The validator "
                                 "would refuse any move the flags forbid; here the agent never asked for one."],
                   D.sans(24), D.MUTED, 950, 6)
        t = terminal((870, 960), "agent trace · episode S2", lines, 22)
        img.paste(t, (1020, 90))
        imgs.append(img)
    return imgs


def slate(text, sub):
    img, dr = D.canvas((W, H), (16, 18, 22))
    f = D.sans(56, "bold")
    dr.text(((W - D.text_w(dr, text, f)) / 2, 470), text, font=f, fill=(255, 255, 255))
    fs = D.sans(30)
    dr.text(((W - D.text_w(dr, sub, fs)) / 2, 560), sub, font=fs, fill=(190, 198, 208))
    return img


def cards(d, voice_label):
    n = d["num"]
    title = {"style": "title", "kicker": "EN.665.715 Embodied Agentic AI for Robotic Control · course project demo",
             "title": "BeaconMind", "subtitle": "A language model keeps its own pose and beacon map on a small robot car",
             "lines": ["Xiaohui Chen", "Real car: the night of 28 November 2026"],
             "footer": "Narrated with a synthesized voice (%s). Every caption and number on screen is generated from the "
                       "project's logs by code; waiting time is edited out and the speed is shown." % voice_label}
    failure = {"style": "text", "kicker": "One failure, explained", "title": "Episode S2 ended beside a wall, "
               "without DONE", "font": 31, "lines": [
                   "What: %s m from the wall the guard flagged every move unsafe (forward, backward and turning). The "
                   "agent asked for help twice; nobody answered, so the episode ended without DONE and without an "
                   "end-pose measurement." % n["closedloop.prompt20.s2.wall-m"],
                   "Why: the guard keeps each move's swept area inside the driving area, allowing for the pose's "
                   "uncertainty. When even a turn is refused, the prompt's rule is to end the leg and ask, which needs "
                   "a person; the batch ran unattended.",
                   "!The same batch also had a launch error: it ran the study prompt, which ignores tags beyond 2.0 m "
                   "(%s of %s detections on the car)." % (n["closedloop.prompt20.band2-3-rejected"],
                                                          n["closedloop.prompt20.detections"]),
                   "What changed: all three starts were run again with the room prompt (tags to 3.0 m); that S2 ended "
                   "with DONE. One episode each, on different paths, so the cause is not separated."]}
    results = {"style": "text", "kicker": "Results", "title": "What the closed loop on the real car achieved",
               "font": 30, "table": [
                   ["", "Outcome"],
                   ["Filmed run (first batch, S1)", "%s after %s steps, %s from the measured end pose (rehearsal in "
                    "simulation: %s cm)" % (n["closedloop.prompt20.s1.outcome"], n["closedloop.prompt20.s1.steps"],
                                           n["closedloop.prompt20.s1.end-error"],
                                           n["closedloop.prompt20.rehearsal.s1.sim-error-cm"])],
                   ["Rerun, room prompt, S1", "%s after %s steps, %s" % (
                       n["closedloop.prompt30.s1.outcome"], n["closedloop.prompt30.s1.steps"],
                       n["closedloop.prompt30.s1.end-error"])],
                   ["Rerun, room prompt, S2", "%s after %s steps, %s" % (
                       n["closedloop.prompt30.s2.outcome"], n["closedloop.prompt30.s2.steps"],
                       n["closedloop.prompt30.s2.end-error"])],
                   ["Rerun, room prompt, S4", "still exploring, %s after %s steps" % (
                       n["closedloop.prompt30.s4.outcome"], n["closedloop.prompt30.s4.steps"])],
                   ["Rerun, every decision", "the coded procedure's at %s of %s steps; %s move calls refused" % (
                       n["closedloop.prompt30.decision-agree"], n["closedloop.prompt30.decision-compared"],
                       n["closedloop.prompt30.refused"])]],
               "lines": ["!A few episodes: a demonstration, not a statistical result. The report has the "
                         "pre-registered study."]}
    disclosure = {"style": "text", "kicker": "Generative-AI disclosure", "title": "Who did what", "font": 32,
                  "lines": [
                      "The robot's decisions: Claude Opus 5.5 (claude-opus-5-5) through the Anthropic API, live "
                      "during the runs.",
                      "This video: the rendering code, captions, cards, this edit and the narration script by Claude "
                      "Opus 5.5 via Claude Code (2026-11-24 to 2026-12-08), generated from the logs.",
                      "!The narration is a synthesized voice (%s), not the author's." % voice_label,
                      "Privacy: a person in six camera looks is blurred; no keys, passwords or network names are "
                      "shown.",
                      "Xiaohui Chen directed the project and is accountable for it."]}
    return {k: C.render_card(v) for k, v in (("title", title), ("failure", failure), ("results", results),
                                             ("disclosure", disclosure))}


# ---------------------------------------------------------------- narration
NARRATION = {
    "title": ["BeaconMind asks whether a large language model can keep a small robot's position and map by itself. "
              "This demo shows the real car, the agent's reasoning, a safety stop, and one failure. "
              "The narration voice is synthesized."],
    "robot": ["The robot is a small two-wheeled car. A Raspberry Pi Pico 2 W drives the motors and reads the wheel "
              "encoders and an IMU, and a camera reports the AprilTags on the room's walls. The goal: while the car "
              "explores, Claude Opus 5.5 keeps the car's pose and tag map itself, better than dead reckoning, and "
              "every move stays safe."],
    "command": ["A run starts with one command typed in the host's terminal. It launches three episodes on the real "
                "car, with Claude Opus 5.5 as the policy and a spending cap.",
                "Every step message gives the agent its mission, EXPLORE, which its prompt defines in plain English: "
                "map the beacons, then stop with DONE. No free-text command was typed in these runs; that is a "
                "limitation of this demo."],
    "car": [(0.4, "Here is that run on the real car. On the left, the phone video; in the middle, the car's own "
                  "camera frames that the detector used; on the right, the map and the agent's step."),
            (14.0, "Waiting for the model, about seventeen seconds a step, is edited out: it plays twenty-one times "
                   "faster. The wheels always play in real time."),
            (31.0, "The agent first scans by turning in place, then drives toward the direction its exploration tool "
                   "scores highest, twenty-five centimetres at a time."),
            (52.0, "When two mapped tags are in view, it fixes its whole pose from them; with one, only its "
                   "position."),
            (63.0, "Every move was chosen by the model and checked by a validator before the wheels turned.")],
    "slate": ["Steps 37 to 46 are cut here."],
    "car_end": [(0.4, "After fifty-five steps, the agent decided the room was explored, and reported DONE.")],
    "closeup": ["Now one step up close: step 28. The camera sees tags 23 and 8, and the wheels report a 30 degree "
                "turn. That message and its own last report are all the agent knows.",
                "Action: compose odometry predicts the new pose. Then gate detection checks each tag against the "
                "map: both are within a few centimetres of where the map expects them.",
                "Fix pose corrects the position by one and a half centimetres, using tag 8, and update beacon "
                "confirms tag 23.",
                "The agent's reasoning, from its report: one confirmed beacon can fix the position, but not the "
                "heading, so the heading still comes from odometry.",
                "Then the action on the robot: turn left 30 degrees. The validator allows it, and the car turns."],
    "safety": ["Safety, from the same batch's second episode. A guard below the model turns the walls and the pose "
               "uncertainty into safety flags. At step 42 only turning is allowed, so the agent turns.",
               "At step 43 every move is blocked. The agent does not force one; it ends its leg without moving.",
               "At steps 44 and 45 it asks the operator: should I wait for you to clear me, or stop?",
               "Nobody was at the car, so the harness ended the episode. The guard then refused the turn that "
               "measures the end pose and latched the car; nothing moved until a person had looked at it and "
               "cleared the halt by name."],
    "failure": ["Why did this episode fail? Thirty-seven centimetres from the wall, the guard flagged every move as "
                "unsafe, and the prompt's rule for that case is to ask, which needs a person; the batch ran "
                "unattended. It also ran with a launch error, the study prompt's two-metre tag limit. All three "
                "starts were then run again with the room prompt."],
    "results": ["In that rerun, two of three explorations ended with DONE, 7.2 and 4.3 centimetres from the pose the "
                "tags measured afterwards; the third was still exploring at the one-hour limit. The filmed run ended "
                "9.1 centimetres off. A few episodes make a demonstration, not a statistical result."],
    "disclosure": ["Every caption and number on screen comes from the logs. The script and the edit were made with "
                   "Claude Opus 5.5 under the author's direction, and this voice is synthesized by Google Cloud."],
}


def tts_say(text, path, voice, rate):
    subprocess.run(["say", "-v", voice, "-r", str(rate), "--file-format=WAVE", "--data-format=LEI16@%d" % SR,
                    "-o", str(path), text], check=True)


GOOGLE_GAIN_DB = -3.0   # headroom: at 0 dB a few loud syllables reached full scale (checked 2026-12-08)
GOOGLE_KEY_FILES = [pathlib.Path(os.path.expanduser("~/.config/google-tts/google-tts.env")),   # the global one
                    pathlib.Path(os.path.expanduser("~/.config/beaconmind/google-tts.env"))]


def google_key():
    """The API key, from $GOOGLE_TTS_API_KEY or the first key file that exists (never in the repository; the global
    google-tts-narration skill uses the same files); it goes in the x-goog-api-key header, never in a URL or a log."""
    k = os.environ.get("GOOGLE_TTS_API_KEY")
    for f in GOOGLE_KEY_FILES:
        if k:
            break
        if f.exists():
            for line in f.read_text().splitlines():
                if line.startswith("GOOGLE_TTS_API_KEY="):
                    k = line.split("=", 1)[1].strip()
    if not k:
        raise SystemExit("no Google TTS key: set GOOGLE_TTS_API_KEY or write %s" % GOOGLE_KEY_FILES[0])
    return k


def tts_google(text, path, voice, rate):
    """Google Cloud Text-to-Speech (v1 text:synthesize), LINEAR16 at SR Hz; the response is a WAV file."""
    lang = "-".join(voice.split("-")[:2])
    body = {"input": {"text": text}, "voice": {"languageCode": lang, "name": voice},
            "audioConfig": {"audioEncoding": "LINEAR16", "sampleRateHertz": SR, "volumeGainDb": GOOGLE_GAIN_DB}}
    if rate and abs(rate - 1.0) > 1e-6:
        body["audioConfig"]["speakingRate"] = rate
    req = urllib.request.Request("https://texttospeech.googleapis.com/v1/text:synthesize",
                                 data=json.dumps(body).encode(), method="POST",
                                 headers={"Content-Type": "application/json", "x-goog-api-key": google_key()})
    try:
        with urllib.request.urlopen(req, timeout=120) as r:
            audio = base64.b64decode(json.load(r)["audioContent"])
    except urllib.error.HTTPError as e:
        raise SystemExit("Google TTS: HTTP %d %s" % (e.code, e.read().decode()[:300]))
    path.write_bytes(audio)


def _wav_ok(path):
    try:
        with wave.open(str(path)) as w:
            return w.getnframes() > 0 and os.path.getsize(path) >= 44 + w.getnframes() * w.getsampwidth()
    except (OSError, EOFError, wave.Error):
        return False


def tts(text, path, backend, voice, rate):
    """Synthesize text to a mono 16-bit WAV at SR Hz; Google clips are cached by text, voice and rate (no second
    request for an unchanged line). Returns the duration in seconds."""
    if backend == "google":
        h = hashlib.sha256(json.dumps([text, voice, rate, GOOGLE_GAIN_DB]).encode()).hexdigest()[:16]
        cache = OUT / "tts_cache" / ("%s.wav" % h)
        if not _wav_ok(cache):          # missing, or cut short (a full disk stopped a write on 2026-12-08)
            cache.parent.mkdir(parents=True, exist_ok=True)
            tts_google(text, cache, voice, rate)
        shutil.copyfile(cache, path)
    else:
        tts_say(text, path, voice, rate)
    with wave.open(str(path)) as w:
        if w.getframerate() != SR or w.getnchannels() != 1 or w.getsampwidth() != 2:
            raise SystemExit("%s: expected mono 16-bit %d Hz" % (path, SR))
        return w.getnframes() / w.getframerate()


# ---------------------------------------------------------------- encoding
def enc_still(img, n_frames, out):
    png = out.with_suffix(".png")
    img.save(png)
    subprocess.run([FF, "-hide_banner", "-loglevel", "error", "-y", "-loop", "1", "-framerate", str(FPS), "-i",
                    str(png), "-frames:v", str(n_frames)] + ENC + ["-r", str(FPS), str(out)], check=True)


def enc_cut(a, b, n_frames, out):
    """Frames [a, b) of the silent video, the last one held to n_frames if needed."""
    pad = max(0, n_frames - int(round((b - a) * FPS)))
    vf = "tpad=stop_mode=clone:stop=%d" % pad if pad else "null"
    subprocess.run([FF, "-hide_banner", "-loglevel", "error", "-y", "-ss", "%.3f" % a, "-i", str(SRC), "-t",
                    "%.3f" % (b - a), "-vf", vf, "-frames:v", str(n_frames), "-an"] + ENC + ["-r", str(FPS),
                                                                                           str(out)], check=True)


def enc_frames(imgs, n_frames, out):
    d = out.with_suffix("")
    shutil.rmtree(d, ignore_errors=True)
    d.mkdir(parents=True)
    for i, im in enumerate(imgs):
        im.save(d / ("%05d.png" % i))
    pad = max(0, n_frames - len(imgs))
    vf = "tpad=stop_mode=clone:stop=%d" % pad if pad else "null"
    subprocess.run([FF, "-hide_banner", "-loglevel", "error", "-y", "-framerate", str(FPS), "-i",
                    str(d / "%05d.png"), "-vf", vf, "-frames:v", str(n_frames)] + ENC + ["-r", str(FPS), str(out)],
                   check=True)


def car_cut_points(d):
    """Output times (s) in the silent video where the car part starts, where steps 37 and 47 begin, and its end."""
    edl = d["edl"]
    car = [s for s in edl["sequence"] if s["id"] == "car"][0]
    t = car["start_s"] + float(d["cfg"]["car"]["card_s"])
    m = []
    for p in edl["car"]["pieces"]:
        dur = p["hold_s"] or (p["w1"] - p["w0"]) / p["speed"]
        m.append((t, t + dur, p["w0"], p["w1"], p["label"]))
        t += dur
    cmd = {x["step"]: x["t"] for x in d["moves1"] if x["phase"] == "commanded"}

    def out_time(epoch):
        for a, b, w0, w1, _ in m:
            if w0 <= epoch <= w1:
                return a + (epoch - w0) / (w1 - w0) * (b - a)
        raise SystemExit("epoch %.3f is outside the car part" % epoch)
    cut_a = out_time(cmd[37]) - 0.6
    cut_b = out_time(cmd[47]) - 0.6
    return car["start_s"], cut_a, cut_b, car["start_s"] + car["dur_s"], cmd[47] - cmd[37]


# ---------------------------------------------------------------- build
def main():
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--tts", choices=("google", "say"), default="google",
                    help="google: Google Cloud Text-to-Speech (key in ~/.config/beaconmind/google-tts.env); "
                         "say: macOS say")
    ap.add_argument("--voice", default=None, help="default en-US-Chirp3-HD-Charon (google) or Samantha (say)")
    ap.add_argument("--rate", type=float, default=None, help="speaking rate: google 1.0 = normal; say words/min")
    a = ap.parse_args()
    if a.voice is None:
        a.voice = "en-US-Chirp3-HD-Charon" if a.tts == "google" else "Samantha"
    if a.rate is None:
        a.rate = 1.0 if a.tts == "google" else 182
    voice_label = ("Google Cloud Text-to-Speech, Chirp 3 HD voice %s" % a.voice.split("-")[-1]) if a.tts == "google" \
        else "macOS text to speech, voice %s" % a.voice
    global FF
    FF = F.find_ffmpeg()
    if not FF:
        raise SystemExit("no ffmpeg (pip install imageio-ffmpeg)")
    OUT.mkdir(parents=True, exist_ok=True)
    d = load()
    crop = d["cfg"]["car"]["inputs"]["phone_crop"]
    cs = d["edl"]["car"]["clock_sync"]
    clock = (cs["offset"], cs["rate"])

    # narration clips
    clips = {}
    for key, items in NARRATION.items():
        out = []
        for i, it in enumerate(items):
            off, text = it if isinstance(it, tuple) else (None, it)
            p = OUT / ("narr_%s_%d.wav" % (key, i))
            out.append((off, text, p, tts(text, p, a.tts, a.voice, a.rate)))
        clips[key] = out
        print("narration %-10s %s" % (key, ", ".join("%.1f s" % c[3] for c in out)))

    seg = []          # (name, mp4, n_frames, [(t_in_segment, wav)])
    lead, gap = 0.35, 0.55

    def still_seq(name, imgs, key):
        """One image per narration clip, each its own segment, held for its clip plus a gap."""
        assert len(imgs) == len(clips[key]), name
        for k, (img, c) in enumerate(zip(imgs, clips[key])):
            at = lead if k == 0 else 0.0
            n = int(math.ceil((at + c[3] + gap) * FPS))
            mp4 = OUT / ("%s_%d.mp4" % (name, k))
            enc_still(img, n, mp4)
            seg.append(("%s_%d" % (name, k), mp4, n, [(at, c[2])]))

    def cut(name, a0, b0, key, tail=0.5):
        audio, t_end = [], 0.0
        for off, text, p, dur in clips[key]:
            start = max(off, t_end + 0.3)
            audio.append((start, p))
            t_end = start + dur
        n = int(math.ceil(max(b0 - a0, t_end + tail) * FPS))
        mp4 = OUT / ("%s.mp4" % name)
        enc_cut(a0, b0, n, mp4)
        seg.append((name, mp4, n, audio))

    cd = cards(d, voice_label)
    still_seq("title", [cd["title"]], "title")
    still_seq("robot", [robot_card(d)], "robot")
    still_seq("command", command_images(d), "command")
    car0, cut_a, cut_b, car1, skipped_s = car_cut_points(d)
    print("car part %.2f-%.2f, cut %.2f-%.2f (%.0f s of the real run)" % (car0, car1, cut_a, cut_b, skipped_s))
    cut("car", car0, cut_a, "car")
    still_seq("slate", [slate("Cut: steps 37 to 46", "%.1f minutes of the real run are left out here" % (
        skipped_s / 60.0))], "slate")
    cut("car_end", cut_b, car1, "car_end")

    imgs, (cmd_t, res_t), ph0 = closeup_images(d, crop, clock)
    # the close-up: four still beats, then the move beat with the phone video of the turn in real time
    key = "closeup"
    t = 0.0
    for k, img in enumerate(imgs):
        c = clips[key][k]
        dur = (lead if k == 0 else 0.0) + c[3] + gap
        n = int(math.ceil(dur * FPS))
        mp4 = OUT / ("closeup_%d.mp4" % k)
        if k < len(imgs) - 1:
            enc_still(img, n, mp4)
        else:
            off, rate = clock
            t0 = (cmd_t - 0.4 - off) / rate
            n_clip = int(math.ceil((res_t - cmd_t + 0.8) * FPS))
            tmpd = OUT / "phone_turn"
            shutil.rmtree(tmpd, ignore_errors=True)
            tmpd.mkdir()
            subprocess.run([FF, "-hide_banner", "-loglevel", "error", "-y", "-ss", "%.3f" % t0, "-i", str(PHONE),
                            "-frames:v", str(n_clip), str(tmpd / "%04d.png")], check=True)
            frames = []
            for f in sorted(os.listdir(tmpd)):
                im = img.copy()
                im.paste(fit_phone(Image.open(tmpd / f).convert("RGB"), (405, 720), crop), (30, 90))
                label(im, (40, 100), "phone video, 1.75x · real time")
                frames.append(im)
            n = max(n, len(frames))
            enc_frames(frames, n, mp4)
        seg.append(("closeup_%d" % k, mp4, n, [((lead if k == 0 else 0.0), c[2])]))
    still_seq("safety", safety_images(d), "safety")
    still_seq("failure", [cd["failure"]], "failure")
    still_seq("results", [cd["results"]], "results")
    still_seq("disclosure", [cd["disclosure"]], "disclosure")

    # assemble
    total_frames = sum(s[2] for s in seg)
    total_s = total_frames / FPS
    timeline, t = [], 0.0
    pcm = bytearray(int(math.ceil(total_s * SR)) * 2)
    for name, mp4, n, audio in seg:
        for off, wav in audio:
            with wave.open(str(wav)) as w:
                data = w.readframes(w.getnframes())
            i = int(round((t + off) * SR)) * 2
            pcm[i:i + len(data)] = data[:max(0, len(pcm) - i)]
            timeline.append({"segment": name, "audio_at_s": round(t + off, 2), "wav": wav.name})
        timeline.append({"segment": name, "start_s": round(t, 2), "frames": n})
        t += n / FPS
    # peak-normalize the whole narration to -1 dBFS (one gain for every clip, so their relative levels stay)
    import array
    samples = array.array("h", bytes(pcm))
    peak = max(1, max(abs(x) for x in samples))
    gain = min(4.0, 0.891 * 32767 / peak)
    samples = array.array("h", (int(round(x * gain)) for x in samples))
    pcm = bytearray(samples.tobytes())
    print("narration gain %.2f (%.1f dB), peak %d -> %d" % (gain, 20 * math.log10(gain), peak, int(peak * gain)))
    wav_all = OUT / "narration.wav"
    with wave.open(str(wav_all), "wb") as w:
        w.setnchannels(1)
        w.setsampwidth(2)
        w.setframerate(SR)
        w.writeframes(bytes(pcm))
    lst = OUT / "concat.txt"
    lst.write_text(F.concat_list_text([s[1] for s in seg]))
    video = OUT / "video.mp4"
    subprocess.run(F.concat_cmd(FF, str(lst), str(video)), check=True)
    final = VIDEO / "BeaconMind-demo.mp4"
    # the narration track is already exactly the video's length, so no apad (apad with -shortest hung ffmpeg 7.1)
    subprocess.run([FF, "-hide_banner", "-loglevel", "error", "-y", "-i", str(video), "-i", str(wav_all),
                    "-map", "0:v", "-map", "1:a", "-c:v", "copy", "-c:a", "aac", "-b:a", "160k",
                    "-movflags", "+faststart", str(final)], check=True)
    (OUT / "timeline.json").write_text(json.dumps({"total_s": total_s, "total_frames": total_frames,
                                                   "tts": a.tts, "voice": a.voice, "rate": a.rate,
                                                   "timeline": timeline},
                                                  indent=1))
    print("wrote %s: %.1f s (%d:%04.1f), %d frames" % (final, total_s, total_s // 60, total_s % 60, total_frames))
    if not 180 <= total_s <= 300:
        raise SystemExit("length %.1f s is outside 3 to 5 minutes" % total_s)
    return 0


FF = None

if __name__ == "__main__":
    sys.exit(main())
