# BeaconMind — final presentation: slide outline and speaker notes

Title slide plus 8 content slides, the limit of the Canvas assignment "Final Project Presentation Slides" (read on
2026-12-08: "No more than 8 slides, not including the title slide. Slides beyond the limit will not be graded.").
The content slides follow that assignment's suggested structure: problem and goal; system architecture; tools and the
ReAct loop with one Thought → Action → Observation trace; experimental design; results; failures and threats to
validity; conclusions and future work (the last two of its eight share one slide, so the simulated and the real-car
results each get one). Slide 5 states every hypothesis and the experimental procedure next to the room plan, and
slide 6 gives each hypothesis's verdict with its reason (reworked 2026-12-08 at Xiaohui's request, inside the limit).
Talk of about 9 minutes for the Tuesday 2026-12-01 slot (Canvas, "Presentation Timing": slides 5–10 minutes, a
pre-recorded demo video of 3–5 minutes, 15 minutes per project in all). The demo video is a separate file; its cue is
in slide 7's notes. Each slide's notes start with a target time; the targets sum to 545 s (9:05).
This file is the content of the deck and its talk track. The deck itself is built on the JHU template in the private
course repository (the template may not be redistributed), from this outline: one `## Slide N — <title>` per slide, a
`Layout:` line naming the template layout, the text blocks, and the speaker notes under `### Notes`, which the builder
also writes into the deck's notes pages.

