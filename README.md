# BeaconMind: Can a Large Language Model Own Landmark SLAM?

Xiaohui Chen's individual class project for JHU EN.665.715, *Embodied Agentic AI for Robotic Control* (fall 2026).

BeaconMind asks whether a large language model can keep a small robot's pose and landmark map itself, instead of
handing that job to a classical estimator. A differential-drive car explores a room whose only landmarks are
AprilTags, and some tag IDs repeat. At every stop a stateless ReAct agent receives the odometry increment and the tag
detections as text, calls nine deterministic tools that do the geometry, and decides which detections to trust,
which beacon each belongs to, which pose and map to report, and which bounded move to make next. A validator below
the model checks every move before the car runs it.

- **Report:** [`course-project/report/Chen-Project-Report.pdf`](course-project/report/Chen-Project-Report.pdf) (IEEE
  format, 19 pages; LaTeX source beside it)
- **Slides:** outline and speaker notes in [`course-project/slides/outline.md`](course-project/slides/outline.md) (the
  deck uses a university template that is not redistributed here)
- **Raw data and analysis reruns:** [`course-project/raw-data/README.md`](course-project/raw-data/README.md)
- **Car firmware:** [`course-project/firmware/pico/README.md`](course-project/firmware/pico/README.md) (Pico 2 W) and
  [`course-project/firmware/esp32cam/`](course-project/firmware/esp32cam) (camera)

## Goal of the robot

The car must keep its own pose belief and AprilTag map, through the language model, well enough to explore a walled
room and end each exploration with a pose estimate closer to the truth than dead reckoning, while every move stays
bounded and safe. Returning to the start and driving to a named beacon were designed but not run. Tag IDs may
repeat, so the code on a tag does not settle which landmark it is.

## Results

| | What | Main result |
| --- | --- | --- |
| Simulated study (pre-registered, 30 held-out seeds, 2 % odometry over-read) | Trajectory error (ATE) of each model minus dead reckoning's, exact one-sided Wilcoxon test, Holm | Opus 5.5 −2.83 cm [−4.93, −0.75], p = 0.0025; Qwen3.8 −4.00 cm [−6.06, −1.85], p = 7.2 × 10⁻⁵: **statistically supported, not practically** (both intervals reach above the −3 cm bar). Gemma 4 +56.7 cm, worse on 29 of 30 seeds |
| Real car, logs replayed (8 episodes with an end-pose truth, descriptive) | Final-position error against a tag resection at the end, median | dead reckoning 38.2 cm; coded procedure 7.9; Opus 5.5 7.7; Qwen3.8 7.5; Gemma 4 83.5 |
| Real car, closed loop (Opus 5.5 chose every move; 3 episodes, descriptive) | Outcome, end error | S1 and S2 ended with DONE, 7.2 and 4.3 cm from the end resection (dead reckoning 20.8 and 35.8); S4 still exploring at the 60-minute episode limit; the coded procedure's decision at 254 of 254 steps; 0 move calls refused |

**The simulated study, per arm.** Three models replayed the same 30 held-out episodes (1,976 steps) with a 2 %
odometry over-read, against dead reckoning (B0), a factor graph given the true association (B1) and the agent's
procedure written as code (B2). Outcome: the trajectory error (ATE-RMSE) per episode.

| Arm | Median trajectory error | Against dead reckoning (per-episode difference, exact 95 % interval) | Outcome of H1 |
| --- | --- | --- | --- |
| B0 dead reckoning | 16.7 cm | | |
| B1 factor graph, true association | 1.23 cm | | |
| B2 coded procedure | 11.7 cm | −2.74 cm [−4.87, −0.75] (descriptive) | |
| Claude Opus 5.5 | 12.1 cm | −2.83 cm [−4.93, −0.75] | rejected (Holm p = 0.0025), not practical |
| Qwen3.8-Flash-Next | 11.9 cm | −4.00 cm [−6.06, −1.85] | rejected (Holm p = 7.2 × 10⁻⁵), not practical |
| Gemma 4 26B | 69.3 cm | +56.7 cm [+38.2, +79.2] | not rejected: worse on 29 of 30 episodes |

