# Raw experiment data

The step-by-step logs behind every result of the project, compressed (15 MB here, about 400 MB unpacked). The
analysis outputs computed from them are already in `course-project/evidence/`, and the report's tables and figures are
generated from those outputs; with these archives the analyses themselves can be run again. Everything is text (JSON,
JSONL, logs): no camera frames, rosbags or video, which stay off the repository (size, and a person in some frames).

| Archive | Unpacks to `course-project/data/` | What it holds | Used by |
| --- | --- | --- | --- |
| `study-sim.tar.xz` | `main/` | The pre-registered simulated study: the observation logs of the 30 held-out seeds (`obslogs/test/drift2`), the factor-graph baseline B1 (`b1/`), every arm's per-step run rows with tool calls and reports (`runs/drift2/<arm>/`), the judge's scores (`judge/`) and the gate runs | `tools/study_analyze.py` → `evidence/M4/M4.T16/` → the report's study tables and figures |
| `real-log-replay.tar.xz` | `real-replay/` | The real car's logs converted to observation logs (`real-2026-11-25/obslogs`), and every arm's replay rows (`runs-trim/`, the fields the analysis reads; `runs/`, full rows of the Opus and procedure folders) | `tools/real_replay.py analyze` → `evidence/M3/M3.T19/real-2026-11-25/` → the report's real-car table and figure |
| `car-batches.tar.xz` | `batches/` | Every real-car batch (coded procedure `b2-real-*`, Opus `opus-real-01`, `opus-real-02`) and its simulated rehearsals (`*-dry*`): manifest, summary, per-step rows, the simulated or real backend's steps, the spend ledger | the replay and the closed-loop analysis |
| `car-sessions-closed-loop.tar.xz` | `real/<session>/` | The R2 recorder's text records of the three closed-loop sessions: every move the batch sent and its result (`moves/`), the micro-ROS agent, camera and ping logs (`logs/`), session metadata (`meta/`) | `evidence/M3/M3.T18/closed-loop-2026-11-29/closed_loop_car.py` (moves, Pico boots and sessions) |
| `closed-loop-sim.tar.xz` | `closed-loop/` | The simulated closed-loop episodes of 2026-11-18 (Opus 5.5, Fable 5.2, the coded procedure) | `evidence/M2/M2.T7/` |

SHA-256 (`shasum -a 256 course-project/raw-data/*.tar.xz`):

```
4bfa36b543a77b3bd1d8c07ecf56cfa0f4aed8198d0d59ccf54c3c70ca65bd9d  car-batches.tar.xz
5e6e4ec9bd8fbc53599ea0709bb663b7d74a461a6bc001fe37e7909b7cc10201  car-sessions-closed-loop.tar.xz
4ad6d58eb292fb0a2e8988acbe90a5dc9f881f85995f0e120e696e0f18ae8c7b  closed-loop-sim.tar.xz
3a0b8374f5175492b5613b338364df00074528784f2380806cb248db99c0ef80  real-log-replay.tar.xz
749f262f1b8c3461b5680de8a872fd30043e8f7664b3856d9dc2f1b69546f702  study-sim.tar.xz
```

## Rerun the analyses

From the repository root, with Python 3.10 or later and `numpy`, `scipy` and `matplotlib`
(`pip install numpy scipy matplotlib`). No API key, GPU or car is needed: the analyses read the logs.

```bash
mkdir -p course-project/data
for f in course-project/raw-data/*.tar.xz; do tar -xJf "$f" -C course-project/data; done
```

**1. The pre-registered simulated study** (under a minute):

```bash
python3 course-project/tools/study_analyze.py --study course-project/data/main \
  --obs obslogs/test/drift2 --b1 b1/test/drift2 --runs runs/drift2 \
  --arms claude-opus-5-5,qwen38-flash-xhigh,gemma4-26b --seeds 2000-2029 \
  --prereg course-project/evidence/M4/M4.T1/prereg.json --evidence /tmp/bm-study
```

Expected: exit status 0; the printed summary ends with each arm's median trajectory error (cm),
`"claude-opus-5-5": 12.06, "qwen38-flash-xhigh": 11.92, "gemma4-26b": 69.33`. `/tmp/bm-study/study_per_seed.csv` is
byte-identical to `course-project/evidence/M4/M4.T16/study_per_seed.csv`, and `study_summary.json` has the same tests,
p-values, intervals and effect sizes (H1: Opus −2.83 cm [−4.93, −0.75], Holm p 0.0025; Qwen3.8 −4.00 cm [−6.06, −1.85],
Holm p 7.2 × 10⁻⁵); only the recorded library versions and the last digit of a few skewness values can differ with
other numpy and scipy versions (checked 2026-12-08). Add `--report course-project/report` to redraw
`report/figures/fig_study.{pdf,png}`; `python3 course-project/evidence/M4/M4.T16/make_figures.py` draws the other two
study figures from the same outputs.

**2. The real-log replay** (seconds; run from `course-project/`, in bash or zsh):

```bash
mkdir -p /tmp/bm-real
cd course-project
args=(); for d in data/real-replay/real-2026-11-25/runs-trim/*; do b=$(basename "$d"); args+=(--run "${b%%+*}=$d"); done
python3 tools/real_replay.py analyze --obslogs data/real-replay/real-2026-11-25/obslogs "${args[@]}" --out /tmp/bm-real/result
cd ..
```

Expected: `/tmp/bm-real/result.md` starts with the end-circle table, medians over 8 episodes: B0 38.2, B2 7.9,
procedure 7.9, claude-opus-5-5 7.7, qwen38-flash-xhigh 7.5, gemma4-26b 83.5 cm; `result.json` equals
`course-project/evidence/M3/M3.T19/real-2026-11-25/result.json` except its `created` time and its folder paths (the
table's arms are listed in the order of the `--run` folders).

**3. The closed loop on the car** (under a minute):

```bash
mkdir -p /tmp/bm-closed
python3 course-project/evidence/M3/M3.T18/closed-loop-2026-11-29/closed_loop_car.py \
  --data course-project/data --out /tmp/bm-closed/result
```

Expected: `/tmp/bm-closed/result.json` equals `course-project/evidence/M3/M3.T18/closed-loop-2026-11-29/result.json`
except its `created` time (room-prompt set: S1 DONE after 59 steps, 7.2 cm from the end circle; S2 DONE after 64 steps,
4.3 cm; S4 halted at the 60-minute episode cap after 132 steps).

**4. The report's numbers, tables and figures** from those outputs:

```bash
python3 course-project/tools/report_assets.py            # rewrites course-project/report/generated/
python3 course-project/tools/report_assets.py --check    # prints "assets: up to date"
cd course-project/report && latexmk -pdf -interaction=nonstopmode -halt-on-error Chen-Project-Report.tex
```

`course-project/report/generated/MANIFEST.txt` names the evidence file and field behind every number in the report.

**What is not here.** Running the models again (rather than the analyses) needs the model servers and an API key: see
the main README, "Run in simulation". The camera frames and rosbags of the car sessions stay on the host.

AI-assisted: Claude Opus 5.5 via Claude Code, 2026-12-08: packed these archives from the project's data folders
(after a scan for keys, passwords, network names and full MAC addresses), reran the three analyses against the
committed outputs (in the working tree and in a fresh clone), and wrote this README.
