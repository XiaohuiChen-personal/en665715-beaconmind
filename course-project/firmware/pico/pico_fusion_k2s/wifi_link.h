#ifndef WIFI_LINK_H
#define WIFI_LINK_H

// ADDED for Build G (2026-10-20; AI-assisted: Claude Opus 5.5 via Claude Code): Wi-Fi link supervision and radio
// diagnostics, from reports/Seamless WiFi mesh roaming for Pico.md (its items 1, 3, 4 and 5). On the home mesh the
// Pico's messages were held for up to 2 s, one link was lost for good and one boot never joined
// (assignments/assignment7/evidence/new-motor-bench-2026-10-20.md). The SDK 2.3.1 driver (cyw43-driver v1.1.1) joins
// once and never rejoins after a disassociation, hides the radio's own roams, and leaves interference mitigation at
// AUTO_NOISE. This module: sets the radio up (power saving off, interference mode, optional roaming off), joins
// without blocking, watches the link and rejoins with back-off, and reads RSSI / BSSID / channel at about 1 Hz.

#include <stdbool.h>
#include <stdint.h>

#include "wifi_config.h"   // first, so its home-network settings (WIFI_PIN_BSSID, WIFI_PIN_NODE) override the defaults

// Interference mitigation written at start-up: 0 NONE, 1 NON_WLAN, 2 WLAN_MANUAL, 3 WLAN_AUTO, 4 WLAN_AUTO_W_NOISE
// (the firmware default). -1 leaves the default. AUTO per pico-sdk issue #2835 (2026-10-20); NONE per cyw43-driver
// PR #151 (an RC car on two Pico 2 W boards).
#ifndef WIFI_INTERFERENCE_MODE
#define WIFI_INTERFERENCE_MODE 3
#endif
// 1: scan at each join, join one node of WIFI_SSID by BSSID and channel, and switch the radio's own roaming off
// (roam_off = 1), so the car stays on that node. 0 (default): join by SSID and leave firmware roaming on (report item 5).
#ifndef WIFI_PIN_BSSID
#define WIFI_PIN_BSSID 0
#endif
// The node to pin to: the last three bytes of its BSSID, 0xDDEEFF as /pico/wheel_ticks field 30 shows it. 0 (default):
// the strongest node at each join. If the node is not heard, its join fails, or it drops the car within 30 s, 3 times in
// a row, the next join takes the strongest node, so the car is never left off the network (it then stays there until
// that link is lost: roaming is off); the join after that tries the pinned node again.
// Set both in wifi_config.h (not committed), not here. Build G.1 (2026-10-21): the eero at the car's usual floor area.
#ifndef WIFI_PIN_NODE
#define WIFI_PIN_NODE 0
#endif
// Give up and reboot (main() returns; safety.c _exit) after this long without a link.
#define WIFI_REBOOT_AFTER_MS 90000
// ADDED for Build J (2026-10-24; AI-assisted: Claude Opus 5.5 via Claude Code; reference/hardware/
// wifi-roaming-design-2026-10-23.md, section 4.3). 1 (Build J1): the micro-ROS session rides through delivery stalls and
// Wi-Fi rejoins (pico_odometry.c), a lost link waits for the wheels to stop before the blocking leave and join, and the
// long watchdog covers every radio step that can block. 0 (Build J0): Build I behaviour, with Build J's observation
// (event tap, transport counters, read-backs, layout 6). Set by CMake (-DWIFI_SESSION_TOLERANCE=0/1, build-firmware.sh).
#ifndef WIFI_SESSION_TOLERANCE
#define WIFI_SESSION_TOLERANCE 1
#endif
// ADDED for Build J2 (2026-10-24; AI-assisted: Claude Opus 5.5 via Claude Code; design section 4.4). 0 (J0, J1): the
// home settings decide (WIFI_PIN_BSSID pins the car to WIFI_PIN_NODE with the chip's roaming off). 1 (J2): no pin; the
// chip's own roam engine is on with emergency-only settings (WIFI_ROAM_TRIGGER_DBM, WIFI_ROAM_DELTA_DB) so it recovers
// from a dead or very weak node even while driving, and the host picks the node at every join from the scan (wifi_roam.c:
// RSSI plus a per-node prior and service record; WIFI_PIN_NODE becomes a small preference). Set by CMake
// (-DWIFI_ROAM_MODE=1, build-firmware.sh); needs J1's session tolerance.
#ifndef WIFI_ROAM_MODE
#define WIFI_ROAM_MODE 0
#endif
#if WIFI_ROAM_MODE >= 1 && !WIFI_SESSION_TOLERANCE
#error "WIFI_ROAM_MODE 1 (Build J2) needs WIFI_SESSION_TOLERANCE 1 (Build J1)"
#endif
// J2's chip roam settings: roam below -78 dBm (a -70 trigger would keep the chip scanning at the floor spot, which reads
// -58 to -77; design review must-fix), only to a node 10 dB better, scanning every 10 s while below the trigger.
#ifndef WIFI_ROAM_TRIGGER_DBM
#define WIFI_ROAM_TRIGGER_DBM (-78)
#endif
#ifndef WIFI_ROAM_DELTA_DB
#define WIFI_ROAM_DELTA_DB 10
#endif
#ifndef WIFI_ROAM_SCAN_PERIOD_S
#define WIFI_ROAM_SCAN_PERIOD_S 10
#endif