Every result number is written as a key of `course-project/slides/numbers.json`, which
`course-project/tools/report_assets.py --slides` writes from the same evidence files as the report; the source of each
key is in `course-project/report/generated/MANIFEST.txt`. Design values (the 2 % odometry over-read and the 1 cm
fidelity band of the pre-registration) are typed from `evidence/M4/M4.T1/prereg.md`. **Slide 4's trace** is typed
from step 28 of the filmed closed-loop episode (`data/batches/opus-real-01/episodes/ep01-a1/seed_1.jsonl`, batch
config `ce1e244b17f2`, start S1; git-ignored on the Mac and the Spark): the step message's two detections and
odometry, the tool calls with their results, and the `note` of the report Opus wrote at the end of that step. Opus
ran without extended thinking (`thinking_chars` 0), so that note is the only stated reasoning, and the slide labels
it as written in the report. Slide 4's tool purposes follow the tools' definitions in
`beaconmind/src/beaconmind/harness/tools_d5.py` and `beaconmind/src/beaconmind/geometry.py` (added 2026-12-08 at
Xiaohui's request, inside the 8-slide limit). Slide 2's photo is `evidence/M1/M1.T16/photos/car-from-rear.jpg`.

**Placeholders.** None is left; `build_deck.py --final` builds. A line in square brackets starting with PENDING
would mark a result whose numbers are not generated yet. Two closed-loop sets exist (decided 2026-11-29): the primary
one, `opus-real-02`, uses the room prompt and was not rehearsed in simulation (Xiaohui's decision, to save cost and
time); the supplementary one, `opus-real-01`, ran with the study prompt's 2.0 m range rule by a launch error and was
rehearsed. Their numbers are `closedloop.prompt30.*` and `closedloop.prompt20.*`. The filmed demo run is episode S1 of
the supplementary set.

Block syntax: `> ` an introductory line; `**…**` a column header (a whole line), or bold inside a line; `- ` a
bullet (two spaces of indent per level); `~ ` a small unbulleted line; a line starting with `Figure:` names the picture and `Alt:` its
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

## Slide 2 — Problem and Goal
Layout: Two Column_50/50
Figure: evidence/M1/M1.T16/photos/car-from-rear.jpg
Alt: Photo of the BeaconMind car from behind on a table: a small two-wheeled rover with yellow wheels and a wired breadboard on its deck.
### Body
> LLM agents call tools, but take pose and map from classical estimators (Ahn 2022; Yao 2023; Royce 2025).
- Question: can the LLM own SLAM, the pose and AprilTag map (Olson 2011)?
- Goal: as the car explores a room of tags, keep its pose closer to the truth than dead reckoning
- Tools do the math; the LLM decides: trust it? which beacon? accept the fix?
- Tag IDs repeat, so an ID alone does not settle the match
### Notes
(45 s) Agents such as SayCan, ReAct and ROSA plan and call tools, but they take the robot's pose and map as given,
partly because language models make arithmetic mistakes. So I give the arithmetic to tools and ask a narrower
question: can the model own the decisions of an estimator? This is the car: a small differential-drive rover with a
forward camera, and the only landmarks are AprilTags. The goal is concrete: while the car explores a room of tags,
the model's pose estimate should stay closer to the truth than dead reckoning. The model decides which detection to
trust, which landmark it belongs to, and whether to accept a pose fix. The tag IDs repeat on purpose, so the code on a
tag does not settle the match.

## Slide 3 — System Architecture: Who Decides What
Layout: Sidebar w/ Image
Figure: slides/figures/fig-system.png
Alt: Block diagram: the step message goes to the LLM agent, which calls nine deterministic tools, writes a JSON report and sends a move to the validator, which drives the car or simulator.
### Sidebar
- The LLM owns the pose and the map
- Nine tools compute every number
- A validator checks every move
- Car on ROS 2 via micro-ROS
- Qwen3.8 on vLLM, Gemma 4 on Ollama
### Notes
(45 s) The car makes one bounded move and stops. Its Pico 2 W talks micro-ROS over Wi-Fi to a ROS 2 container on the
host. The agent then gets one text message: the odometry increment, the tag detections with ID, range and bearing,
safety flags, and its own previous report. It follows a procedure written in its prompt and returns a JSON report.
Nine deterministic tools compute every number; the model owns the pose and the map, and nothing else keeps them. A
validator checks every move before the car runs it. Three models: Claude Opus 5.5 through its API, Qwen3.8 on vLLM
and Gemma 4 on Ollama. The same procedure written as plain code is my strongest baseline: the coded procedure.

## Slide 4 — Tools and One ReAct Step on the Car
Layout: Two Column
### Intro
> A ReAct loop (Yao 2023) in a minimal harness: ROSA (Royce 2025) would add 47 tools to every call.
### Left
**The nine tools: code, not the LLM**
~ **compose_odometry**: predict the new pose
~ **gate_detection**: match a tag to a known beacon
~ **fix_pose**: correct pose from confirmed beacons
~ **map_point**: turn a detection into a map point
~ **update_beacon**: average sightings of a beacon
~ **predict_observation**: where a beacon should be
~ **exploration_summary**: where to explore next
~ **move**: one bounded move; validator checks
~ **emergency_stop**: latch the car stopped
### Right
**Opus 5.5 on the car: run S1, step 28**
- Observation: tags 23 and 8 in view
- Action: compose_odometry → 154.3°
- Action: gate_detection ×2 → match
- Action: fix_pose(B8) → moved 1.5 cm
- Action: update_beacon → confirmed
- Action: move(TURN_LEFT_30) → done
~ Thought, in its report: "one confirmed beacon cannot fix heading"
### Notes
(90 s) Nine tools, all plain code, JSON in and JSON out, in the order of one step. compose_odometry predicts the pose
from the odometry. gate_detection tests whether a tag matches a known beacon. fix_pose corrects the pose from
confirmed beacons. map_point turns a detection into a point on the map, and update_beacon averages a new sighting
into a tentative beacon. predict_observation says where a beacon should appear; exploration_summary says which
directions are open and not yet explored. move asks for one bounded move, which the validator checks, and
emergency_stop latches the car stopped. A refused call comes back with its reason. I used a minimal harness instead of ROSA, because ROSA adds its own 47 tools and about 6,000
input tokens to every call. Here is one real step, step 28 of the filmed run on the car. The observation: tags 23 and
8, at 1.06 and 1.30 meters, after a 30 degree turn. Opus composes the odometry, heading 154.3 degrees; gates both
detections against its map, and both fall inside the gate, within 2.5 and 1.5 centimeters; fixes its position from
beacon 8, a 1.5 centimeter correction; confirms beacon 23 from a second view; and sends the next scan turn, which the
car runs. Its report states the reasoning: one confirmed beacon fixes the position but not the heading, so the heading
still comes from odometry.

## Slide 5 — Hypotheses and Procedure
Layout: Two Column_50/50
Figure: slides/figures/fig-room.png
Alt: Plan of the room arena seen from above with the twenty mounted AprilTags and their IDs on the walls, the desk, and the dashed driving area.
### Body
**Pre-registered hypotheses**
~ **H1**: a model's ATE is below dead reckoning's
~ Practical only if its interval is below −{{sesoi.cm}} cm
~ **H2**: ATE below twice the factor graph's
~ Tested only if every H1 is rejected
~ **H3**: closed-loop success; dropped, not tested
~ **H4**: the three models' ATE differ
**Procedure**
~ **Sim**: coded procedure drives {{n.seeds}} held-out seeds
~ 2 % odometry drift; every model replays the logs
~ Truth: the simulator's pose; metric: ATE
~ **Car**: rehearse in sim; stand and floor checks
~ Coded procedure drives {{real.n}} episodes; models replay
~ Opus drives {{closedloop.prompt30.n}} itself; truth: end-circle tag fix
### Notes
(80 s) The hypotheses were frozen by hash before any model saw a held-out seed. H1, the primary one, per model: the
model's trajectory error, ATE, is below dead reckoning's. It counts as practical only if the whole 95 % interval lies
below minus {{sesoi.cm}} centimeters, a tenth of the association gate. H2: the error is below twice the factor
graph's; it is tested only if every H1 is rejected. H3, closed-loop success, was dropped when the closed-loop sweep was
cut, so the car episodes are descriptive. H4: the three models differ. The tests are the exact one-sided Wilcoxon
signed-rank test with Holm's correction, and Friedman's test for H4. The procedure in simulation: the coded procedure
drives each of {{n.seeds}} held-out seeds with a 2 % odometry over-read, every model replays the same logs, one
stateless call per step, and is scored against the simulator's true pose. On the car, in this room with
{{room.tags}} tags, {{room.dup}} IDs used twice: rehearse in a simulator of the room, then a wheels-up stand test with
the STOP check and a floor check of the encoder scale. The coded procedure drove {{real.n}} episodes,
{{real.steps}} steps, which I replayed through every model, and Opus drove {{closedloop.prompt30.n}} more itself, with
the validator checking every move. The truth is a full turn in the end circle fitted to the surveyed tags, residuals
{{real.circle.rms.min}} to {{real.circle.rms.max}} centimeters.

## Slide 6 — Results in Simulation
Layout: Two Column_50/50
Figure: slides/figures/fig-h1-tall.png
Alt: Per-seed differences in trajectory error, model minus dead reckoning, for Opus 5.5, Qwen3.8 and Gemma 4, with the estimates, exact 95 percent intervals and the minus 3 cm threshold.
### Body
**H1 (exact Wilcoxon test, Holm)**
~ Opus 5.5: {{h1.opus.est}} cm, p {{h1.opus.p-holm}}: **{{h1.opus.reject}}**
~ Qwen3.8: {{h1.qwen.est}} cm, p {{h1.qwen.p-holm}}: **{{h1.qwen.reject}}**
~ Not practical: both intervals end above −{{sesoi.cm}} cm
~ Why: they copy the coded procedure ({{b2b0.est}} cm)
~ Gemma 4: {{h1.gemma.est}} cm: **{{h1.gemma.reject}}**
~ Worse than dead reckoning on {{h1.gemma.worse}} of {{n.seeds}} seeds
~ Why: skipped the tools on {{es.gemma.notool.share}} % of its steps
**H2 and H4**
~ H2, within twice the factor graph: **not tested**
~ Why: the gate needs every H1 rejected
~ It would fail: {{h2.qwen.ratio}}–{{h2.gemma.ratio}} times the factor graph
~ H4, the models differ: **rejected**, p {{h4.p}}
~ Mostly Gemma; Opus − Qwen3.8 only {{h4.opus-qwen.est}} cm
### Notes
(85 s) The verdicts. Each dot is one seed, the model's error minus dead reckoning's, so below zero is better. H1: Opus
improved on it by {{h1.opus.gain}} centimeters, Holm-adjusted p {{h1.opus.p-holm}}, and Qwen3.8 by {{h1.qwen.gain}},
p {{h1.qwen.p-holm}}, so both null hypotheses are rejected. But both 95 % intervals end above the dashed line, at
{{h1.opus.hi}} and {{h1.qwen.hi}}, so the gain is supported statistically, not practically. The reason: both models
executed the coded procedure, within one centimeter of it on {{fid.opus.within}} and {{fid.qwen.within}} of
{{n.seeds}} seeds, and the procedure's own difference is only {{b2b0.est}} centimeters. Gemma 4 is not rejected: its
difference was {{h1.gemma.est}} centimeters, worse on {{h1.gemma.worse}} of {{n.seeds}} seeds, because it answered without calling
any tool on {{es.gemma.notool.share}} % of its steps and asserted poses instead of computing them. H2 was not tested:
the pre-registered gate opens it only if every H1 is rejected, and Gemma's was not. It would have failed anyway: every
model's error was {{h2.qwen.ratio}} to {{h2.gemma.ratio}} times the factor graph's, which was given the true
association. H4 is rejected, Friedman p {{h4.p}}, Kendall's W {{h4.w}}: the models differ, mostly because of Gemma;
Opus and Qwen3.8 differ by only {{h4.opus-qwen.est}} centimeters.

## Slide 7 — Results on the Real Car
Layout: Two Column
### Intro
> Descriptive, not pre-registered. End-circle error, median (interquartile range) over {{real.n-circle}} episodes.
### Left
**Real logs replayed through every arm**
- Dead reckoning: {{real.b0.median}} ({{real.b0.q1}}–{{real.b0.q3}}) cm
- Coded procedure: {{real.b2.median}} ({{real.b2.q1}}–{{real.b2.q3}}) cm
- Opus 5.5: {{real.opus.median}} ({{real.opus.q1}}–{{real.opus.q3}}) cm
- Qwen3.8: {{real.qwen.median}} ({{real.qwen.q1}}–{{real.qwen.q3}}) cm
- Gemma 4: {{real.gemma.median}} ({{real.gemma.q1}}–{{real.gemma.q3}}) cm
### Right
**Opus drives the car (room prompt)**
- S1: {{closedloop.prompt30.s1.outcome}}, {{closedloop.prompt30.s1.steps}} steps, end error {{closedloop.prompt30.s1.end-error}}
- S2: {{closedloop.prompt30.s2.outcome}}, {{closedloop.prompt30.s2.steps}} steps, end error {{closedloop.prompt30.s2.end-error}}
- S4: still exploring at the 60-minute cap, {{closedloop.prompt30.s4.steps}} steps
- The procedure's decision at {{closedloop.prompt30.decision-agree}} of {{closedloop.prompt30.decision-compared}} steps; {{closedloop.prompt30.refused}} move calls refused
~ The demo video shows S1 of a first set ({{closedloop.prompt20.prompt-limit-m}} m rule): S1 {{closedloop.prompt20.s1.end-error}}, S4 {{closedloop.prompt20.s4.end-error}}, S2 asked for help.
### Notes
(70 s) On the car, everything is descriptive. Left: each real log replayed through every arm and scored at the end
circle. Dead reckoning ended a median {{real.b0.median}} centimeters off; the coded procedure {{real.b2.median}}; Opus
{{real.opus.median}}; Qwen3.8 {{real.qwen.median}}. Opus ended within {{real.opus-b2.maxdiff}} centimeters of the
procedure on every episode, so the simulated finding held on real data; {{rstat.n}} episodes cannot order Opus and
Qwen. Gemma 4 ended a median {{real.gemma.median}} centimeters off. Right: Opus driving the car itself, with the room
prompt, not rehearsed in simulation first to save cost and time. S1 and S2 ended with DONE,
{{closedloop.prompt30.s1.end-error-cm}} and {{closedloop.prompt30.s2.end-error-cm}} centimeters from the end circle,
where dead reckoning was {{closedloop.prompt30.s1.b0-end-error-cm}} and {{closedloop.prompt30.s2.b0-end-error-cm}} off.
S4 was still exploring when the time limit stopped it. Opus made the coded procedure's decision at every step, and no
move call was refused. A first set ran with the study prompt's {{closedloop.prompt20.prompt-limit-m}} meter range rule
by a launch error; it was rehearsed in simulation, and its S1 is the filmed run.
[DEMO VIDEO: if the video plays inside the talk, play it here, after this slide: episode S1 of the
{{closedloop.prompt20.prompt-limit-m}} meter set on the car, beside its rehearsal in simulation; silent with captions,
3 to 5 minutes, not counted in the slide time. Then go on to slide 8.]

## Slide 8 — Failures and Threats to Validity
Layout: Two Column
### Intro
> Each failure is in the recorded logs; none was a pre-registered hypothesis.
### Left
**Failures and their causes**
- Gemma 4 asserted poses: no tool call on {{es.gemma.notool.share}} % of steps
- Carpet slip ({{slip.north.down}} of the count, one way): dead reckoning {{real.b0.median}} cm off
- S2, first set: no move allowed near a wall; it asked for help
- S4: {{closedloop.prompt30.s4.lat-median}} s per decision; the 60-minute cap came first
### Right
**Threats to validity**
- Confirmatory results only from a kinematic simulator
- Few car episodes; truth shares the car's camera and tags
- One prompt, one run per seed, one drift level
- Factor graph given the true association
### Notes
(60 s) Where it failed, and why. Gemma 4 asserted poses instead of computing them: in simulation it answered without
calling any tool on {{es.gemma.notool.share}} percent of its steps, and on the car logs it claimed
{{rbeh.gemma.claims-nofix}} tag fixes it never computed. The carpet: toward the doors the car covered only
{{slip.north.down}} of the distance its wheels counted, the other way {{slip.south.down}}; the cause is not
established, and no simulator here modeled it, so dead reckoning ended a median {{real.b0.median}} centimeters off
against {{reh.b0.final}} in the simulated room, and a prompt rule the simulator never triggered fired
{{real.sliprule.n}} times in the replayed logs. In the first closed-loop set, S2 ended near a wall where the guard
allowed no move; the agent did not force one, it asked the operator for help. S4 ran out of time: at a median
{{closedloop.prompt30.s4.lat-median}} seconds per model step, the 60-minute cap came before the end circle. The threats:
the confirmatory results come from a kinematic simulator; the car results are few and their truth shares the car's
camera and tags; one prompt, one run per seed, one drift level; and the factor graph was given the true association.

## Slide 9 — Conclusions and Future Work
Layout: Two Column
### Intro
> The coded procedure is the baseline to beat: the strong models matched it.
### Left
**What the evidence shows**
- In simulation Opus, Qwen beat dead reckoning: significant, not practical
- By executing the procedure, which a short program also does
- On real logs the ordering held; Gemma 4 fell behind
- On the car Opus finished {{closedloop.prompt30.done}} of {{closedloop.prompt30.n}} explorations
### Right
**Not shown, and next**
- Not shown: what the LLM adds
- Next: close duplicate IDs, hidden tags
- Next: missions not run, operator requests
- Next: model the carpet slip
~ AI disclosure: Claude Opus 5.5 and Fable 5.2 did most of the coding, runs and drafting under my direction; the report names each model's role.
### Notes
(55 s) To conclude. With the geometry in tools and the procedure in the prompt, two capable models kept a pose
estimate better than dead reckoning, by {{h1.opus.gain}} and {{h1.qwen.gain}} centimeters: supported statistically,
not practically. They did it by executing the procedure, which a short program does at negligible cost. On the real
logs the same ordering held, and on the car Opus finished {{closedloop.prompt30.done}} of
{{closedloop.prompt30.n}} explorations, making the procedure's decision at every step. What this does not show is
that the model adds anything beyond the coded procedure. That is the next test: cases where the rules do not fit,
close duplicate IDs and hidden tags; the two missions not run, return to start and drive to a named beacon, and
operator requests; a simulator that models the carpet slip; and more car episodes per start. Generative AI did most of
the coding, running and drafting under my direction, and the report names each model's role; I am responsible for
this work. Thank you.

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
AI-assisted: Claude Opus 5.5 via Claude Code, 2026-12-08: restructured the deck to the Canvas assignment's limit and
suggested structure (title slide plus 8): added the car photo, the nine tools with one real ReAct step from the
filmed run, the experimental design, interquartile ranges on the real-car results, a failures-and-causes slide, and
future work; merged the replay and closed-loop slides; moved the generative-AI disclosure onto the last slide.
