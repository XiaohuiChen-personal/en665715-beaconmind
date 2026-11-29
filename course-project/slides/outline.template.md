# BeaconMind — final presentation: slide outline and speaker notes

Talk of about 8½ minutes, 11 slides, for Tuesday 2026-12-01 (Canvas, "Presentation Timing": slides 5–10 minutes, a
pre-recorded demo video of 3–5 minutes, 15 minutes per project in all). The demo video is a separate file; its cue is
in slide 7's notes. Each slide's notes start with a target time; the targets sum to 520 s (8:40). This file is the content of
the deck and its talk track. The deck itself is built on the JHU template in the private course repository (the
template may not be redistributed), from this outline: one `## Slide N — <title>` per slide, a `Layout:` line naming
the template layout, the text blocks, and the speaker notes under `### Notes`, which the builder also writes into the
deck's notes pages.

Every number is written as a key of `course-project/slides/numbers.json`, which
`course-project/tools/report_assets.py --slides` writes from the same evidence files as the report; the source of each
key is in `course-project/report/generated/MANIFEST.txt`. Design values (the 2 % odometry over-read and the 1 cm
fidelity band of the pre-registration) are typed from `evidence/M4/M4.T1/prereg.md`.

**Placeholders.** None is left (2026-11-29); `build_deck.py --final` builds. A line in square brackets starting with
PENDING would mark a result whose numbers are not generated yet. Two closed-loop sets exist (decided 2026-11-29): the primary one,
`opus-real-02`, uses the room prompt and was not rehearsed in simulation (Xiaohui's decision, to save cost and time);
the supplementary one, `opus-real-01`, ran with the study prompt's 2.0 m range rule by a launch error and was
rehearsed. Their numbers are `closedloop.prompt30.*` and `closedloop.prompt20.*` (filled 2026-11-29 on the lead's go,
after `opus-real-02` ended). The filmed demo run is episode S1 of the supplementary set. Nothing on a pending
line is a result.

Block syntax: `> ` an introductory line; `**…**` a column header; `- ` a bullet (two spaces of indent per
level); `~ ` a small unbulleted line; a line starting with `Figure:` names the picture and `Alt:` its
description.

## Slide 1 — BeaconMind: Can a Large Language Model Own Landmark SLAM?
Layout: Title Slide
### Subtitle
Xiaohui Chen (individual project)
### Body
EN.665.715 · December 1, 2026
### Notes
(15 s) I am Xiaohui Chen, and this is BeaconMind. The question is in the title: can a large language model itself
keep a small robot's pose and map, instead of handing that job to a classical estimator?

## Slide 2 — The Question
Layout: One Column
### Body
> LLM agents plan for robots and call tools, but pose and map still come from classical estimators [1–3].
- Can the LLM itself keep the pose and the landmark map (SLAM)?
- A small differential-drive car; the only landmarks are AprilTags [4], and some IDs repeat
- Tools do the arithmetic; the LLM makes the estimator's decisions: trust this detection? which beacon is it? accept this fix?
- Better than dead reckoning? Faithful to its procedure? Do models differ? Does it hold on a real car?
~ [1] M. Ahn et al., "Do as I can, not as I say" (SayCan), arXiv:2204.01691, 2022. [2] S. Yao et al., "ReAct," ICLR, 2023.
~ [3] R. Royce et al., "… ROSA," IEEE Aerospace Conf., 2025. [4] E. Olson, "AprilTag," IEEE ICRA, 2011.
### Notes
(45 s) Agents such as SayCan, ReAct and ROSA plan and call tools, but they take the robot's pose and map as given,
partly because language models make arithmetic mistakes. So I give the arithmetic to tools and ask a narrower
question: can the model own the decisions of an estimator? Which detection to trust, which landmark it belongs to,
whether to accept a pose fix. The tag IDs repeat on purpose, so the code on a tag does not settle the match. I ask
whether it beats dead reckoning, whether it follows its procedure, whether models differ, and whether it holds on a
real car.

## Slide 3 — The System: Who Decides What
Layout: Sidebar w/ Image
Figure: slides/figures/fig-system.png
Alt: Block diagram: the step message goes to the LLM agent, which calls nine deterministic tools, writes a JSON report and sends a move to the validator, which drives the car or simulator.
### Sidebar
- The LLM owns the pose and the map
- Nine tools compute every number
- A validator checks every move
- Stateless: its last report is its only memory
### Notes
(50 s) The car makes one bounded move and stops. The agent then gets one text message: the odometry increment, the
tag detections with ID, range and bearing, safety flags, and its own previous report. It follows a procedure written
in its prompt: predict the pose, gate each detection against the map, fix the pose from matched beacons, update the
map, choose the next move, and return a JSON report. Nine deterministic tools compute every number. The model owns
the pose and the map; nothing else keeps them. Below it, a validator checks every move before the car runs it. The
same procedure written as plain code is my strongest baseline: I call it the coded procedure.

## Slide 4 — Simulated Study: Better Than Dead Reckoning, Not by Much
Layout: Sidebar w/ Image
Figure: slides/figures/fig-h1.png
Alt: Per-seed differences in trajectory error, model minus dead reckoning, for Opus 5.5, Qwen3.8 and Gemma 4, with the estimates, exact 95 percent intervals and the minus 3 cm threshold.
### Sidebar
- Pre-registered: {{n.seeds}} held-out seeds, 2 % drift
- Opus 5.5: {{h1.opus.est}} cm
- Qwen3.8: {{h1.qwen.est}} cm
- Significant, not practical
- Both track the coded procedure
- Gemma 4: {{h1.gemma.est}} cm
### Notes
(80 s) The main study is a pre-registered replay in a kinematic simulator: the hypotheses, tests and analysis code
were frozen by hash before any model saw a held-out seed. Every arm reads the same {{n.seeds}} logs, with a 2 %
odometry over-read, against three baselines: dead reckoning, a factor graph given the true association, and the coded
procedure. Each dot is one seed: the model's trajectory error minus dead reckoning's, so below zero is better. Opus:
{{h1.opus.est}} centimeters, interval {{h1.opus.lo}} to {{h1.opus.hi}}, Holm-adjusted p {{h1.opus.p-holm}}. Qwen3.8:
{{h1.qwen.est}}, interval {{h1.qwen.lo}} to {{h1.qwen.hi}}. Both null hypotheses are rejected, but both intervals
reach above the dashed line at minus {{sesoi.cm}} centimeters: supported statistically, not practically. And they got
there by executing the procedure: within one centimeter of the coded procedure on {{fid.opus.within}} and
{{fid.qwen.within}} of {{n.seeds}} seeds. Gemma 4, on its own scale at the right, was worse than dead reckoning on
{{h1.gemma.worse}} of {{n.seeds}} seeds; a post hoc check found it answered without calling any tool on
{{es.gemma.notool.share}} percent of its steps. The comparison with the factor graph was not tested, by the
pre-registered gate.

## Slide 5 — The Real Car in a Real Room
Layout: Two Column_50/50
Figure: slides/figures/fig-room.png
Alt: Plan of the room arena seen from above with the twenty mounted AprilTags and their IDs on the walls, the desk, and the dashed driving area.
### Body
- A carpeted room; {{room.tags}} AprilTags on the walls, {{room.dup}} IDs used twice
- Camera field of view {{cam.hfov}}°, not the simulator's {{cov.fov}}°; tags used to {{cl.range-m}} m
- The coded procedure drove {{real.n}} episodes, {{real.steps}} steps, from all {{real.n-starts}} start poses
- Truth: a full-turn tag resection at each end ({{real.n-circle}} of {{real.n}}), residual {{real.circle.rms.min}}–{{real.circle.rms.max}} cm
- Sessions rehearsed in simulation first (all but the room-prompt rerun), every run recorded
### Notes
(40 s) Then the real car. The room has {{room.tags}} AprilTags on its walls, and {{room.dup}} IDs are used twice. The
calibrated camera sees {{cam.hfov}} degrees, not the {{cov.fov}} the simulator assumed, and a tag pilot confirmed a
{{cl.range-m}} meter range limit. The coded procedure drove {{real.n}} episodes, {{real.steps}} steps, from all
{{real.n-starts}} start poses, in unattended batches. The truth is a full turn at each episode's end, fitted to the
surveyed tags, with residuals of {{real.circle.rms.min}} to {{real.circle.rms.max}} centimeters; no tape checks it.
Every run was recorded, and every session but one, which I come back to, was rehearsed in simulation first.

## Slide 6 — Real Logs Replayed Through the Models
Layout: Two Column
### Intro
> The same real logs replayed through every arm, scored at the end circle ({{real.n-circle}} episodes; descriptive, not pre-registered).
### Left
**Median final-position error**
- Dead reckoning: {{real.b0.median}} cm
- Coded procedure: {{real.b2.median}} cm
- Opus 5.5: {{real.opus.median}} cm
- Qwen3.8: {{real.qwen.median}} cm
- Gemma 4: {{real.gemma.median}} cm
### Right
**What it shows**
- Opus ended within {{real.opus-b2.maxdiff}} cm of the procedure on every episode
- Gemma 4 was worse than dead reckoning on {{rstat.gemma-b0.above}} of {{rstat.n}}; it claimed {{rbeh.gemma.claims-nofix}} tag fixes it never computed
### Notes
(55 s) Each real log was replayed through dead reckoning, the coded procedure and the three models, and scored at the
end circle. This part is descriptive, not pre-registered. Dead reckoning ended a median {{real.b0.median}}
centimeters off; the coded procedure {{real.b2.median}}; Opus {{real.opus.median}}; Qwen3.8 {{real.qwen.median}}. Opus
ended within {{real.opus-b2.maxdiff}} centimeters of the procedure on every episode, so the simulated finding, that
the strong models execute the procedure, held on real data. Qwen3.8 matched it but for one long episode, and
{{rstat.n}} episodes cannot order the two models. Gemma 4 ended a median {{real.gemma.median}} centimeters off,
worse than dead reckoning on {{rstat.gemma-b0.above}} of {{rstat.n}}: it claimed {{rbeh.gemma.claims-nofix}} tag
fixes without ever computing them, the same failure as in simulation, a pose asserted instead of computed.

## Slide 7 — Closed Loop on the Real Car: Opus Drives
Layout: Two Column
### Intro
> Claude Opus 5.5 chose every move on the car; the validator checked each one (descriptive, not pre-registered).
### Left
**Room prompt (primary)**
- S1: {{closedloop.prompt30.s1.outcome}}, {{closedloop.prompt30.s1.steps}} steps, end error {{closedloop.prompt30.s1.end-error}}
- S2: {{closedloop.prompt30.s2.outcome}}, {{closedloop.prompt30.s2.steps}} steps, end error {{closedloop.prompt30.s2.end-error}}
- S4: still exploring, {{closedloop.prompt30.s4.outcome}}, {{closedloop.prompt30.s4.steps}} steps
- Opus made the procedure's decision at {{closedloop.prompt30.decision-agree}} of {{closedloop.prompt30.decision-compared}} steps
- {{closedloop.prompt30.refused}} move calls refused; US${{closedloop.prompt30.cost-usd}}
### Right
**Study prompt, {{closedloop.prompt20.prompt-limit-m}} m rule (supplementary)**
- S1: {{closedloop.prompt20.s1.outcome}}, {{closedloop.prompt20.s1.steps}} steps, end error {{closedloop.prompt20.s1.end-error}}
- S4: {{closedloop.prompt20.s4.outcome}}, {{closedloop.prompt20.s4.steps}} steps, end error {{closedloop.prompt20.s4.end-error}}
- S2: {{closedloop.prompt20.s2.outcome}}, {{closedloop.prompt20.s2.steps}} steps
- Rehearsed first: {{closedloop.prompt20.rehearsal}}
- US${{closedloop.prompt20.cost-usd}} on the car
~ The demo video shows episode S1 of the {{closedloop.prompt20.prompt-limit-m}} m set, beside its rehearsal in simulation.
### Notes
(70 s) In the replay the procedure chose every move. After the right motor was replaced, Opus drove the car itself
from starts S1, S2 and S4. The primary set
uses the room prompt; to save cost and time it was not rehearsed in simulation first. S1 and S2 ended with DONE,
{{closedloop.prompt30.s1.end-error-cm}} and {{closedloop.prompt30.s2.end-error-cm}} centimeters from the end circle, where dead reckoning was
{{closedloop.prompt30.s1.b0-end-error-cm}} and {{closedloop.prompt30.s2.b0-end-error-cm}} off. S4 was still exploring when the episode time limit
stopped it, so it has no end circle; its map held {{closedloop.prompt30.s4.tags}} tags. No move call was refused (the halt overtook {{closedloop.prompt30.executor-refused}} turn, which was not run), and Opus made the coded procedure's decision at {{closedloop.prompt30.decision-agree}} of
{{closedloop.prompt30.decision-compared}} steps. The supplementary set ran with the study prompt's {{closedloop.prompt20.prompt-limit-m}} meter range rule by a launch
error; it was rehearsed first, for US${{closedloop.prompt20.rehearsal.cost-usd}}, and every rehearsal finished. Its S2 ended near a wall where no move was
allowed. The
agent did not force one: it asked the operator, "should I wait for you to clear me or stop?", and the harness ended the
episode.
[DEMO VIDEO: if the video plays inside the talk, play it here, after this slide: episode S1 of the {{closedloop.prompt20.prompt-limit-m}} meter set on the
car, beside its rehearsal in simulation; silent with captions, 3 to 5 minutes, not counted in the slide time. Then go
on to slide 8.]

## Slide 8 — Sim-to-Real: What the Car Showed
Layout: One Column
### Body
> Found in the batches' records; none was a hypothesis.
- The carpet: toward the doors the car covered {{slip.north.down}} of the distance it counted, the other way {{slip.south.down}}
- So dead reckoning ended {{real.b0.median}} cm off (median), against {{reh.b0.final}} cm in the simulated room; tag fixes corrected most of it
- A prompt rule the simulator never set off (zero a slipping move) fired {{real.sliprule.n}} times in the replayed car logs and {{closedloop.prompt20.slip-steps}} in closed loop
- Closed loop, first batch: S2's rehearsal finished; on the car S2 ended near a wall where no move was allowed, and the agent asked for help
### Notes
(55 s) What did the car show that the simulator did not? First the floor. Going toward the doors, the car covered
only {{slip.north.down}} of the distance its wheels counted; going the other way, {{slip.south.down}}. The cause is
not established, and no simulator here modeled it. So dead reckoning
ended a median {{real.b0.median}} centimeters off, against {{reh.b0.final}} in the simulated room, and the tag fixes
corrected most of it. Second, a prompt rule the simulator never triggered, zero a move flagged as slipping, fired
{{real.sliprule.n}} times in the replayed logs, and made the models' largest shared departure from the procedure. Third, in closed loop, in the first batch:
S2's rehearsal finished, but on the car S2 ended near a wall where no move was allowed, and there the agent asked for
help instead of forcing a move.

## Slide 9 — Limitations
Layout: One Column
### Body
- Every confirmatory result is from a kinematic simulator with placeholder noise
- The car is descriptive: {{real.n}} replayed and {{closedloop.prompt30.n}} closed-loop episodes (plus {{closedloop.prompt20.n}} supplementary); the truth shares the car's camera and tags, no tape checks it
- One prompt, {{n.seeds}} seeds, one run each, one drift level; the prompt was not adapted to Gemma 4
- The factor graph was given the true association; the repeated IDs were far apart
- Not run: return to start, drive to a named beacon, operator requests
### Notes
(35 s) The limits. Every confirmatory result comes from a kinematic simulator with placeholder noise. The car results
are descriptive: {{real.n}} replayed episodes and {{closedloop.prompt30.n}} closed-loop ones, against a truth that shares the car's camera
and tags. There is one prompt, {{n.seeds}} seeds, one run each and one drift level, and the prompt was not adapted to
Gemma. The factor graph was given the true association, and the repeated IDs were easy to tell apart. Two of the
three missions, and operator requests, were never run.

## Slide 10 — Conclusions
Layout: One Column
### Body
- With geometry in tools and the procedure in the prompt, Opus 5.5 and Qwen3.8 beat dead reckoning: supported statistically, not practically
- They did it by executing the procedure, which a short program also does at negligible cost
- On the real logs the ordering held; Gemma 4 again fell behind by asserting poses
- In closed loop on the car, with the room prompt, Opus finished {{closedloop.prompt30.done}} of {{closedloop.prompt30.n}} explorations and made the procedure's decision at {{closedloop.prompt30.decision-agree}} of {{closedloop.prompt30.decision-compared}} steps
- In the first batch, near a wall where no move was allowed, it asked the operator for help
- Next: what an LLM adds when the rules do not fit (close duplicates, hidden tags, operator requests)
### Notes
(55 s) To conclude. With the geometry in tools and the procedure in the prompt, two capable models kept a pose
estimate better than dead reckoning, by {{h1.opus.gain}} and {{h1.qwen.gain}} centimeters: supported statistically,
not practically. They did it by executing the procedure, which a short program does at negligible cost. On the real logs the same ordering held. In closed loop on the car, with the room prompt, Opus
finished {{closedloop.prompt30.done}} of {{closedloop.prompt30.n}} explorations and made the procedure's decision at {{closedloop.prompt30.decision-agree}} of {{closedloop.prompt30.decision-compared}} steps; in the first
batch, near a wall where no move was allowed, it asked the operator for help instead of forcing a move. So the coded procedure is the baseline to
beat, and what a model adds when the rules do not fit, close duplicates, hidden tags, operator requests, is the next
test.

## Slide 11 — Generative-AI Disclosure
Layout: One Column
### Body
- Generative AI did most of the drafting, coding and running, under my direction
- Claude Opus 5.5: design documents, prompt, simulator, harness, baselines, analysis, the study runs; real-car batches and replays; this deck's rebuild
- Claude Fable 5.2: real-car software, the room simulator and closed loop, the report rewrite, the first deck; Fable 5.1: related works
- Grok 4.7 and GPT-5.6 Sol: early scaffolding and project research
- Under test: Opus 5.5, Qwen3.8, Gemma 4; Fable 5.2 in a simulated closed loop; judge: GPT-6.1 Sol
- I chose the question, models and scope, took the tape and scale readings, and am responsible for this work
### Notes
(20 s) Generative AI did most of the drafting, coding and running, under my direction; the slide names the models
and what each did. I chose the question, the models and the scope, and I am responsible for all of it. Thank you.

## Generative-AI disclosure

AI-assisted: Claude Fable 5.2 via Claude Code, 2026-11-18: drafted this outline and its speaker notes from the
report (`course-project/report/Chen-Project-Report.tex`) and the evidence files, and built the deck from it.
Xiaohui Chen reviews the content, presents it, and is accountable for it.
AI-assisted: Claude Opus 5.5 via Claude Code, 2026-11-25: updated slides 9 to 13 and the placeholder list to the
real-car results.
AI-assisted: Claude Opus 5.5 via Claude Code, 2026-11-29: cut the deck from 15 to 11 slides for the 5–10 minute slot
(the demo video is separate), added the closed-loop episodes on the car and the sim-to-real slide, moved the
references onto the slides that cite them, and set a target time per slide; then, on the lead's go, filled the
closed-loop slides from the generated `closedloop.prompt30.*` (primary) and `closedloop.prompt20.*` (supplementary) keys.
