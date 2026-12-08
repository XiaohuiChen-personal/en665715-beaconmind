#ifndef DIAG_H
#define DIAG_H

// ADDED for Xiaohui Chen's car (2026-10-18; AI-assisted: Claude Opus 5.5 via Claude Code): Build D diagnostics, on top
// of Build A (safety.c). The Pico kept dying while the motors ran, also on USB power, and the battery-side
// measurements alone could not say why. Build D measures, inside the Pico: its own supply (VSYS), how long each step
// of the main loop takes, and (with encoders.c, drive_control.c, safety.c) the encoder edges, the applied duties and
// a HardFault's address. pico_odometry.c sends these after the two wheel totals in every /pico/wheel_ticks message
// (the micro-ROS library allows only 3 publishers, all in use; odometry_node.py and run_logger.py read data[0] and
// data[1] only), so the last message before a crash is a black box. tools/diag_run.py decodes them.

#include <stdint.h>

// The timed steps of the main loop (worst case per window).
// Build G (2026-10-20): DIAG_STEP_RADIO times the Wi-Fi chip queries of wifi_link.c (RSSI, BSSID, channel, joins), each
// a blocking SPI round trip that can take up to 1 s (CYW43_IOCTL_TIMEOUT_US).
enum { DIAG_STEP_LOOP, DIAG_STEP_SPIN, DIAG_STEP_PUB, DIAG_STEP_IMU, DIAG_STEP_LOG, DIAG_STEP_RADIO, DIAG_STEPS };
// Two windows: since the last /pico/wheel_ticks message (20 ms) and since the last serial log line (1 s).
enum { DIAG_WIN_TICKS, DIAG_WIN_LOG, DIAG_WINS };

void diag_init(void);
// Read VSYS (the Pico's own supply, after the AMS1117 on battery or the USB diode on USB) into both windows.
void diag_sample_vsys(void);
// Record how long one step took, in microseconds, into both windows.
void diag_step(int step, uint32_t us);
// Window results; a window with no VSYS sample reports the last sample.
int32_t diag_vsys_min_mv(int win);
int32_t diag_vsys_max_mv(int win);
uint32_t diag_step_max_us(int win, int step);
// Start a new window.
void diag_reset(int win);

#endif
