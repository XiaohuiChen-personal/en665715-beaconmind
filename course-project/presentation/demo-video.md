# Demo video: how it is made (notes)

The demo recording is one of the four deliverables due at the presentation on 2026-12-01 (`plan/README.md` §3.6).
It is rendered by code from the experiment harness's logs, not from ROSA (cut 4 of §3.6; Xiaohui, 2026-11-24: "build
the demo video from the harness logs shall be enough as long as the video could be shown the robot running in
simulator. For the real run, I will record one run."). Since 2026-11-29 it pairs one episode in both worlds (rule R1):
the simulation part is the dry-run rehearsal of car batch `opus-real-01` (episode `ep01-a1`, the kinematic simulator,
same room, start S1 and agent), the car part the filmed real episode itself (Claude Opus 5.5 on the real car, the
phone video beside the car's own camera). The video is **silent**: Xiaohui narrates live, and short captions generated
from the logged tool calls carry the story on screen. Videos and frames are git-ignored: they live in
`course-project/data/video/`.

## One command

```bash
python3 course-project/tools/demo_video.py all        # Mac (Pillow + the ffmpeg in the imageio-ffmpeg wheel)
```

It checks both episodes' logs against their batch manifest and spend (`check`), writes the numbers manifest, renders
the simulation part, the car part (when its inputs are configured), the cards, joins them without re-encoding, writes
the timed speaker notes and exports stills and a contact sheet. The parts on their own: `plan`, `numbers`, `check`,
`sim`, `car`, `cards`, `assemble`, `narration`, `stills`, `contact`, and `car-test` (the car layout on stand-in
data).

| File | What |
| --- | --- |
| `configs/demo_video.json` | durations, targets, the run folders, the car's inputs (`car.inputs`, null until real footage exists), `narration_audio` |
| `presentation/demo-cards.json` | card texts with `{{key}}` numbers |
| `presentation/demo-voiceover.template.md` | narration blocks tied to cues |
| `presentation/demo-voiceover.md` | generated narration script with start and end times and word budgets |
| `beaconmind/src/beaconmind/demo/` | the code: `timeline` (pure time-lapse logic), `episode` (log reader), `batch` (a car batch's episode: manifest, spend window, wheel motion from the move logs, the dry run's simulator pose), `captions`, `numbers`, `topdown`, `simcam`, `panels`, `cards`, `ffmpeg`, `sim_part`, `car_part`, `narration`, `video_cli` |
| `data/video/` (git-ignored) | `parts/*.mp4`, `cards/*.png`, `edl.json`, `cues.csv`, `numbers.txt`, `BeaconMind-demo-silent.mp4` (the deliverable), `stills/`, `contact-sheet.jpg`, `car-test/` |

## Rules the code keeps

- **No number is typed.** On-screen and spoken numbers come from `tools/report_assets.py` (the same strings as the
  report and slides) or from the episode's log folder; `demo_video.py numbers` lists every one with its source.
  `demo_video.py check` recomputes steps, moves, refusals, tags mapped, map entries, total time and cost from the
  step rows and compares them with the harness's summary; `all` stops on any difference.
- **The robot is seen running.** The simulator moves the car instantly, so each logged move is drawn at the speed
  limits its command carries (0.15 m/s, 45°/s): the car, drawn to scale with its wheels, turns and drives smoothly
  between the logged poses, in the room view, in a close-up that follows it, and in a simulated camera view.
- **Speed is always on screen.** The header shows two speeds, thinking and driving, the playing one filled, or
  "paused". The simulated part fits the smallest whole thinking factor into its target; driving plays at ×2, one step
  at ×2 with a pause on its report. The car part plays motion in real time when it fits (else ×2, never faster) and
  speeds up the waits. Every move covers at least 7 output frames. The clock is the harness's own: it stands still
  while a drawn move plays.
- **Never worse than the last good render.** Parts and the final video are written under temporary names and replace
  the previous files only when complete and checked. `sim.motion: glide` re-renders the earlier style (commit
  `6a9c848`: one time-lapse factor, each move a 0.3 s glide) if the drawn motion has to be dropped.
- **Labels are honest.** "SIMULATION · Kinematic simulator (kinsim) · Claude Opus 5.5 drives"; the provenance line
  says kinsim, nominal tag positions, one episode, the noise seed, and that the moves are drawn at their commanded
  speed because the simulator moves instantly. The validator clip is labelled "SCRIPTED TEST: a scripted test model, not a real model".
  Both parts' provenance lines name the system prompt the episodes ran with and its range rule ("study prompt v3.3,
  tags accepted to 2.0 m"), read from the prompt file the config names (`prompt`; the batch logs only a hash of it,
  and the filmed run and its rehearsal used the default study prompt).
- **Nothing hidden is narrated.** The logs hold tool calls, results, the report and its one-sentence note, not the
  model's reasoning; the panel and the captions show only those. A caption (`captions.py`) is a few words per phrase,
  growing through the step: what the observation held, what the calls so far did (a tag matched, a fix, a tag
  mapped; once the report is written its `pose_source` names the fix), the decision, and while the wheels turn the
  move alone, with its angle or distance read from the move command.