Opus 5.5 and Qwen3.8 were within 1 cm of the coded procedure on 28 and 26 of 30 episodes. The comparison with the
factor graph (H2) was not tested, because the pre-registered gate needed every H1 rejected. Every number here comes
from `course-project/evidence/M4/M4.T16/` through `course-project/tools/report_assets.py`, and a test checks this
table against it.

What this does and does not show: the two capable models beat dead reckoning by executing the procedure written in
their prompt, which a short program (the "coded procedure") also does at negligible cost; nothing here shows that the
model adds anything beyond that procedure. Every confirmatory result comes from a kinematic simulator; the car results
are descriptive and few. The report's Sections V and VI give the failures, the threats to validity and the limits.

## Hardware

| Part | Details |
| --- | --- |
| Controller | Raspberry Pi Pico 2 W (RP2350), micro-ROS over Wi-Fi; firmware Build K2s ([`firmware/pico/`](course-project/firmware/pico)) |
| Drive | Two 1:90 TT gear motors with Hall quadrature encoders, TB6612FNG motor driver, a caster at the camera end (the front); 0.660 kg in all |
| IMU | Bosch BNO055 |
| Camera | ESP32-CAM with OV3660, JPEG over HTTP at 1024 × 768, calibrated horizontal field of view 46.9°; firmware `bm_cam-0.2` ([`firmware/esp32cam/`](course-project/firmware/esp32cam)) |
| Power | 4 × AA pack for the motors; a USB power bank for the Pico and the camera |
| Landmarks | 20 printed AprilTags, family 36h11, 160 mm black square, on the room's walls (3 IDs used twice); layout in `course-project/configs/arenas/real-room.json` |
| Host | NVIDIA DGX Spark (GB10, 128 GB unified memory): the ROS 2 container, the simulators, the two local models, and the 2.4 GHz access point the car and camera join |

Pin maps, the wiring plan and build notes: [`reference/hardware/`](reference/hardware). **Hardware rule:** USB and
`VSYS` must never be live together (there is no Schottky diode); remove the AMS1117 `OUT` → Pico pin 39 jumper before
connecting a USB cable to the Pico.

## Repository structure

