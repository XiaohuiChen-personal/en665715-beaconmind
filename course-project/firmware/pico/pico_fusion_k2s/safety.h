#ifndef SAFETY_H
#define SAFETY_H

// ADDED for Xiaohui Chen's car (2026-10-17; AI-assisted: Claude Opus 5.5 via Claude Code): Build A safety and
// diagnostics (assignments/assignment7/evidence/precheck-notes.md). With the AA pack sagging under two motors, the
// Pico sometimes reset and sometimes hung with the motors still running. These functions make a hang reboot the chip
// (watchdog), make a crash switch the motors off and reboot, and report after each boot why the chip restarted.

#include <stdbool.h>
#include <stdint.h>

// Why the chip started this time (from the watchdog REASON / scratch registers, POWMAN CHIP_RESET and the boot type).
enum {
    BOOT_POWER_ON = 1,   // normal power-up (battery switch, USB plug)
    BOOT_BROWNOUT = 2,   // the core-supply brown-out detector reset the chip
    BOOT_RUN_PIN = 3,    // RUN pin pulled low
    BOOT_HANG = 4,       // the armed watchdog expired: the main loop stopped (a hang)
    BOOT_FAULT = 5,      // a HardFault: the handler switched the motors off, then the watchdog rebooted
    BOOT_EXIT = 6,       // main() returned or panic(): motors off, reboot requested
    BOOT_REBOOT = 7,     // another software reboot
    BOOT_FLASHED = 8,    // first boot after a UF2 flash
    BOOT_OTHER = 9,
};

// Where the program was (written before each step that can block). It survives a watchdog reboot, so the boot
// report also says where a hang happened.
enum {
    PH_BOOT = 1, PH_WIFI_INIT = 2, PH_WIFI_JOIN = 3, PH_IMU_INIT = 4, PH_AGENT_WAIT = 5, PH_ENTITIES = 6,
    PH_SPIN = 10, PH_DRIVE = 11, PH_STATUS_PUB = 12, PH_TICKS_PUB = 13, PH_IMU_READ = 14, PH_IMU_PUB = 15, PH_LOG = 16,
    PH_VSYS = 17,   // Build D (2026-10-18): the VSYS read (diag.c), which holds the cyw43 lock
    // Build G (2026-10-20): the Wi-Fi supervisor (wifi_link.c) and the micro-ROS session supervisor (pico_odometry.c)
    PH_WIFI_SUPERVISE = 18,   // link-status poll, leave / join requests, re-applying radio settings after a join
    PH_RADIO_POLL = 19,       // one RSSI / BSSID / channel query
    PH_WIFI_SCAN = 20,        // the node scan before each join (WIFI_PIN_BSSID builds only)
    PH_SESSION = 21,          // creating or destroying the micro-ROS session and entities
    PH_PING = 22,             // rmw_uros_ping_agent
    PH_TIME_SYNC = 23,        // rmw_uros_sync_session
    // ADDED for Build J (2026-10-24; AI-assisted: Claude Opus 5.5 via Claude Code)
    PH_RADIO_CFG = 24,        // the radio set-up at boot (event mask, power saving, read-backs; wifi_link_init)
};

// Build G: the watchdog runs with a long timeout while the Wi-Fi link or the micro-ROS session is being (re)made, where
// a single call can block for seconds (micro-ROS session creation retries for up to ~10 s; RP2350 maximum ~16.7 s), and
// with the short one while connected and driving.
#define WATCHDOG_RUN_MS 2000
#define WATCHDOG_CONNECT_MS 16000
// ADDED for Build G.1 (2026-10-21; AI-assisted: Claude Opus 5.5 via Claude Code): the main-loop watchdog while parked
// (not driving, no /pico/cmd_vel for 1 s). Each cyw43 send waits up to 1 s for the radio's credits (cyw43_ll.c,
// cyw43_sdpcm_send_common), so a congested channel can hold one pass for 2-3 s: twice on 2026-10-21 that rebooted a
// parked car (boot 1415) and cost 20-34 s offline. The motors do not depend on it: the 600 ms deadman timer stops them.
#define WATCHDOG_PARKED_MS 8000

// Call first in main(). Classifies this boot and starts the breadcrumb. Returns BOOT_*.
int safety_boot(void);
// 1000 + 100 * boot kind + the last phase before the reset (0 if unknown); published on /pico/drive/status.
int32_t safety_boot_report(void);
// Build D: the raw POWMAN CHIP_RESET and WATCHDOG REASON registers read at boot, and the previous HardFault's stacked
// PC, stacked LR and CFSR (all 0 when this boot did not follow a HardFault).
void safety_boot_details(uint32_t *chip_reset, uint32_t *watchdog_reason, uint32_t fault[3]);
// True for boots after which motion must wait for one zero command (anything but a normal power-up or a flash).
bool safety_boot_was_abnormal(void);
// Build G: the boot report of the boot before this one (0 if unknown, e.g. after a power-up), kept in RAM that a
// watchdog reboot leaves alone, so a chain of reboots (a fault, then a failed join) keeps the first cause.
int32_t safety_prev_boot_report(void);
// Record the current phase (one register write).
void safety_phase(uint32_t phase);
// Arm (or re-arm with a new timeout) the hardware watchdog, and feed it (every loop pass).
// CHANGED for Build G: takes the timeout (WATCHDOG_RUN_MS or WATCHDOG_CONNECT_MS) and may be called again to switch.
void safety_watchdog_arm(uint32_t timeout_ms);
void safety_watchdog_feed(void);
// ADDED for Build J (2026-10-24; AI-assisted: Claude Opus 5.5 via Claude Code): the timeout armed last (0 = not armed
// yet), for the radio guard counter (wifi_link.c: no blocking radio call may run under the 2 s run watchdog).
uint32_t safety_watchdog_timeout_ms(void);

#endif
