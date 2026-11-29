# Demo video narration: template

AI-assisted: Claude Opus 5.5 via Claude Code, 2026-11-24: drafted these narration blocks; 2026-11-29: rewrote them
for the rehearsal and the filmed real run. The video is silent (2026-11-29): Xiaohui Chen narrates live, and these
timed blocks are speaker notes he may reword or drop.

This file is the source of `presentation/demo-voiceover.md`, which `python3 course-project/tools/demo_video.py
narration` writes with each block's start and end time and its word budget (130 words a minute). Edit here, then
rerun the command. Rules:

- A block starts with `@@ <cue>`; the cues are in `course-project/data/video/cues.csv` after `demo_video.py plan`.
- `{{key}}` is a number from the evidence and log files (`demo_video.py numbers` lists them). Do not type a number.
- Say only what the screen shows or the logs hold; the model's hidden reasoning is not logged, so never narrate it.
- The video must also work silent: never put information only in the narration.
- Blocks for the car part (`car.*`) and the comparison card are left out when the car part is not in the video.

@@ title
This is BeaconMind, my project for Embodied Agentic AI. I'm Xiaohui Chen.

@@ idea
A language model reads tags and odometry, calls geometry tools, and writes its pose, map and next move. A
validator checks each move.

@@ sim.part
First, the rehearsal in the simulator: same room, start and agent as the real run.

@@ sim.episode
It scans in place for tags. Thinking plays {{sim.factor}} times faster, moves {{sim.move-speed}} times.

@@ sim.mapped-all
Green squares: tags it has mapped. Blue rings: its own beacon estimates.

@@ sim.first-leg
After the scan it drives a short leg into open floor, then scans again.

@@ sim.detail
Now one step at {{sim.detail-speed}} times real speed: odometry, the tags it sees matched to its map, then a
position fix.

@@ sim.detail.end
Its report: the decision and its pose. The validator allows the turn, and only then is it executed. Its blue,
believed pose stays on the grey car, the simulator's truth.

@@ sim.leg
It keeps scanning and driving short legs, and decides DONE by itself after {{sim.steps}} steps, with
{{sim.tags-mapped}} of {{sim.tags}} tags mapped.

@@ sim.validator
What a refused move looks like: a scripted test, not a model.

@@ sim.validator.clip
Near the wall no forward move is allowed. It asks anyway, both checks refuse, and nothing moves.

@@ car.part
Now the real car, the same night, same start, same agent.

@@ car.episode
Left, my phone. Middle, the car's own camera: the frames its detector used, with the tags it reported. Right, the
room and the step. Waiting is sped up {{car.think-badge}}; the wheels play {{car.move-badge}}.

@@ car.first-leg
Its first leg on the real floor, after a full scan. The camera is read only when the agent looks, so its frame holds
between looks.

@@ car.first-fix
Here it fixes its position from tags it mapped earlier, and keeps alternating scans and short legs. It decides DONE
after {{car.steps}} steps; its last reported pose is {{car.final-err-truth-cm}} centimetres from the end circle,
the tags measured after the episode.

@@ compare
Side by side: both runs ended with DONE, the rehearsal mapped {{sim.tags-mapped}} and the real car {{car.tags-mapped}}
of {{car.tags}} tags, and the validator refused nothing.

@@ closing
The model ran the whole loop, with a validator on every move. This is a demonstration; the statistics are in the
report.

@@ disclosure
Generative AI helped build this project and this video, as listed on screen. I'm responsible for it.