| Path | What it is |
| --- | --- |
| `course-project/beaconmind/` | The Python package and its tests: the agent's nine tools and dispatcher (`harness/tools_d5.py`), the geometry they call (`geometry.py`), the replay harness and closed loop (`harness/replay.py`, `harness/closed_loop.py`), the validator (`harness/validator.py`), the model providers (`harness/providers/`), the simulators (`envs/kinsim_lite.py`, `envs/kinsim_room.py`), baselines, metrics and statistics (`metrics/`), tag perception, and the car executor and batch runner (`car/`) |
| `course-project/prompts/` | The system prompt every model received (v3.3) and its room variant |
| `course-project/tools/` | Command-line scripts: replays, closed-loop and car batches, analyses, model servers, camera calibration, the session recorder, the report's numbers |
| `course-project/configs/` | Design values, the car's measurements, the camera calibration, the model providers, the arena (room) files |
| `course-project/ros2_ws/` | ROS 2 packages: `beaconmind_description` (the car's URDF) and `beaconmind_bringup` (launch files) |
| `course-project/docker/` | The `beaconmind-ros` container (ROS 2 Humble) |
| `course-project/firmware/` | The Pico 2 W firmware (`pico/`, with its builder) and the ESP32-CAM firmware (`esp32cam/`) |
| `course-project/evidence/` | What was measured, by task: pre-registration (`M4/M4.T1`), study results (`M4/M4.T16`), real-log replay (`M3/M3.T19`), closed loop on the car (`M3/M3.T18`), calibration, room survey, pilots |
| `course-project/raw-data/` | The raw step logs, compressed, and how to rerun every analysis from them |
| `course-project/report/`, `course-project/slides/` | The report (LaTeX, PDF, generated numbers) and the slide outline |
| `course-project/AGENT-DESIGN.md`, `course-project/plan/` | The agent's design and the task plan |
| `course-project/CONTEXT.md` | The dated project log; the newest entry is the current state |
| `reference/hardware/` | Pin maps, wiring plan and build notes for the car |
| `AGENTS.md` | Rules for anyone, including an AI agent, working in this repository |

## Setup

**1. Python** (3.10 or later; tested with 3.12 on the Spark and 3.13 on macOS). The package has no required
dependencies; the extras pin what the project ran:

```bash
git clone https://github.com/XiaohuiChen-personal/en665715-beaconmind.git && cd en665715-beaconmind
python3 -m venv .venv && . .venv/bin/activate
pip install -e "course-project/beaconmind[dev,metrics,providers]"   # pytest, jsonschema, numpy, scipy, matplotlib, anthropic, openai
# optional, for the factor-graph baseline B1:  pip install "gtsam==4.3.0"
```

**2. Docker** (Linux host; the car, the replays and the batch runner use it). The `beaconmind-ros` container is ROS 2
Humble with the project mounted at `/workspace`:

```bash
docker compose -f course-project/docker/docker-compose.yml up -d --build
mkdir -p ~/.config/beaconmind && echo "ANTHROPIC_API_KEY=<your key>" > ~/.config/beaconmind/secrets.env   # only for Opus
```

The scripts in `course-project/tools/*.sh` start one-off copies of this container (`car_batch.sh`, `replay_run.sh`,
`car.sh`). The micro-ROS agent runs from the public image `microros/micro-ros-agent:humble`.

**3. Models** (exact names; keys in `course-project/configs/providers.json`):

| Arm | Model | Served by | Config key |
| --- | --- | --- | --- |
| Claude Opus 5.5 | `claude-opus-5-5` | Anthropic Messages API (`ANTHROPIC_API_KEY`) | `claude-opus-5-5` |
| Qwen3.8-Flash-Next | `nvidia/Qwen3.8-Flash-Next-NVFP4` | vLLM 0.30.0 on `127.0.0.1:8000`: `bash course-project/tools/serve_qwen38.sh start\|wait\|stop` | `qwen38-flash-xhigh` |
| Gemma 4 26B-A4B | `google/gemma-4-26B-A4B-it` (bf16) | vLLM 0.30.0 on `127.0.0.1:8001`: `bash course-project/tools/serve_gemma4_vllm.sh start\|wait\|stop` | `gemma4-26b` |
| Gemma 4 on Ollama (configured, not used for the reported results) | `gemma4:26b-a4b-it-bf16` | Ollama on `127.0.0.1:11435`: `bash course-project/tools/serve_gemma4.sh start` | `gemma4-26b-ollama` |
| Judge of the agents' notes | `gpt-6.1-sol` | OpenAI Responses API (`OPENAI_API_KEY`), `course-project/tools/study_judge.py` | |

Run one local model server at a time: the Qwen3.8 server alone takes about 97 GB of the Spark's memory.

**4. The car's network and firmware** (only for the real car):
- A 2.4 GHz access point on the host at `10.42.0.1/24` (NetworkManager shared mode), for example
  `sudo nmcli connection add type wifi ifname <wlan> con-name <name> ssid <YOUR_SSID> 802-11-wireless.mode ap
  802-11-wireless.band bg wifi-sec.key-mgmt wpa-psk wifi-sec.psk <YOUR_PASSWORD> ipv4.method shared
  ipv4.addresses 10.42.0.1/24 && sudo nmcli connection up <name>`.
- Pico firmware: copy `course-project/firmware/pico/pico_fusion_k2s/wifi_config.example.h` to `wifi_config.h`, fill it
  in, then `bash course-project/firmware/pico/build.sh` and flash (see its README; it sets the car's address to
  10.42.0.138 by hand).
- Camera firmware: copy `course-project/firmware/esp32cam/bm_cam_v02/wifi_config.h.example` to `wifi_config.h`, then
  `bash course-project/firmware/esp32cam/build.sh bm_cam_v02` and `bash course-project/firmware/esp32cam/flash_app.sh
  bm_cam_v02` (app at `0x10000` only; the board keeps its DOUT bootloader at `0x1000`).

## Run in simulation

**Tests** (about 9 minutes on a laptop; tests that need a model server, the car or GTSAM are skipped):

```bash
cd course-project/beaconmind && PYTHONPATH=src python3 -m pytest -q && cd ../..
```

Expected (a fresh clone with the pinned extras, 2026-12-08): `789 passed, 20 skipped`.

**One closed-loop episode in the simulated room, driven by the coded procedure** (no key, no GPU, about 2 seconds):

```bash
python3 course-project/tools/car_batch.py run --dry-run --policy b2 \
  --world course-project/configs/arenas/real-room.json \
  --scenarios course-project/configs/arenas/real-room-scenarios.json --scenario-ids S1 \
  --initial-pose 2.13,1.31,-78 --episodes 1 --max-range 3.0 --slip-sigma 0.3 \
  --detector-noise course-project/configs/detector_noise.json --dv course-project/configs/dv-real.json \
  --out /tmp/bm-sim-b2
```

Expected output: one line per step (`seed 1 step 12: ... decision=FORWARD_25 executed=FORWARD_25:done ...`), then a
summary ending in

```
Car batch <id> (simulated car, dry run)
status: complete   ...   policy: b2   episodes asked: 1   moves sent: 96   spent: US$0.00
ep01-a1  done    scenario S1  start miss 0.11 m / 7 deg  ended_by DONE (decision) after 53 steps  final pose error 0.01 m / 0 deg (...)
```

**The same with Claude Opus 5.5 choosing every move** (needs `ANTHROPIC_API_KEY`; about US$5 per episode):

```bash
python3 course-project/tools/car_batch.py run --dry-run --policy claude-opus-5-5 --cap-usd 20 \
  --prompt course-project/prompts/robot_system_prompt_v3.3-room.txt \
  --world course-project/configs/arenas/real-room.json \
  --scenarios course-project/configs/arenas/real-room-scenarios.json --scenario-ids S1,S2,S4 \
  --initial-pose 2.13,1.31,-78 --episodes 3 --max-range 3.0 --slip-sigma 0.3 \
  --detector-noise course-project/configs/detector_noise.json --dv course-project/configs/dv-real.json \
  --out /tmp/bm-sim-opus
```

Expected (the logged rehearsal, `opus-real-01-dry`, with the study prompt): each step line shows the model's tool
calls, cost and decision; the summary lists `ep01-a1 done scenario S1 ... ended_by DONE (decision) after 54 steps
final pose error 0.03 m / 1 deg`, and S2 and S4 likewise, with `spent: US$14.51` for the three. A model's moves vary
from run to run.

**Replay of the pre-registered study** (one seed shown; needs the raw data unpacked, see
[`course-project/raw-data/README.md`](course-project/raw-data/README.md), and the model's server or key; it runs in
the `beaconmind-ros` container):

```bash
bash course-project/tools/replay_run.sh --provider claude-opus-5-5 \
  --obslogs course-project/data/main/obslogs/test/drift2 --out course-project/data/main/runs/try-opus \
  --seeds 2000 --max-steps 150 --cap-usd 5 --workers 1
```

The run writes one row per step (tool calls, report, cost) to `seed_2000.jsonl` in the `--out` folder, the rows
`tools/study_analyze.py` reads. `course-project/tools/study_sweep.sh` is the script that ran all 30 seeds for every arm.

## Run on the robot

On the host, from the repository root, with the car powered (motor battery and power bank) and placed in the room:

```bash
bash course-project/tools/car_net.sh agent-start     # micro-ROS agent (UDP 8888); the car joins within about 30 s
bash course-project/tools/car_net.sh relay-start     # camera relay for containers (tmux session bm-cam-relay)
bash course-project/tools/car_net.sh status          # access point, car, camera
bash course-project/tools/car.sh state                # the car's telemetry, the latch, the recorder session
```

In a terminal of its own, keep the STOP program open for the whole session: `bash course-project/tools/car.sh stop-key`
(SPACE stops the car and sets the latch).

Before the first unattended batch, a person runs the stand test and the floor check
([`course-project/evidence/M3/M3.T6/README.md`](course-project/evidence/M3/M3.T6/README.md), section 5) and records
the pass (`car_batch.sh - record-pass --operator <name> --stand-session <s> --floor-session <s> --world <w>`). Then the
closed-loop batch of the report (Opus 5.5, room prompt, starts S1, S2 and S4), inside tmux:

```bash
bash course-project/tools/car_batch.sh opus-real-02 run --policy claude-opus-5-5 --cap-usd 35 \
  --prompt course-project/prompts/robot_system_prompt_v3.3-room.txt \
  --world course-project/configs/arenas/real-room.json \
  --scenarios course-project/configs/arenas/real-room-scenarios.json --scenario-ids S1,S2,S4 \
  --initial-pose <x,y,theta of the car> --episodes 3 --max-range 3.0 --slip-sigma 0.3 \
  --detector-noise course-project/configs/detector_noise.json --dv course-project/configs/dv-real.json
```

The wrapper starts the session recorder (rosbag, camera frames, move logs, agent traces), refuses to start without the
car, camera, agent and a valid pass, locates the car from the tags with a full turn, drives to each start, runs the
episode and measures the end pose with another full turn. Expected summary (the logged run,
`course-project/data/batches/opus-real-02/summary.txt` in the raw data):

```
Car batch 65098a5eafa3 (real car)
world: real-room-plus8-160mm   policy: claude-opus-5-5   episodes asked: 3   moves sent: 578   spent: US$21.87
ep01-a1  done    scenario S1  ... ended_by DONE (decision) after 59 steps  final pose error 0.04 m / 1 deg (...)
ep02-a1  done    scenario S2  ... ended_by DONE (decision) after 64 steps  final pose error 0.08 m / 0 deg (...)
ep03-a1  halted  scenario S4  ... after 132 steps  HALT episode_wall_clock
```

`--policy b2` drives the coded procedure instead (free); `--dry-run` runs the same command on the simulated car.
Stopping: the STOP key (SPACE), `bash course-project/tools/car.sh stop`, or Ctrl+C in the batch's tmux window; any
halt leaves a record, and the operator clears it by name (`car_batch.py clear-halt`, `car.sh clear-latch`) after
looking at the car.

## The agent's tools

The plan was to run the agent under ROSA; the study used a minimal harness with only these nine tools instead,
because ROSA (1.0.10) adds its own 47 tools and about 6,000 input tokens to every call. The tools, their dispatcher and
their refusals are in `course-project/beaconmind/src/beaconmind/harness/tools_d5.py` (geometry in `geometry.py`); the
validator that repeats the move checks before anything runs is `harness/validator.py`. Every tool is single-step
(one observation and the agent's previous report) and returns JSON with a `status`; a refused call returns
`status: error` with a reason and changes nothing.

| Tool | What it does | Inputs → outputs | Safety and validity checks |
| --- | --- | --- | --- |
| `compose_odometry` | Predicts the pose from the odometry increment | pose (x, y, θ), forward, left, Δθ → new pose | Heading wrapped to (−180°, 180°]; a reported pose that differs from the tool's is counted as a state violation |
| `gate_detection` | Associates one detection with candidate beacons | pose, detection index, candidate labels → the detection's map point; per candidate: predicted range and bearing, residuals, `in_gate`, `revisit` | Refuses labels not in the previous report's map; gate 0.30 m / 15°, widened with travel and turns since the last fix, capped at 0.60 m / 30° |
| `fix_pose` | Corrects the pose from matched beacons | prior pose, matches (detection, beacon) → full fix (2 or more matches: x, y, θ, residual, σ) or a position-only fix | Refuses beacons that are not confirmed or are suspect; returns `well_conditioned`, `within_prior_gate`, `relocalisation_ok`, `heading_safe` |
| `map_point` | Places a new detection in the map frame | pose, detection index → x, y | The index must name a detection of this observation; a new beacon starts tentative |
| `update_beacon` | Refines a tentative beacon | pose, detection index, beacon → running-mean x, y, observation count, baseline | Refuses confirmed beacons (frozen anchors) and unknown labels; confirmation needs 2 views over a 0.40 m baseline |
| `predict_observation` | Range and bearing to a navigation target | pose, beacon label or point → range, bearing, `near_blocked` | `near_blocked` when the target lies within 30° of the heading of the last contact |
| `exploration_summary` | Ranks directions for the next exploration leg | pose → distance to the nearest scan point, `new_place`; twelve 30° sectors with blocked flag, leg length, score, turns | `new_place` only beyond 0.5 m from every scan point; legs of 0 to 3 moves, bounded by mapped beacons used as wall proxies |
| `move` | Executes one bounded move | `FORWARD_25`, `FORWARD_10`, `BACKWARD_10`, `TURN_LEFT_30` or `TURN_RIGHT_30` → result (done, stalled, bumped, timeout, link_lost, refused) and reason | Refused: any other action, a second move in one step, any move while the latch is set, a move the safety flags forbid, any move in replay; the validator also refuses on an error status and beyond the step budget |
| `emergency_stop` | Stops the car and sets the latch | reason → status, latched | The latch holds until an operator clears it; the validator also latches after two consecutive contacts or errors, a lost link, a Pico reboot or an external latch file |

Below the tools, the Pico firmware has its own watchdog and stall cut-off, and the host's batch runner checks every
move against the room's walls before sending it.

## Experiments: data, analysis and reruns

- **Raw data:** [`course-project/raw-data/`](course-project/raw-data) holds every step log of the study, the real-car
  batches, the real-log replays and the closed loop (15 MB compressed, text only), with SHA-256 checksums.
- **Analysis scripts:** `course-project/tools/study_analyze.py` (the pre-registered tests),
  `course-project/tools/real_replay.py analyze` (the real-log replay),
  `course-project/evidence/M3/M3.T18/closed-loop-2026-11-29/closed_loop_car.py` (the closed loop on the car),
  `course-project/evidence/M4/M4.T16/make_figures.py` (study figures) and `course-project/tools/report_assets.py`
  (every number, table and figure of the report, from the analyses' outputs in `course-project/evidence/`).
- **Rerun them:** [`course-project/raw-data/README.md`](course-project/raw-data/README.md) gives the commands and the
  expected output; on 2026-12-08 all three analyses were rerun from these archives in a fresh clone and matched the
  committed outputs.
- **Pre-registration:** [`course-project/evidence/M4/M4.T1/prereg.md`](course-project/evidence/M4/M4.T1/prereg.md),
  frozen by file hash before the held-out runs (`python3 course-project/tools/prereg_freeze.py --verify`).

## Secrets

No network name, Wi-Fi password, API key, full MAC address or tailnet address is in this repository. `wifi_config.h`
(both boards) and `secrets*.env` are in `.gitignore`; the tracked `wifi_config.example.h` and `wifi_config.h.example`
files hold placeholders. The API key reaches the containers only through `~/.config/beaconmind/secrets.env`.

## Generative-AI disclosure

Generative AI did most of the drafting, coding and running in this project, under Xiaohui Chen's direction.

- **Claude Opus 5.5** (Anthropic; through Cursor and Claude Code): the design documents and the system prompt, the
  simulator, harness, baselines, metrics and analysis code, the pre-registration, the pilot and the study runs, the
  real-car batches and replays, the Pico firmware's Wi-Fi, safety and diagnostics code (Assignments 7 and 8) and its
  static-address change, the closed-loop analysis, the report's later revisions, and this README.
- **Claude Fable 5.2** (through Claude Code): the camera-calibration records, tag perception, the car executor, the
  room simulator and the closed loop, the rewrite of the report, the script that generates the report's numbers, and
  the slide outline.
- **Claude Fable 5.1**: the first Related Works section of the report and its references.
- **Grok 4.7** (through Cursor): the early package (schemas, configuration files, the geometry port and its tests, the
  first camera sketch, the ROS 2 container, latency probes).
- **GPT-5.6 Sol** (through Cursor): early comparison of project ideas.
- Fresh AI reviewer agents checked the code, the pre-registration, the analysis and the report; their findings are in
  the `REVIEW.md` files. Claude Opus 5.5, Qwen3.8-Flash-Next and Gemma 4 26B are also the systems under test, as is
  Claude Fable 5.2 in a simulated closed-loop episode, and GPT-6.1 Sol scored the agents' notes.

Files carry an `AI-assisted:` line naming the model and what it did. The Pico firmware builds on the course's lab
firmware (the instructor's guide, Modules 4 to 8). Xiaohui Chen chose the question, the models and the scope, placed
the car and took the physical measurements, and is accountable for everything submitted.
