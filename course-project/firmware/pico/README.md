# Pico 2 W firmware: Build K2s, the firmware the car ran

`pico_fusion_k2s/` is the complete source of the firmware on the car's Raspberry Pi Pico 2 W during every real-car
run of this project: image `buildK2s_b5ab4159` (flashed 2026-11-25, before the closed-loop episodes; the coded-procedure
episodes ran on `buildK2a_d485d7ab`, the same source without `static-ip.patch`). It runs micro-ROS over Wi-Fi and is
the robot side of the system: wheel encoders, IMU, motor driver, bounded drive commands, the watchdog and the stall
cut-off. The agent, its tools, the validator and the bounded moves (`tools/car_move.py`, `beaconmind/car/`) run on the
host and talk to it over ROS 2.

**Where it comes from.**
- The course's lab firmware (instructor's guide, Modules 4 to 8): the guide's `pico_fusion.c` behaviour (topics, message
  types, 50 Hz rate, IMU uncertainty handling) and its drivers (`tb6612.c`, `encoders.c`, `bno055.c`,
  `drive_control.c`, `microros_time.c`, `lwipopts.h`, `pico_sdk_import.cmake`). Files without an `ADDED` header are the
  instructor's, as adapted in the labs.
- The author's changes for Assignments 7 and 8 (Builds A to K2), each marked in the source with `ADDED`, `PORTED` or
  `CHANGED` and the date: the Wi-Fi supervisor and session tolerance (`wifi_link.c`, `wifi_events.c`), roaming between
  mesh nodes (`wifi_roam.c`), the UDP transport (`picow_udp_transport.c`), safety and diagnostics (`safety.c`, `diag.c`).
- The project's one change, `static-ip.patch` (2026-11-25, already applied to `wifi_link.c`): the car's access point
  let the DHCP lease expire after 60 minutes, so the firmware sets its address by hand (10.42.0.138/24, gateway
  10.42.0.1) before every join. On another network, edit `use_static_address()` in `wifi_link.c`, or undo the patch with
  `patch -R -p1 < static-ip.patch` run inside a folder that has `baseline/` and `static/` copies (the paths in its header).
- Publishing note: these sources were kept in the private course repository until 2026-12-08, when Xiaohui Chen
  decided to publish them for the course's code submission. Room names were removed from one comment in
  `wifi_roam.h` (marked `REDACTED`); nothing else was changed. `wifi_config.h` (network name, password, agent address)
  is not in the repository.

**Build** (Linux host with Docker; tested on the DGX Spark on 2026-12-08, where it reproduced the car's image apart from
the compiled-in build date: same size, 5 bytes differ):

```bash
cp course-project/firmware/pico/pico_fusion_k2s/wifi_config.example.h \
   course-project/firmware/pico/pico_fusion_k2s/wifi_config.h      # fill in WIFI_SSID, WIFI_PASSWORD, ROS_AGENT_IP
bash course-project/firmware/pico/build.sh
```

`build.sh` builds the `pico-microros-builder` image from `micro-ros-builder/.devcontainer/Dockerfile` (the instructor's
builder: ROS 2 Humble, pico-sdk and micro_ros_setup at pinned commits) if it is missing, builds `libmicroros.a` for
the RP2350 with `micro-ros-builder/build-library.sh` (3 publishers, as `colcon.meta` sets), and compiles with the
car's flags `WIFI_SESSION_TOLERANCE=1 WIFI_ROAM_MODE=1`. Expected last lines:

```
[100%] Built target pico_fusion
variant: WIFI_SESSION_TOLERANCE=1 WIFI_ROAM_MODE=1
<sha256>  build/pico_fusion.uf2
```

**Flash.** Hardware rule first: **USB and VSYS must never be live together** (there is no Schottky diode in the kit):
remove the jumper from the AMS1117 `OUT` to Pico pin 39 before connecting a USB cable. Then hold BOOTSEL while plugging
the Pico in and copy `pico_fusion_k2s/build/pico_fusion.uf2` onto the `RP2350` drive; the board restarts into the new
firmware. Put the jumper back only after the USB cable is out.

**Check.** With the micro-ROS agent running on the host (`bash course-project/tools/car_net.sh agent-start`), the car
joins within about 30 s; `bash course-project/tools/car.sh state` then prints the car's state from its telemetry,
with the latch and the active recorder session.

`micro-ros-builder/` is the instructor's Module 5 builder, unchanged except the library's output folder in
`build-library.sh` (marked `CHANGED`).

AI-assisted: Claude Opus 5.5 via Claude Code, 2026-12-08: assembled this folder from the K2s build tree on the Spark
and the private course repository, wrote `build.sh` and this README, and ran the build test above.
