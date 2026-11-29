"""Short on-screen captions, generated from a step's logged observation, tool calls, report and move (no narration).

A caption is a chain of a few short phrases, joined by middle dots, that grows through the step as the logs say things
happened:

    observation      "No tag in view" | "Sees tag ID 5" | "Sees 3 tags"
    the tool calls   "full fix" | "position fix" | "maps tag ID 5" | "maps 2 new tags" | "matches 2 tags to its map"
                     (only what the calls made so far did; a call that answered with an error adds nothing; once the
                     report is written, its pose_source decides the fix phrase: "full fix", "position fix", "keeps
                     its odometry pose", or nothing)
    the report       "decides: turn left 30°" | "decides: drive 25 cm" | "decides DONE"
    the move         while the wheels turn, the caption is the move alone: "Turning left 30°" | "Driving 25 cm forward"

Every number in a caption is read from the logs (the tag IDs and counts from the observation and the calls, the angle
and the distance from the executed move's bm.move/1 command), never typed. Nothing comes from the model's hidden
reasoning: the logs do not hold it.

AI-assisted: Claude Opus 5.5 via Claude Code, 2026-11-29: wrote these captions.
"""


SEP = " \u00b7 "          # a middle dot: the fonts the video uses have no arrow glyph


def _n(k, one, many):
    return one if k == 1 else many % k


def move_phrase(move, present=True):
    """'Turning left 30°' (present) or 'turn left 30°' from an executed move's command; None without a command."""
    if not move:
        return None
    cmd = move.get("command") or {}
    act = str(move.get("action") or cmd.get("action") or "")
    ang = abs(float(cmd.get("angle_deg") or 0.0))
    dist = abs(float(cmd.get("distance_m") or 0.0))
    if ang > 0:
        side = "left" if "LEFT" in act else "right" if "RIGHT" in act else None
        if side is None:
            return None
        return ("Turning %s %d°" if present else "turn %s %d°") % (side, round(ang))
    if dist > 0:
        back = act.startswith("BACKWARD")
        if present:
            return "Driving %d cm %s" % (round(dist * 100), "back" if back else "forward")
        return "drive %d cm%s" % (round(dist * 100), " back" if back else "")
    return None


def observation_phrase(obs):
    dets = (obs or {}).get("detections") or []
    if not dets:
        return "No tag in view"
    if len(dets) == 1:
        return "Sees tag ID %s" % dets[0].get("id")
    return "Sees %d tags" % len(dets)


def _det_id(det, obs):
    for d in (obs or {}).get("detections") or []:
        if d.get("det") == det:
            return d.get("id")
    return None


REPORT_FIX = {"beacon_fix": "full fix", "position_fix": "position fix", "relocalised": "relocalised",
              "prior_kept": "keeps its odometry pose"}


def calls_phrases(calls, obs, pose_source=None):
    """Phrases for what the calls made so far did (matching, fix, mapping), each placed where its first call was
    made; pose_source (the written report's) replaces the fix phrase the tool answers suggest."""
    found = []                                   # (index of the first call, phrase)
    ok = [(i, c) for i, c in enumerate(calls) if c.ok]
    fixes = [(i, c) for i, c in ok if c.tool == "fix_pose" and isinstance(c.result, dict)]
    fix_at = fixes[0][0] if fixes else len(calls)
    if pose_source is not None:
        if pose_source in REPORT_FIX and (fixes or pose_source != "prior_kept"):
            found.append((fix_at, REPORT_FIX[pose_source]))
    elif any(c.result.get("full") for _i, c in fixes):
        found.append((fix_at, "full fix"))
    elif any(c.result.get("position") for _i, c in fixes):
        found.append((fix_at, "position fix"))
    mapped = [(i, c) for i, c in ok if c.tool == "map_point"]
    if len(mapped) == 1:
        tid = _det_id((mapped[0][1].args or {}).get("det"), obs)
        found.append((mapped[0][0], "maps tag ID %s" % tid if tid is not None else "maps a new tag"))
    elif mapped:
        found.append((mapped[0][0], "maps %d new tags" % len(mapped)))
    matched = [(i, c) for i, c in ok if c.tool == "gate_detection" and isinstance(c.result, dict)
               and any(x.get("in_gate") for x in c.result.get("candidates") or [])]
    if matched:
        found.append((matched[0][0], _n(len(matched), "matches a tag to its map", "matches %d tags to its map")))
    return [p for _i, p in sorted(found, key=lambda x: x[0])]


def decision_phrase(step):
    if step.decision == "DONE":
        return "decides DONE"
    p = move_phrase(step.move, present=False)
    if p:
        return "decides: " + p
    return "decides %s" % step.decision if step.decision else None


def caption(step, t, view_calls, report_shown, moving):
    """The caption at time t of a step (view_calls: the calls made by t)."""
    if moving and step.move and t >= step.move_t0:
        p = move_phrase(step.move, present=True)
        if p:
            return p
    src = (step.report or {}).get("pose_source", "odometry") if report_shown else None
    parts = [observation_phrase(step.observation)] + calls_phrases(view_calls, step.observation, src)
    if report_shown:
        d = decision_phrase(step)
        if d:
            parts.append(d)
    return SEP.join(parts)