// Build J2 (review FIXCHECK-J2-R1): every pass, how long before the main loop rebuilds the session for silence
// (UINT32_MAX while no session is up). A J2 grace ends early when the host path would no longer make it in time.
void wifi_link_set_session_left_ms(uint32_t ms);

// After cyw43_arch_init() and cyw43_arch_enable_sta_mode(): radio settings and their read-back, then the first join.
void wifi_link_init(void);
// Every main-loop pass. Polls the link status (no radio call) and, only on transitions, leaves / joins / re-applies
// the radio settings. Returns true while the link is up (associated, with an IP address).
// CHANGED for Build J: motors_idle (the drive status is not DRIVING); in J1 builds a lost link's leave and every join
// wait for it.
bool wifi_link_update(uint32_t now_ms, bool motors_idle);
// Build J: true while the link is not up or in its grace period (the main loop then keeps the long watchdog).
bool wifi_link_busy(void);
// Build J: radio evidence that the association may be dead (2 not-associated BSSID reads in a row, or 3 radio queries
// in a row that failed); the session supervisor forces a rejoin only with it (J1).
bool wifi_link_radio_evidence(void);
// Build J: blocking radio calls made while the car was being driven (design rule 4.1.2: must read 0). The main loop
// reports the drive state every pass (verify NEW-2: the callee's own 16 s arm cannot be the test).
uint32_t wifi_link_radio_guard(void);
void wifi_link_set_driving(bool driving);
// Build J1 (verify J-TEL-3): back to the normal poll rate at once (the session is active again).
void wifi_link_poll_normal(uint32_t now_ms);
// True once the link has been down for WIFI_REBOOT_AFTER_MS.
bool wifi_link_gave_up(void);
// Treat the link as lost and rejoin (the session supervisor calls this when the agent stays silent although the driver
// says "up": a zombie link). Does nothing unless the link is up.
void wifi_link_force_rejoin(uint32_t now_ms, const char *why);
// At most one radio query per call, rotating RSSI, BSSID and channel, so each is about 1 s old at most. Call once per
// main-loop pass with parked = true only while the motors cannot be driven (each query is a blocking radio call that
// can stall the loop for a second or more); does nothing while the link is down. A BSSID change without a link loss
// (a roam inside the radio) is counted and answered with a gratuitous ARP; a run of all-zero BSSID reads ends the link.
// Each query runs under the long watchdog (WATCHDOG_CONNECT_MS; one query plus a credit stall can take ~2 s), which is
// set back to watchdog_after_ms afterwards (review G2-WDG-1).
// CHANGED for Build J: slow = one query per 1.5 s instead of 333 ms (J1, while the session is quiet; the caller also
// passes parked = false within 1 s of a bus-credit timeout, design 4.3).
void wifi_link_poll_radio(uint32_t now_ms, bool parked, uint32_t watchdog_after_ms, bool slow);

// Values for the /pico/wheel_ticks black box (0 when not yet known).
int32_t wifi_link_rssi_dbm(void);
int32_t wifi_link_bssid_low(void);        // the BSSID's last three bytes, 0xDDEEFF
int32_t wifi_link_channel(void);
uint32_t wifi_link_joins(void);           // successful joins since boot (each one forces a new micro-ROS session)
uint32_t wifi_link_join_failures(void);
uint32_t wifi_link_losses(void);          // link up -> down transitions
uint32_t wifi_link_bssid_changes(void);   // node changes the radio made by itself while the link stayed up
uint32_t wifi_link_last_join_ms(void);    // how long the last successful join took
int32_t wifi_link_interference_mode(void);  // read back from the radio (-1 if the read failed)
int32_t wifi_link_roam_off(void);
int32_t wifi_link_roam_trigger_dbm(void);
// ADDED for Build J: more read-backs (-1 if the read failed) and lwIP's link changes
int32_t wifi_link_roam_delta(void);
int32_t wifi_link_roam_scan_period(void);
int32_t wifi_link_pm(void);                // power-save mode read back: 0 off, 1 max, 2 fast (PM2)
int32_t wifi_link_roam_events(void);       // 1 the chip reports ROAM (event 19), 0 not, -1 unread, -2 mask not valid
uint32_t wifi_link_netif_downs(void);
uint32_t wifi_link_netif_ups(void);
int32_t wifi_link_state_code(void);        // 0 back-off, 1 joining, 2 up, 3 grace, 4 lost (waiting for the wheels)
// ADDED for Build J2 (telemetry layout 7; 0 in J0/J1)
uint32_t wifi_link_chip_roams(void);        // ROAM events with status 0 (the chip moved the car to another node)
uint32_t wifi_link_gratuitous_arps(void);
uint32_t wifi_link_grace_extensions(void);  // graces held open because the chip was roaming
uint32_t wifi_link_settings_drift(void);    // chip roam settings found changed and written again
uint32_t wifi_link_settings_checks(void);
bool wifi_link_roam_settings_ok(void);      // the last read-back matched what J2 asked for
int32_t wifi_link_join_choice(void);        // the node the last host join chose (low 24 bits), 0 = by SSID
int32_t wifi_link_join_margin_db(void);     // its score lead over the runner-up
uint32_t wifi_link_join_heard(void);        // our nodes heard in that join's scan
uint32_t wifi_link_host_joins(void);        // host joins that chose a node by score

#endif