- **Orientation.** The room is drawn as Xiaohui's survey sketch shows it "seen from above" (desk wall at the bottom,
  the 295 cm wall on the right), a rotation of the simulator's map frame, never a mirror, so a left turn turns
  counter-clockwise on screen.

## Length (course requirement)

Course requirement (Canvas, Presentation Timing), as reported by Xiaohui on 2026-11-24: the demo is a pre-recorded
video of **3 to 5 minutes** (slides 5 to 10 minutes, 15 minutes per project in all). `length_s` in
`configs/demo_video.json` (180 to 300 s, aim 240 s) is a hard check: `plan` prints it, `assemble` refuses to join a
video outside it and checks the joined file again. As built on 2026-11-29 the video runs about 3:57: the simulation
part's target is 90 s and the car part's 106 s; without the car part the simulation takes 165 s, so the video is
inside the bound either way. The speaker notes are generated from the same plan, so their times always match.

## The car part (built 2026-11-29 from the filmed episode)

Layout: header; the phone video, portrait, 540 x 960 (no sound: ffmpeg never decodes the audio); beside it the car's
camera, 880 x 660: only the frames the agent's detector used (five at each look; the camera is not read between
looks), each held until the next look and labelled with its look and age, with the backend's fused detections
outlined through the calibrated camera model; under it the caption and a key; on the right a slim room map and the
step panel. A move is drawn while the wheels actually turned: from the driver's start event to the later of its stop
event and the last encoder change in the recorder's move log (`batch.movelog_windows`), not the harness's commanded
to result window, which also holds the stop confirmation and the odometry read-back. The wheels play in real time,
the waits are sped up to fit.

The phone panel shows a 1.75x crop of the clip (`phone_crop`, 9:16 so it fills the panel; the label says "zoomed
1.75x"): the car's dark pixels, found in a frame every 2 s over the whole part, stay at least a tenth of the frame's
width inside it, and the frames where that detection failed (the phone's own zoom and pan) were checked by eye. The
comparison card's final pose errors are the report's (`final_error`: evidence/M3/M3.T18's closed-loop result.json,
used only when its hash of the episode's seed log matches): the real run against the end circle, the rehearsal
against the simulator's true pose.

Privacy (Xiaohui's decision, 2026-11-29): the camera frames in which he appears (the looks of steps 1, 2, 24, 25, 44
and 45) are blurred while rendering, from `privacy_masks` in the config (one entry per frame, a box and the reason
"privacy: person in frame"); the source frames are never changed, a mask over a tag the agent used is refused, and the
frame's caption says "a person blurred for privacy".

The phone clip (HEVC 3840 x 2160, rotation -90, 120 fps, 24 min) is first turned into a proxy on the Spark: decoded
upright, 1080 x 1920, 25 fps, H.264, no sound, the same timeline (`ffmpeg -i IMG.MOV -map 0:v:0 -an -vf
fps=25,scale=1080:1920 ...`, at `nice 19`). The clock readings are taken on the original 120 fps frames: for each
tenth-of-a-second change of `tools/session_clock.py` on screen, the first frame showing the new tenth, minus half a
frame. The sync is then checked against the move logs: the phone's frame-difference energy against the wheel windows
(best lag) and the visible start of each move.

The steps below are how the inputs were made; they stay valid for another filmed run.

1. During the filmed episode (rule R2 since 2026-11-24: only this one run has a phone video) the recorder runs
   (`tools/record_session.sh`), the harness writes its run folder, and the phone films `tools/session_clock.py` for
   2 to 3 s at the start and, if possible, again at the end (two readings at least a minute apart also fix the
   phone's clock rate; closer readings fix only the offset).
2. Copy the phone clip into the session folder on the Spark (`data/real/<session>/phone/`), then copy the session and
   the batch's episode folder to the Mac with `tar` over `ssh` (never rsync).
3. Read the clock twice in the clip: open it in QuickTime Player, step to a frame where the clock is sharp, note the
   clip time (seconds) and the epoch the clock shows; again near the end. `demo_video.py` turns them into the offset
   and rate (a rate more than 0.2 % from 1 is refused as a misreading).
4. Fill `car.inputs` in `configs/demo_video.json` (the keys are listed under `$inputs_example`), then run `all`.
5. Look at the car part's stills before anyone else sees them: the phone and the car's camera show a private room.
   Nothing from them goes into the repository.

The layout and the alignment were tested on a real recorder session with a stand-in phone clip and a stand-in trace
(`evidence/M6/M6.T15/README.md`).

## Narration

The video is silent (`narration_audio` is null; Xiaohui narrates live, 2026-11-29). `presentation/demo-voiceover.md`
is generated from the template as timed speaker notes. If a recorded voice-over is wanted after all: record it while
the silent video plays, save `data/video/narration.m4a`, set `narration_audio` and run `demo_video.py assemble`; the
mux pads the audio with silence, so the video always runs to its last card.

Generative-AI disclosure: AI-assisted: Claude Opus 5.5 via Claude Code, 2026-11-24: wrote the video pipeline, these
notes, the card texts and the narration draft; 2026-11-29: the rehearsal and real-car parts, the side-by-side
layout, the captions and the clock reading of the filmed run. Xiaohui Chen narrates and decides what is shown.
