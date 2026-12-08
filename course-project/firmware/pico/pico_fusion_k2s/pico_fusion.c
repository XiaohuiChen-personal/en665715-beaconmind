// Module 8 firmware for Xiaohui Chen's car: Build K = the car's Build J2 (assignments/assignment7/.../pico_odometry,
// buildJ2_b4298742) with the instructor's Module 8 pico_fusion.c behaviour ported in (sensor-fusion-source-files.html).
// PORTED for Build K (2026-10-25; AI-assisted: Claude Opus 5.5 via Claude Code), per AGENTS.md section 5 "Car firmware
// for labs": the guide's topics, message types, 50 Hz rate, IMU uncertainty handling and console lines are kept as the
// guide gives them; the car's Wi-Fi supervisor, session tolerance, roaming, safety, diagnostics and drive layer are J2's.
//
// From the guide's header (instructor's pico_fusion.c):
// Publishes   /pico/wheel_ticks   std_msgs/Int32MultiArray  [left, right] counts, 50 Hz
//                                 (this car: followed by the diagnostic fields TK_* below)
//             /pico/imu/data      sensor_msgs/Imu           orientation, gyro, accel, 50 Hz
//             /pico/drive/status  std_msgs/Int32            0 stopped, 1 driving, 2 timeout
// Subscribes  /pico/cmd_vel       geometry_msgs/Twist       drive command
//             /pico/imu/std       std_msgs/Float32MultiArray
//                                 [orientation_deg, gyro_rad_s, accel_m_s2] uncertainty
//                                 (this car: optional 4th and 5th values, the drive map; see imu_std_callback)
// /pico/imu/data replaces J2's /pico/imu/heading: the Module 5 micro-ROS library allows 3 publishers and 2 subscriptions.

#include <math.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>

#include "hardware/structs/sio.h"
#include "pico/cyw43_arch.h"
#include "pico/stdlib.h"
#include "pico/unique_id.h"

#include "geometry_msgs/msg/twist.h"
#include "rcl/rcl.h"
#include "rcl/error_handling.h"
#include "rclc/executor.h"
#include "rclc/rclc.h"
#include "rmw_microros/rmw_microros.h"
#include "sensor_msgs/msg/imu.h"
#include "std_msgs/msg/float32_multi_array.h"
#include "std_msgs/msg/int32.h"
#include "std_msgs/msg/int32_multi_array.h"

#include "bno055.h"
#include "diag.h"
#include "drive_control.h"
#include "encoders.h"
#include "picow_udp_transport.h"
#include "safety.h"
#include "tb6612.h"
#include "wifi_config.h"
#include "wifi_events.h"
#include "wifi_link.h"
#include "wifi_roam.h"

// ===== Measurement uncertainty (1 standard deviation) =====
// From the instructor's pico_fusion.c: the EKF uses these to decide how much to trust the IMU. They are starting
// values: tune them live with /pico/imu/std, then copy your final values here.
#define DEFAULT_ORIENTATION_STD_DEG 2.0f
#define DEFAULT_GYRO_STD_RAD_S 0.02f
#define DEFAULT_ACCEL_STD_M_S2 0.30f
// While the gyroscope is not fully calibrated, report 10x the uncertainty
// (100x the variance) so the EKF trusts the IMU much less.
#define UNCALIBRATED_VARIANCE_SCALE 100.0
// Build K: J2's Diag / Wi-Fi / Build J / Build J2 console lines print every this many 1 Hz log lines.
#define CONSOLE_DIAG_EVERY 5

static rcl_publisher_t wheel_ticks_publisher;
static rcl_publisher_t imu_publisher;          // Build K: replaces J2's heading_publisher
static rcl_publisher_t drive_status_publisher;
static geometry_msgs__msg__Twist cmd_vel_message;
static std_msgs__msg__Int32MultiArray wheel_ticks_message;
// Build K, from the instructor's pico_fusion.c
static sensor_msgs__msg__Imu imu_message;
static char imu_frame_id[] = "imu_link";
static std_msgs__msg__Float32MultiArray imu_std_message;
static float imu_std_buffer[5];   // the guide's 3 values, plus this car's 2 drive-map values (imu_std_callback)
static float orientation_std_deg = DEFAULT_ORIENTATION_STD_DEG;
static float gyro_std_rad_s = DEFAULT_GYRO_STD_RAD_S;
static float accel_std_m_s2 = DEFAULT_ACCEL_STD_M_S2;
static uint32_t imu_sent, imu_std_changes;
static bno055_calibration_t calibration;       // read at 1 Hz (the guide's log block)
static bool calibration_read_ok;
static bno055_reading_t imu_reading;           // the last burst read, and whether it was valid
static bool imu_reading_valid;
static bool gyro_was_calibrated;               // the guide's gate: no /pico/imu/data before the first gyro 3
static bno055_state_t imu_state;               // Build K rev b: the chip's mode / status / error (1 Hz)
static uint32_t imu_resetups;                  // Build K rev b: IMU-mode re-setups since boot
// CHANGED for Build D (2026-10-18; AI-assisted: Claude Opus 5.5 via Claude Code): the instructor's message is
// [left, right]. Build D appends diagnostic fields (diag.h), in this order; the first two are unchanged.
enum {
    TK_LEFT, TK_RIGHT,
    TK_LAYOUT,        // layout version of this array (TK_LAYOUT_VERSION)
    TK_UPTIME_MS,     // ms since this boot: falls to ~0 after a reboot
    TK_SEQ,           // wheel_ticks messages sent since this boot: a gap = messages lost on Wi-Fi
    TK_VSYS_MIN_MV,   // the Pico's own supply, lowest and highest since the previous message (sampled every pass)
    TK_VSYS_MAX_MV,
    TK_LOOP_MAX_US,   // longest main-loop pass since the previous message; then the longest step of each kind
    TK_SPIN_MAX_US,   // rclc_executor_spin_some (receives cmd_vel; waits up to 10 ms when idle)
    TK_PUB_MAX_US,    // any rcl_publish
    TK_IMU_MAX_US,    // BNO055 heading read (I2C); Build K: the 26-byte burst read
    TK_LOG_MAX_US,    // the 1 Hz serial log
    TK_DUTY_LEFT,     // applied (ramped) duty per wheel x 1000 (signed), drive_control_duties()
    TK_DUTY_RIGHT,
    TK_FLAGS,         // bit 0 STBY high (driver on), 1 armed, 2 IMU ready, 3 on USB power (VSYS > 4.2 V), bits 4-5
                      // drive status, bit 6 a start-assist running (Build F), bit 7 clock offset valid (Build G),
                      // bit 8 re-arming needs the arm marker (Build G), bits 9-12 stall cut-off: left cut off, right
                      // cut off, left locked, right locked (Build I, drive_control_cut_off_wheels), bit 13 disarmed by
                      // 3 s or more without a word from the agent (Build J1)
    TK_LINK,          // cyw43_tcpip_link_status: 3 up, 2 no IP, 1 joining, 0 down, < 0 failed
    TK_ENC_ERRORS,    // encoder totals since boot: impossible transitions, all edges
    TK_ENC_EDGES,
    TK_IMU_FAILS,     // totals since boot: failed IMU reads, failed publishes, accepted cmd_vel messages
    TK_PUB_FAILS,
    TK_COMMANDS,
    TK_BOOT_REPORT,   // safety_boot_report(): 1000 + 100 x boot kind + last phase before the reset
    TK_CHIP_RESET,    // POWMAN CHIP_RESET at boot (raw)
    TK_WD_REASON,     // WATCHDOG REASON at boot (raw)
    TK_FAULT_PC,      // the HardFault before this boot: stacked PC, stacked LR, CFSR (0 if none)
    TK_FAULT_LR,
    TK_FAULT_CFSR,
    TK_LOOP_PASSES,   // main-loop passes since this boot
    TK_ASSISTS,       // Build F: start-assists since boot (drive_control.c)
    // ADDED for Build G (2026-10-20; AI-assisted: Claude Opus 5.5 via Claude Code), layout 3: the Wi-Fi radio and the
    // two supervisors (wifi_link.c; the micro-ROS session below). Appended, so every earlier index is unchanged.
    TK_RSSI_DBM,         // last RSSI read, dBm (0 until the first read; about 1 s old at most)
    TK_BSSID_LOW,        // the mesh node: the last three bytes of its BSSID, 0xDDEEFF
    TK_CHANNEL,          // the radio's channel
    TK_RADIO_MAX_US,     // longest Wi-Fi chip query (DIAG_STEP_RADIO) since the previous message
    TK_WIFI_JOINS,       // successful Wi-Fi joins since boot
    TK_WIFI_JOIN_FAILS,  // joins that failed or timed out
    TK_WIFI_LOSSES,      // link up -> down
    TK_BSSID_CHANGES,    // node changes the radio made by itself while the link stayed up
    TK_LAST_JOIN_MS,     // how long the last successful join took
    TK_SESSIONS,         // micro-ROS sessions created since boot (1 = no reconnect yet)
    TK_SYNC_MISSES,      // time syncs (the liveness check) the agent did not answer while connected, since boot
    TK_SYNC_REJECTS,     // answered syncs whose clock offset was not used (slow, or out of line with the last ones)
    TK_STALE_CMDS,       // stamped cmd_vel messages dropped as older than CMD_MAX_AGE_MS
    TK_CMD_AGE_MS,       // age of the last stamped cmd_vel on arrival, ms (-1: unstamped, or no time sync)
    TK_PREV_BOOT_REPORT, // the boot report of the boot before this one (safety.c; 0 if unknown)
    TK_INTERF_MODE,      // radio settings read back at start-up: interference mode, roam_off, roam trigger (dBm)
    TK_ROAM_OFF,
    TK_ROAM_TRIGGER,
    // ADDED for Build H (2026-10-22; AI-assisted: Claude Opus 5.5 via Claude Code), layout 4: the left wheel's plain
    // x4 quadrature count, beside TK_LEFT (edge mode, encoders.h); their ratio shows how many edges the decoder loses.
    TK_LEFT_QUAD,
    // ADDED for Build I (2026-10-22; AI-assisted: Claude Opus 5.5 via Claude Code), layout 5: stall cut-offs since boot
    // (drive_control.c, CUTOFF_MS).
    TK_CUTOFFS,
    // ADDED for Build J (2026-10-24; AI-assisted: Claude Opus 5.5 via Claude Code), layout 6: the Wi-Fi link and the
    // session as Build J sees them. This is the as-built J0/J1 map (69 fields), not the 77-field plan of design 4.9: the
    // beacon meter, TX retry rate and probe table are deferred (the "counters" offsets are unverified), and the roaming
    // fields come with J2 as layout 7 (review J-TEL-2). Counters packed into bit fields saturate (10-bit at 1023).
    TK_WIFI_STATE,        // bits 0-3 link (0 back-off, 1 joining, 2 up, 3 grace, 4 lost, waiting for the wheels), 4-7
                          // session (0 active, 1 quiet, 2 silent, 3 suspended: link down, 4 down), 8 J1 build, 9 ROAM
                          // events on, 10 event tap alive, 12 command quarantine active
    TK_AGENT_RX_AGE_MS,   // ms since the last datagram from the agent (-1: none yet)
    TK_RX_SILENCE_MAX_MS, // longest completed silence between agent datagrams since the previous message
    TK_RX_DGRAMS,         // agent datagrams since boot
    TK_UDP_DROPS,         // receive-queue drops (bits 0-15) | udp_send errors (16-31)
    TK_SEND_STALLS,       // sends that took 200 ms or more
    TK_DRV_TIMEOUTS,      // driver warnings: bus-credit timeouts (bits 0-9) | ioctl timeouts (10-19) | send fails (20-29)
    TK_EV_TOTAL,          // chip events parsed (scan results excluded)
    TK_EV_ESCAN_OVR,      // ring overruns (bits 0-15) | scan results mod 65536 (16-31)
    TK_LINK_EVENTS,       // LINK down events (bits 0-9) | LINK up (10-19) | last down reason (20-27; 1 = beacon loss)
    TK_KICKS,             // DEAUTH_IND (bits 0-9) | DISASSOC_IND (10-19) | DISASSOC (20-29)
    TK_KICK_LAST,         // reason of the last kick or disconnect (bits 0-15) | its event type (16-23)
    TK_ROAM_EVENTS,       // ROAM 19 (bits 0-9) | ROAM_PREP 32 (10-19) | ROAM_START 37 (20-29)
    TK_NETIF_LINKS,       // lwIP netif link downs (bits 0-15) | ups (16-31)
    TK_DISARMS,           // silence disarms (bits 0-15) | commands dropped by the quarantine (16-31)
    TK_REBUILDS,          // session rebuilds: agent lost (bits 0-7) | 20 s silence (8-15) | IP change (16-23) | the
                          // Build I rule (24-31, J0 builds)
    TK_SESSION_KEPT,      // Wi-Fi link losses the session rode through (bits 0-15) | forced rejoins (16-31)
    TK_ROAM_DELTA_PERIOD, // chip roam delta in dB (bits 0-15) | roam scan period (16-31); 0xffff = not read
    TK_PM_MODE,           // power-save mode read back (0 off, 2 PM2; -1 not read)
    TK_RADIO_GUARD,       // blocking radio calls made under the 2 s run watchdog (design rule 4.1.2: must stay 0)
    // ADDED for Build J2 (2026-10-24; AI-assisted: Claude Opus 5.5 via Claude Code), layout 7: roaming (wifi_link.h
    // WIFI_ROAM_MODE, wifi_roam.c; 0 / unchanged in J0 and J1 builds).
    TK_ROAM_STATE,        // roam mode (bits 0-1) | chip roam settings read back as asked (2) | the chip's roam engine on,
                          // roam_off read 0 (3) | settings drift rewrites (8-15) | full settings checks (16-31)
    TK_CHIP_ROAMS,        // ROAM events with status 0 (bits 0-9) | gratuitous ARPs (10-19) | graces held for the chip (20-29)
    TK_NODE_DWELL_S,      // seconds on the current node
    TK_NODE_SERVICE,      // the current node's stall-seconds per minute x 10 (bits 0-15) | its penalty dB (16-23) |
                          // nodes blocked now (24-31)
    TK_JOIN_CHOICE,       // the node the last host join chose (bits 0-23, 0 = by SSID) | its lead in dB (24-31)
    TK_JOIN_SCAN,         // our nodes heard in that join's scan (bits 0-7) | host joins by score (8-23)
    // ADDED for Build K (2026-10-25; AI-assisted: Claude Opus 5.5 via Claude Code), layout 8: the IMU stream and the
    // live settings, so a host can confirm a /pico/imu/std change without the serial console (the car runs on its
    // power bank, not USB, during floor tests). TK_IMU_MAX_US and TK_IMU_FAILS now time / count the 26-byte burst read.
    TK_IMU_CAL,           // BNO055 CALIB_STAT: sys (bits 6-7), gyro (4-5), accel (2-3), mag (0-1) | read ok (8) | gyro
                          // calibrated once, IMU publishing allowed (9) | gyro calibrated now (10)
    TK_IMU_SENT,          // /pico/imu/data messages published since boot
    TK_IMU_STD_ORIENT,    // live uncertainties: orientation, centi-degrees
    TK_IMU_STD_GYRO,      // gyroscope, 1e-4 rad/s
    TK_IMU_STD_ACCEL,     // acceleration, 1e-3 m/s^2
    TK_IMU_STD_CHANGES,   // /pico/imu/std messages received since boot
    TK_DRIVE_MAP,         // live drive map: smallest duty x 1000 (bits 0-15) | full-PWM wheel speed mm/s (16-31)
    TK_YAW_CDEG,          // the quaternion yaw of the last read, centi-degrees (0 if that read failed; from power-on)
    // ADDED for Build K rev b (2026-10-25), layout 9: the BNO055's own state, read at 1 Hz (bno055_read_state), and the
    // IMU-mode re-setups after the chip restarted (first flash: the chip dropped to CONFIG mode ~15 s after boot).
    TK_IMU_STATE,         // OPR_MODE (bits 0-3) | SYS_STATUS (8-15) | SYS_ERR (16-23) | re-setups (24-31, saturating)
    TK_FIELDS
};
#define TK_LAYOUT_VERSION 9
static int32_t wheel_ticks_buffer[TK_FIELDS];
static std_msgs__msg__Int32 drive_status_message;
static uint32_t commands_received;
// Build D counters (diag.h)
static uint32_t imu_failures, publish_failures, loop_passes, ticks_sent;
static bool vbus_present;
static uint32_t boot_chip_reset, boot_watchdog_reason, boot_fault[3];
// ADDED (2026-10-17; AI-assisted: Claude Opus 5.5 via Claude Code), Build A change S4: after an abnormal reboot (hang,
// fault, brown-out) move_test.py or the agent may still be publishing a motion command; wait for one zero command
// before driving, so the car does not lurch when it reconnects mid-run. Normal power-ups and flashes are armed.
static bool drive_armed;

// ADDED for Build G: the micro-ROS session and its entities, created when the agent answers and destroyed when the link
// or the agent is lost (the reconnection pattern of micro-ROS's micro-ros_reconnection_example, re-implemented). The
// firmware used to make them once at boot and could never rejoin: a lost link or a restarted agent meant a power cycle.
#define AGENT_PING_PERIOD_MS 500   // while disconnected: ping the agent this often (100 ms timeout)
// While connected, a time sync once a second (50 ms timeout) is the liveness check: the Agent answers pings even from a
// client whose session it no longer has, but not a TIMESTAMP (review G-SAFE-5).
#define SYNC_PERIOD_MS 1000
#define SYNC_RETRY_MS 250          // after an unanswered sync (review G2-LIVE-1)
#define SESSION_LOST_MS 4000       // the session counts as lost after this long without an answer (the Wi-Fi delivery
                                   // stalls of 2026-10-20 lasted up to ~2 s and must not rebuild it)
#define SYNC_FAST_US 30000         // only a sync answered this fast gives a clock offset (late replies skew it)
#define SYNC_AGREE_MS 50           // a new offset must agree with the stored one this closely (3 that agree re-anchor)
#define REJOIN_AFTER_MS 15000      // no agent answer this long while the driver says "up": force a Wi-Fi rejoin...
#define REJOIN_EVERY_MS 60000      // ...at most this often (the agent may simply be stopped)
// Stale-command guard (report item 7): a host may put its send time, Unix seconds on the Spark's clock, in linear.z
// (unused by this car). Stamped motion older than CMD_MAX_AGE_MS on arrival is dropped (a stale stop still stops), so
// a burst of commands delayed on Wi-Fi cannot restart the motors after a timeout stop. The age uses a clock offset kept
// here, not the library's sync state, which a failed or late sync changes (review G-BLK-2 / G-SESSION-1); until the
// first good sync, stamped motion is refused. Unstamped commands (linear.z = 0) work as before.
#define CMD_STAMP_MIN_S 1.0e9
#define CMD_MAX_AGE_MS 300
// Arm marker (review G-SAFE-1): after an abnormal boot or a reconnect, only a zero command with angular.x == 1.0 (a
// field this car does not use) re-arms motion. Plain zeros do not: test tools send them in the middle of patterns, so
// they would re-arm a car that lost its link and let the rest of a pattern drive unattended. Tools send the marker
// once, at their start (tools/imu_bench.py, diag_run.py, floor_run.sh). After a normal power-up or a flash the car
// starts armed, as in Build A.
#define ARM_MARKER 1.0
static rcl_allocator_t allocator;
static rclc_support_t support;
static rcl_node_t node;
static rcl_subscription_t cmd_vel_subscription;
static rcl_subscription_t imu_std_subscription;   // Build K
static rclc_executor_t executor;
static bool support_ready, session_up;
static uint32_t client_key, sessions, sync_misses, sync_rejects, stale_commands;
static int32_t last_command_age_ms = -1;
static bool have_offset, need_arm_marker;
static int64_t epoch_offset_ms;       // Spark Unix time (ms) minus this Pico's ms since boot
static int64_t reject_offset_ms;
static int reject_streak;
static int64_t pending_offset_ms;     // review G2-SYNC-FIRST: the first offset needs two fast answers that agree
static bool pending_valid;
static bool sync_pending;             // review G2-LIVE-1: a sync went unanswered; a late reply still proves life
static volatile uint32_t last_data_ms;   // review G2-LIVE-1: last cmd_vel from the agent (it only sends to live sessions)
static volatile uint32_t last_command_rx_ms;   // last command that reached drive_control (radio queries wait for rest)

// ADDED for Build J (2026-10-24; AI-assisted: Claude Opus 5.5 via Claude Code): session tolerance (J1, WIFI_SESSION_
// TOLERANCE in wifi_link.h; reference/hardware/wifi-roaming-design-2026-10-23.md, section 4.3). On 2026-10-23 the
// Build I rule (rebuild after 4 s without an answer, or on any Wi-Fi rejoin) turned about 1.4 s of real delivery stall
// into 9.4 s of silence plus a disarm (evidence/wifi-survey-2026-10-23.md). J1 measures the silence from the last
// proof-of-life datagram from the agent and grades it: quiet from 1.5 s (lighter load), silent from 3 s (motors stopped
// and disarmed, the session kept), lost only after 20 s, on an IP change, or when the agent is proven to have restarted.
// CHANGED after the review (J-TAP-1/2, J1-3): the proof of a restart is a pong that says "unknown client". With a session
// open, rmw_uros_ping_agent succeeds only when the agent still has it (an in-session pong, which is proof of life); an
// agent that lost the session answers with implementation status 0, which rmw reports as a failed ping and which the
// transport reads apart (picow_udp_transport.c). Two such pongs, at least 2 s apart within 10 s, rebuild the session; a
// ping with no answer at all is a link problem and counts for nothing. A Wi-Fi rejoin that keeps the IP keeps the
// session.
#define SESSION_QUIET_MS 1500        // review J-TEL-3: above the 1 s sync period plus a late reply
// Build J2 (review J2-ROAM-1/2): a service-record stall episode is a silence of SYNC_PERIOD_MS + STALL_EPISODE_MS or
// more; it charges its peak beyond SYNC_PERIOD_MS + STALL_FREE_MS (design 4.4: "the silence beyond 0.5 s in each episode
// of 1 s or more", measured against the sync period), at most STALL_CHARGE_MAX_MS per episode.
#define STALL_EPISODE_MS 1000
#define STALL_FREE_MS 500
#define STALL_CHARGE_MAX_MS 3000
#define DISARM_SILENCE_MS 3000
#define SESSION_LOST_J1_MS 20000
#define SYNC_RETRY_MAX_MS 1000       // unanswered syncs back off 250 -> 500 -> 1000 ms (Build I: a fixed 250 ms)
#define SYNC_HOLD_MAX_MS 1000        // a sync held by the send hold goes out after this long anyway
#define AGENT_CHECK_MISSES 3         // the agent-lost check runs only after this many unanswered syncs in a row,
#define AGENT_CHECK_SILENT_MS 6000   // this long since the last answered one,
#define AGENT_CHECK_EVERY_MS 2000    // at most this often (two positive samples are needed, within
#define AGENT_CHECK_WINDOW_MS 10000  // this window)
#define REJOIN_AFTER_J1_MS 30000     // J1: a forced Wi-Fi rejoin also needs radio evidence (wifi_link_radio_evidence)
#define TICKS_QUIET_PERIOD_MS 500    // wheel_ticks while parked and the session is not active
#define SEND_HOLD_MAX_PARKED_MS 4000 // J1: the send hold doubles on stalls within 5 s of each other, up to this
#define SEND_HOLD_MAX_DRIVING_MS 1000
#define SEND_HOLD_RESET_MS 5000
enum { SESSION_ACTIVE = 0, SESSION_QUIET = 1, SESSION_SILENT = 2, SESSION_SUSPENDED = 3, SESSION_DOWN = 4 };
static int session_state = SESSION_DOWN;
static bool silence_disarmed;
static uint32_t silence_disarms, quarantine_drops, rebuilds_agent, rebuilds_silence, rebuilds_ip, rebuilds_j0;
static uint32_t links_survived, forced_rejoins;
static bool quarantine_on;                   // J1 command quarantine (cmd_vel_callback; review J1-2)
static uint32_t quarantine_until_ms;
#define QUARANTINE_MS 250
#define QUARANTINE_LATCH_MAX_AGE_MS 2500   // verify NEW-4: QUARANTINE_MS plus the longest blocking step
static volatile uint32_t cmd_callbacks;     // cmd_vel callbacks since boot (the quarantine drain below)
#if WIFI_SESSION_TOLERANCE
static uint32_t session_ip;
static uint32_t send_hold_ms = 500, send_hold_cap_ms = SEND_HOLD_MAX_PARKED_MS, last_stall_ms;
#endif

static uint32_t sat(uint32_t value, uint32_t max) {
    return value > max ? max : value;
}

static uint32_t now_ms(void) {
    return to_ms_since_boot(get_absolute_time());
}

static bool quarantine_active(uint32_t t) {
    if (quarantine_on && (int32_t) (t - quarantine_until_ms) >= 0) {
        quarantine_on = false;   // a flag, not a bare time compare, so it cannot wrap (review J-TAP-5)
    }
    return quarantine_on;
}

#if WIFI_SESSION_TOLERANCE
// Build J1: stop and disarm after a silence of DISARM_SILENCE_MS or more; the arm marker re-arms (review G-SAFE-1).
static void disarm_for_silence(uint32_t silence_ms, const char *how) {
    if (!drive_armed) {
        return;
    }
    drive_control_stop();
    drive_armed = false;
    need_arm_marker = true;
    silence_disarmed = true;
    silence_disarms++;
    printf("micro-ROS: no word from the agent for %lu ms (%s); motors stopped and disarmed (session kept; the arm marker "
           "re-arms).\n", (unsigned long) silence_ms, how);
}
#endif

// Build J1: the watchdog is fed between the entity-creation steps (design 4.3); J0 keeps Build I's single feed.
static inline void feed_in_create(void) {
#if WIFI_SESSION_TOLERANCE
    safety_watchdog_feed();
#endif
}

// ADDED for Build G.1 Flash B (2026-10-21; AI-assisted: Claude Opus 5.5 via Claude Code): ride out radio stalls. Each
// cyw43 send waits up to 1 s for the radio's credits when it cannot get frames out (cyw43_ll.c,
// cyw43_sdpcm_send_common), and one pass used to make 2-3 such sends. A send that took SEND_STALL_US or more starts a
// SEND_HOLD_MS hold on the main loop's sends (telemetry and the time sync), which go out when it ends. While parked,
// /pico/wheel_ticks goes at 10 Hz (its counts are running totals, so the odometry loses nothing), 50 Hz otherwise.
// (Build K: 50 Hz parked too, TICKS_PARKED_PERIOD_MS below.)
#define SEND_STALL_US 200000
#define SEND_HOLD_MS 500
#define TICKS_PERIOD_MS 20
// CHANGED for Build K (2026-10-25; AI-assisted: Claude Opus 5.5 via Claude Code): 20 (was 100). The guide's firmware
// publishes the counts and the IMU at 50 Hz at all times (its step 10.3 checks both rates parked), and the EKF's
// velocity inputs need it when the car is pushed or starts; J1's quiet rate (TICKS_QUIET_PERIOD_MS) still applies
// while the session is not active. The parked floor check before the lab measures what this costs on the link.
#define TICKS_PARKED_PERIOD_MS 20
// Build K (review K-B6): the IMU message is skipped in a pass whose counts send took this long (us)
#define IMU_SKIP_AFTER_SEND_US 50000
static uint32_t send_hold_until_ms, send_stalls;

static bool sends_held(void) {
    return (int32_t) (now_ms() - send_hold_until_ms) < 0;
}

// allowance_us: time the call spent waiting for a reply by design (verify NEW-1: an unanswered 200 ms ping is no stall)
static void note_send_allowing(uint32_t start_us, uint32_t allowance_us) {
    uint32_t took_us = time_us_32() - start_us;
    if (took_us >= allowance_us + SEND_STALL_US) {
        send_stalls++;
#if WIFI_SESSION_TOLERANCE
        // Build J1: an adaptive hold, so a long stall is not met by a send every 500 ms (each can wait 1 s for credits)
        uint32_t t = now_ms();
        send_hold_ms = (t - last_stall_ms > SEND_HOLD_RESET_MS) ? SEND_HOLD_MS : sat(send_hold_ms * 2, send_hold_cap_ms);
        last_stall_ms = t;
        send_hold_until_ms = t + send_hold_ms;
#else
        send_hold_until_ms = now_ms() + SEND_HOLD_MS;
#endif
    }
#if WIFI_SESSION_TOLERANCE
    else {
        send_hold_until_ms = now_ms();   // review J-TEL-1: a send that went out fast ends the hold (the link is back)
    }
#endif
}

static void note_send(uint32_t start_us) {
    note_send_allowing(start_us, 0);
}

static void publish_drive_status(int32_t status) {
    drive_status_message.data = status;
    uint32_t start_us = time_us_32();
    if (rcl_publish(&drive_status_publisher, &drive_status_message, NULL) !=
        RCL_RET_OK) {
        printf("Failed to publish drive status.\n");
        rcl_reset_error();
        publish_failures++;
    }
    diag_step(DIAG_STEP_PUB, time_us_32() - start_us);
    note_send(start_us);
}

// Build K (review K-B3): an uncertainty the callback below accepts: finite, above 0, at most cap.
static bool std_ok(float value, float cap) {
    return isfinite(value) && value > 0.0f && value <= cap;
}

// /pico/imu/std: [orientation_deg, gyro_rad_s, accel_m_s2]. A value of 0 or
// less keeps the current setting, so you can change just one of them.
// (Build K: at most 5 values and an empty layout; a longer message is dropped by micro-ROS before this callback.)
// (The instructor's imu_std_callback, unchanged except for the marked additions.)
static void imu_std_callback(const void *incoming) {
    const std_msgs__msg__Float32MultiArray *msg = incoming;
    const float *v = msg->data.data;
    size_t n = msg->data.size;
    imu_std_changes++;
    // CHANGED after the port review (K-B3; AI-assisted: Claude Opus 5.5 via Claude Code): a value must also be
    // finite and at most a sane cap (std_ok); the guide's test (> 0) let +inf through, which would put inf on the
    // Imu covariance diagonal and could turn the EKF's covariance into NaN. Larger values are ignored like 0.
    if (n > 0 && std_ok(v[0], 90.0f)) {
        orientation_std_deg = v[0];
    }
    if (n > 1 && std_ok(v[1], 10.0f)) {
        gyro_std_rad_s = v[1];
    }
    if (n > 2 && std_ok(v[2], 50.0f)) {
        accel_std_m_s2 = v[2];
    }
    printf("IMU uncertainty: orientation %.2f deg, gyro %.4f rad/s, accel %.3f m/s^2\n",
           orientation_std_deg, gyro_std_rad_s, accel_std_m_s2);
    // ADDED for Build K (AI-assisted: Claude Opus 5.5 via Claude Code): this car only. A 4th and 5th value set the
    // open-loop drive map, [.., .., .., min_duty, max_wheel_speed_m_s] (drive_control_set_map; 0 keeps the current
    // value), so it can be re-measured for the current motors without reflashing. The guide's 3-value commands never
    // touch it.
    if (n > 3) {
        float duty = v[3], speed = n > 4 ? v[4] : 0.0f;
        bool ok = drive_control_set_map(duty, speed);
        float map_duty, map_speed;
        drive_control_get_map(&map_duty, &map_speed);
        printf("Drive map%s: smallest duty %.3f, full-PWM wheel speed %.3f m/s\n",
               ok ? "" : " (a value outside the accepted range was ignored)", map_duty, map_speed);
    }
}

static void set_diagonal(double covariance[9], double variance) {
    memset(covariance, 0, 9 * sizeof(double));
    covariance[0] = variance;
    covariance[4] = variance;
    covariance[8] = variance;
}

// From the instructor's pico_fusion.c. CHANGED for Build K: the stamp uses this firmware's vetted clock offset
// (time_sync below: taken only from fast answers that agree), not rmw_uros_epoch_nanos(), whose offset a late or
// slow time-sync reply can skew; the J2 supervisor syncs every second over a Wi-Fi link with multi-second stalls.
static void fill_imu_message(const bno055_reading_t *r, bool gyro_calibrated) {
    int64_t nanos = (int64_t) time_us_64() * 1000LL + epoch_offset_ms * 1000000LL;
    imu_message.header.stamp.sec = (int32_t) (nanos / 1000000000LL);
    imu_message.header.stamp.nanosec = (uint32_t) (nanos % 1000000000LL);

    imu_message.orientation.w = r->qw;
    imu_message.orientation.x = r->qx;
    imu_message.orientation.y = r->qy;
    imu_message.orientation.z = r->qz;
    imu_message.angular_velocity.x = r->gx;
    imu_message.angular_velocity.y = r->gy;
    imu_message.angular_velocity.z = r->gz;
    imu_message.linear_acceleration.x = r->ax;
    imu_message.linear_acceleration.y = r->ay;
    imu_message.linear_acceleration.z = r->az;

    double scale = gyro_calibrated ? 1.0 : UNCALIBRATED_VARIANCE_SCALE;
    double orientation_std_rad = orientation_std_deg * M_PI / 180.0;
    set_diagonal(imu_message.orientation_covariance,
                 scale * orientation_std_rad * orientation_std_rad);
    set_diagonal(imu_message.angular_velocity_covariance,
                 scale * gyro_std_rad_s * gyro_std_rad_s);
    set_diagonal(imu_message.linear_acceleration_covariance,
                 (double) accel_std_m_s2 * accel_std_m_s2);   // Build K (K-B3): in double, as the other two
}

static float yaw_degrees(const bno055_reading_t *r) {
    float yaw = atan2f(2.0f * (r->qw * r->qz + r->qx * r->qy),
                       1.0f - 2.0f * (r->qy * r->qy + r->qz * r->qz));
    return yaw * 180.0f / (float) M_PI;
}

// Build K: one 26-byte burst read (bno055_read), timed and counted as J2 timed its heading read, and the guide's
// calibration gate: the first time the 1 Hz calibration read shows gyro 3, IMU publishing is allowed from then on.
// ADDED after the port review (K-B5): a 26-byte burst costs ~2.6 ms, and a hung or clock-stretching BNO055 up to
// 2 x 10 ms (the driver's I2C timeouts) on every 20 ms pass, so after IMU_FAIL_BACKOFF failed reads in a row the IMU
// is tried only once per IMU_BACKOFF_MS until a read succeeds (it reports nothing valid meanwhile).
#define IMU_FAIL_BACKOFF 25
#define IMU_BACKOFF_MS 1000
static uint32_t imu_fail_streak, imu_last_try_ms;

static void imu_sample(void) {
    uint32_t t = now_ms();
    if (imu_fail_streak >= IMU_FAIL_BACKOFF && t - imu_last_try_ms < IMU_BACKOFF_MS) {
        return;   // backing off: imu_reading_valid is still false from the last failed read
    }
    imu_last_try_ms = t;
    safety_phase(PH_IMU_READ);
    uint32_t imu_start_us = time_us_32();
    imu_reading_valid = bno055_read(&imu_reading);
    diag_step(DIAG_STEP_IMU, time_us_32() - imu_start_us);
    if (!imu_reading_valid) {
        imu_failures++;
        imu_fail_streak++;
    } else {
        imu_fail_streak = 0;
    }
    if (calibration.gyro == 3 && !gyro_was_calibrated) {
        printf("Gyroscope calibrated. Publishing /pico/imu/data.\n");
        gyro_was_calibrated = true;
    }
}

// Build D: everything after [left, right] in /pico/wheel_ticks, for the window since the previous message.
static void fill_diag_fields(int32_t status, bool imu_ready) {
    int32_t *f = wheel_ticks_buffer;
    float duty_left, duty_right;
    drive_control_duties(&duty_left, &duty_right);
    bool stby = (sio_hw->gpio_out & (1u << TB6612_STBY_PIN)) != 0;
    f[TK_LAYOUT] = TK_LAYOUT_VERSION;
    f[TK_UPTIME_MS] = (int32_t) now_ms();
    f[TK_SEQ] = (int32_t) ticks_sent;
    f[TK_VSYS_MIN_MV] = diag_vsys_min_mv(DIAG_WIN_TICKS);
    f[TK_VSYS_MAX_MV] = diag_vsys_max_mv(DIAG_WIN_TICKS);
    f[TK_LOOP_MAX_US] = (int32_t) diag_step_max_us(DIAG_WIN_TICKS, DIAG_STEP_LOOP);
    f[TK_SPIN_MAX_US] = (int32_t) diag_step_max_us(DIAG_WIN_TICKS, DIAG_STEP_SPIN);
    f[TK_PUB_MAX_US] = (int32_t) diag_step_max_us(DIAG_WIN_TICKS, DIAG_STEP_PUB);
    f[TK_IMU_MAX_US] = (int32_t) diag_step_max_us(DIAG_WIN_TICKS, DIAG_STEP_IMU);
    f[TK_LOG_MAX_US] = (int32_t) diag_step_max_us(DIAG_WIN_TICKS, DIAG_STEP_LOG);
    f[TK_DUTY_LEFT] = (int32_t) (duty_left * 1000.0f);
    f[TK_DUTY_RIGHT] = (int32_t) (duty_right * 1000.0f);
    f[TK_FLAGS] = (stby ? 1 : 0) | (drive_armed ? 2 : 0) | (imu_ready ? 4 : 0) | (vbus_present ? 8 : 0) |
                  ((status & 3) << 4) | (drive_control_assisting() ? 64 : 0) | (have_offset ? 128 : 0) |
                  (need_arm_marker ? 256 : 0) | (int32_t) (drive_control_cut_off_wheels() << 9) |
                  (silence_disarmed ? 1 << 13 : 0);
    f[TK_LINK] = cyw43_tcpip_link_status(&cyw43_state, CYW43_ITF_STA);
    f[TK_ENC_ERRORS] = (int32_t) encoders_error_count();
    f[TK_ENC_EDGES] = (int32_t) encoders_edge_count();
    f[TK_IMU_FAILS] = (int32_t) imu_failures;
    f[TK_PUB_FAILS] = (int32_t) publish_failures;
    f[TK_COMMANDS] = (int32_t) commands_received;
    f[TK_BOOT_REPORT] = safety_boot_report();
    f[TK_CHIP_RESET] = (int32_t) boot_chip_reset;
    f[TK_WD_REASON] = (int32_t) boot_watchdog_reason;
    f[TK_FAULT_PC] = (int32_t) boot_fault[0];
    f[TK_FAULT_LR] = (int32_t) boot_fault[1];
    f[TK_FAULT_CFSR] = (int32_t) boot_fault[2];
    f[TK_LOOP_PASSES] = (int32_t) loop_passes;
    f[TK_ASSISTS] = (int32_t) drive_control_assists();
    f[TK_RSSI_DBM] = wifi_link_rssi_dbm();
    f[TK_BSSID_LOW] = wifi_link_bssid_low();
    f[TK_CHANNEL] = wifi_link_channel();
    f[TK_RADIO_MAX_US] = (int32_t) diag_step_max_us(DIAG_WIN_TICKS, DIAG_STEP_RADIO);
    f[TK_WIFI_JOINS] = (int32_t) wifi_link_joins();
    f[TK_WIFI_JOIN_FAILS] = (int32_t) wifi_link_join_failures();
    f[TK_WIFI_LOSSES] = (int32_t) wifi_link_losses();
    f[TK_BSSID_CHANGES] = (int32_t) wifi_link_bssid_changes();
    f[TK_LAST_JOIN_MS] = (int32_t) wifi_link_last_join_ms();
    f[TK_SESSIONS] = (int32_t) sessions;
    f[TK_SYNC_MISSES] = (int32_t) sync_misses;
    f[TK_SYNC_REJECTS] = (int32_t) sync_rejects;
    f[TK_STALE_CMDS] = (int32_t) stale_commands;
    f[TK_CMD_AGE_MS] = last_command_age_ms;
    f[TK_PREV_BOOT_REPORT] = safety_prev_boot_report();
    f[TK_INTERF_MODE] = wifi_link_interference_mode();
    f[TK_ROAM_OFF] = wifi_link_roam_off();
    f[TK_ROAM_TRIGGER] = wifi_link_roam_trigger_dbm();
    int32_t quad_left = 0, quad_right = 0;
    encoders_read_quadrature(&quad_left, &quad_right);
    f[TK_LEFT_QUAD] = quad_left;
    f[TK_CUTOFFS] = (int32_t) drive_control_cutoffs();
    // Build J, layout 6 (the counters are read under the cyw43 lock: no radio call)
    wifi_event_counts_t ec;
    wifi_events_counts(&ec);
    uint32_t t = now_ms();
    uint32_t rx_ms = picow_udp_last_rx_ms();
    f[TK_WIFI_STATE] = (wifi_link_state_code() & 15) | ((session_state & 15) << 4) |
                       (WIFI_SESSION_TOLERANCE ? 1 << 8 : 0) | (wifi_link_roam_events() == 1 ? 1 << 9 : 0) |
                       (ec.events > 0 ? 1 << 10 : 0) | (quarantine_active(t) ? 1 << 12 : 0);
    f[TK_AGENT_RX_AGE_MS] = rx_ms == 0 ? -1 : (int32_t) (t - rx_ms);
    f[TK_RX_SILENCE_MAX_MS] = (int32_t) picow_udp_silence_max_take();
    f[TK_RX_DGRAMS] = (int32_t) picow_udp_rx_count();
    f[TK_UDP_DROPS] = (int32_t) ((picow_udp_rx_drops() & 0xffffu) | (picow_udp_tx_errors() << 16));
    f[TK_SEND_STALLS] = (int32_t) send_stalls;
    f[TK_DRV_TIMEOUTS] = (int32_t) (sat(ec.stall_timeouts, 1023) | sat(ec.ioctl_timeouts, 1023) << 10 |
                                    sat(ec.send_failures, 1023) << 20);
    f[TK_EV_TOTAL] = (int32_t) ec.events;
    f[TK_EV_ESCAN_OVR] = (int32_t) ((ec.overruns & 0xffffu) | (ec.escan_results << 16));
    f[TK_LINK_EVENTS] = (int32_t) (sat(ec.link_downs, 1023) | sat(ec.link_ups, 1023) << 10 |
                                   (ec.last_link_down_reason & 0xffu) << 20);
    f[TK_KICKS] = (int32_t) (sat(ec.deauth_ind, 1023) | sat(ec.disassoc_ind, 1023) << 10 | sat(ec.disassoc, 1023) << 20);
    f[TK_KICK_LAST] = (int32_t) ((ec.last_kick_reason & 0xffffu) | (ec.last_kick_type & 0xffu) << 16);
    f[TK_ROAM_EVENTS] = (int32_t) (sat(ec.roam, 1023) | sat(ec.roam_prep, 1023) << 10 | sat(ec.roam_start, 1023) << 20);
    f[TK_NETIF_LINKS] = (int32_t) ((wifi_link_netif_downs() & 0xffffu) | (wifi_link_netif_ups() << 16));
    f[TK_DISARMS] = (int32_t) ((silence_disarms & 0xffffu) | (quarantine_drops << 16));
    f[TK_REBUILDS] = (int32_t) (sat(rebuilds_agent, 255) | sat(rebuilds_silence, 255) << 8 | sat(rebuilds_ip, 255) << 16 |
                                sat(rebuilds_j0, 255) << 24);
    f[TK_SESSION_KEPT] = (int32_t) ((links_survived & 0xffffu) | (forced_rejoins << 16));
    f[TK_ROAM_DELTA_PERIOD] = (int32_t) (((uint32_t) wifi_link_roam_delta() & 0xffffu) |
                                         ((uint32_t) wifi_link_roam_scan_period() << 16));
    f[TK_PM_MODE] = wifi_link_pm();
    f[TK_RADIO_GUARD] = (int32_t) wifi_link_radio_guard();
    // Build J2, layout 7
    int32_t node_now = wifi_roam_current();
    f[TK_ROAM_STATE] = (int32_t) ((WIFI_ROAM_MODE & 3) | (wifi_link_roam_settings_ok() ? 4 : 0) |
                                  (wifi_link_roam_off() == 0 ? 8 : 0) |
                                  sat(wifi_link_settings_drift(), 255) << 8 | (wifi_link_settings_checks() & 0xffffu) << 16);
    f[TK_CHIP_ROAMS] = (int32_t) (sat(wifi_link_chip_roams(), 1023) | sat(wifi_link_gratuitous_arps(), 1023) << 10 |
                                  sat(wifi_link_grace_extensions(), 1023) << 20);
    f[TK_NODE_DWELL_S] = (int32_t) wifi_roam_dwell_s(t);
    f[TK_NODE_SERVICE] = (int32_t) ((wifi_roam_service_x10(node_now) & 0xffffu) |
                                    sat((uint32_t) wifi_roam_penalty_db(node_now), 255) << 16 |
                                    sat(wifi_roam_blocked_count(t), 255) << 24);
    f[TK_JOIN_CHOICE] = (int32_t) (((uint32_t) wifi_link_join_choice() & 0xffffffu) |
                                   sat((uint32_t) (wifi_link_join_margin_db() < 0 ? 0 : wifi_link_join_margin_db()), 255)
                                       << 24);
    f[TK_JOIN_SCAN] = (int32_t) (sat(wifi_link_join_heard(), 255) | (wifi_link_host_joins() & 0xffffu) << 8);
    // Build K, layout 8
    f[TK_IMU_CAL] = (int32_t) ((calibration.system & 3u) << 6 | (calibration.gyro & 3u) << 4 |
                               (calibration.accel & 3u) << 2 | (calibration.mag & 3u) | (calibration_read_ok ? 1u << 8 : 0) |
                               (gyro_was_calibrated ? 1u << 9 : 0) | (calibration.gyro == 3 ? 1u << 10 : 0));
    f[TK_IMU_SENT] = (int32_t) imu_sent;
    f[TK_IMU_STD_ORIENT] = (int32_t) lroundf(orientation_std_deg * 100.0f);
    f[TK_IMU_STD_GYRO] = (int32_t) lroundf(gyro_std_rad_s * 10000.0f);
    f[TK_IMU_STD_ACCEL] = (int32_t) lroundf(accel_std_m_s2 * 1000.0f);
    f[TK_IMU_STD_CHANGES] = (int32_t) imu_std_changes;
    float map_duty, map_speed;
    drive_control_get_map(&map_duty, &map_speed);
    f[TK_DRIVE_MAP] = (int32_t) (((uint32_t) lroundf(map_duty * 1000.0f) & 0xffffu) |
                                 ((uint32_t) lroundf(map_speed * 1000.0f) & 0xffffu) << 16);
    f[TK_YAW_CDEG] = imu_reading_valid ? (int32_t) lroundf(yaw_degrees(&imu_reading) * 100.0f) : 0;
    f[TK_IMU_STATE] = (int32_t) ((imu_state.mode & 0x0Fu) | (uint32_t) imu_state.status << 8 |
                                 (uint32_t) imu_state.error << 16 | sat(imu_resetups, 255) << 24);
}

static void cmd_vel_callback(const void *incoming) {
    const geometry_msgs__msg__Twist *command = incoming;
    cmd_callbacks++;   // Build J1
    bool zero = command->linear.x == 0.0 && command->angular.z == 0.0;
    last_data_ms = now_ms();   // the agent only delivers DATA to a session it still has: proof of life
    // Build G: the stale-command guard (CMD_MAX_AGE_MS above).
    if (command->linear.z > CMD_STAMP_MIN_S) {
        if (!have_offset) {
            last_command_age_ms = -1;
            if (!zero) {
                stale_commands++;   // no trusted clock yet: refuse stamped motion
                return;
            }
        } else {
            int64_t age_ms = (int64_t) now_ms() + epoch_offset_ms - (int64_t) (command->linear.z * 1000.0);
            last_command_age_ms = age_ms > INT32_MAX ? INT32_MAX : age_ms < INT32_MIN ? INT32_MIN : (int32_t) age_ms;
            if (age_ms > CMD_MAX_AGE_MS) {
                stale_commands++;
                if (zero) {
                    drive_control_stop();   // a late stop is still a stop; it neither arms nor refreshes the timeout
                }
                return;
            }
        }
    } else {
        last_command_age_ms = -1;
    }
#if WIFI_SESSION_TOLERANCE
    // Build J1 (review J1-1): this datagram may itself have ended a silence of 3 s or more, which the main loop's polled
    // test may not have seen yet: disarm first, and drop the command.
    if (picow_udp_take_long_gap()) {
        disarm_for_silence(PICOW_UDP_LONG_GAP_MS, "seen when the gap ended");
        return;
    }
    // The command quarantine. Right after a silence of 1.5 s or more, motion commands without a time stamp (which the
    // age guard above cannot judge) are dropped: they may have been held on Wi-Fi. The window starts here, when commands
    // are processed (review J1-2), and the main loop keeps it open while held datagrams wait in the receive queue. A zero
    // command still stops the car and arms it.
    uint32_t t = now_ms();
    if (picow_udp_take_quarantine_start(t, QUARANTINE_LATCH_MAX_AGE_MS)) {
        quarantine_on = true;
        quarantine_until_ms = t + QUARANTINE_MS;
    }
    if (!zero && command->linear.z <= CMD_STAMP_MIN_S && quarantine_active(t)) {
        quarantine_drops++;
        return;
    }
#endif
    if (!drive_armed) {
        if (zero && (!need_arm_marker || command->angular.x == ARM_MARKER)) {
            drive_armed = true;
            need_arm_marker = false;
            silence_disarmed = false;   // Build J1
        }
        return;
    }
    last_command_rx_ms = now_ms();
    drive_control_command(
        (float) command->linear.x, (float) command->angular.z, now_ms());
    commands_received++;
}

static bool check_rcl(rcl_ret_t result, const char *operation) {
    if (result == RCL_RET_OK) {
        return true;
    }
    printf("%s failed: %d\n", operation, (int) result);
    return false;
}

// Build G: a fixed micro-ROS client key from the board's unique ID (FNV-1a), so the agent re-uses this board's session
// after a reconnect or a reboot instead of keeping a dead one (2026-10-20: 6 sessions on the agent, 5 of them dead).
// CHANGED for Build K (2026-10-25; AI-assisted: Claude Opus 5.5 via Claude Code): the hash starts from a value of its
// own (FNV offset basis XOR 'K' << 24 XOR the telemetry layout), so this firmware's key differs from Build J2's. On the
// first Build K flash the agent still held J2's session under the shared key and "re-established" it: K's IMU
// publisher landed on J2's old /pico/imu/heading writer and every Imu message was dropped until the agent restarted.
// Builds with the same entities (same layout) still share a key, so a reboot keeps reusing its own session.
static uint32_t make_client_key(void) {
    pico_unique_board_id_t id;
    pico_get_unique_board_id(&id);
    uint32_t hash = 2166136261u ^ ((uint32_t) 'K' << 24) ^ (uint32_t) TK_LAYOUT_VERSION;
    for (int i = 0; i < PICO_UNIQUE_BOARD_ID_SIZE_BYTES; i++) {
        hash = (hash ^ id.id[i]) * 16777619u;
    }
    return hash != 0 ? hash : 1u;
}

// Build G: the session, the node, the three publishers, the subscription and the executor (moved here from main()).
// Build K: the guide's entities: /pico/imu/data instead of /pico/imu/heading, and a second subscription, /pico/imu/std.
static bool entities_create(void) {
    allocator = rcl_get_default_allocator();
    node = rcl_get_zero_initialized_node();
    cmd_vel_subscription = rcl_get_zero_initialized_subscription();
    imu_std_subscription = rcl_get_zero_initialized_subscription();
    wheel_ticks_publisher = rcl_get_zero_initialized_publisher();
    imu_publisher = rcl_get_zero_initialized_publisher();
    drive_status_publisher = rcl_get_zero_initialized_publisher();
    executor = rclc_executor_get_zero_initialized_executor();

    rcl_init_options_t init_options = rcl_get_zero_initialized_init_options();
    if (!check_rcl(rcl_init_options_init(&init_options, allocator), "rcl_init_options_init")) {
        return false;
    }
    rmw_init_options_t *rmw_options = rcl_init_options_get_rmw_init_options(&init_options);
    support_ready =
        check_rcl(rmw_uros_options_set_client_key(client_key, rmw_options), "rmw_uros_options_set_client_key") &&
        check_rcl(rclc_support_init_with_options(&support, 0, NULL, &init_options, &allocator), "rclc_support_init");
    rcl_ret_t fini_result = rcl_init_options_fini(&init_options);   // rcl_init copied what it needs into the context
    (void) fini_result;
    if (!support_ready) {
        return false;
    }

    // The micro-ROS library from Module 5 allows up to 3 publishers and
    // 2 subscriptions, so no library rebuild is needed.
    // CHANGED for Build J (design 4.3): the watchdog is fed between the creation steps. Each entity can take up to 1 s
    // and the session up to 10 x 1 s, so a slow but successful creation could reach the 16 s watchdog; a real hang in
    // any one step still trips it.
    feed_in_create();
    // Build K: the guide's node name (step 10.3 expects the publisher of /pico/imu/data to be pico_fusion)
    if (!check_rcl(rclc_node_init_default(&node, "pico_fusion", "", &support), "rclc_node_init_default")) {
        return false;
    }
    feed_in_create();
    return check_rcl(
            // Best effort: if one message is lost, the next total count still
            // contains every edge, so odometry loses nothing.
            rclc_publisher_init_best_effort(
                &wheel_ticks_publisher,
                &node,
                ROSIDL_GET_MSG_TYPE_SUPPORT(std_msgs, msg, Int32MultiArray),
                "/pico/wheel_ticks"),
            "wheel ticks publisher") &&
        (feed_in_create(), true) &&
        // CHANGED for Xiaohui Chen's car (2026-10-17; AI-assisted: Claude Opus 5.5 via Claude Code). The instructor's
        // heading and drive-status publishers use rclc_publisher_init_default (reliable). A reliable rcl_publish waits
        // for the agent's acknowledgement for up to RMW_UXRCE_PUBLISH_RELIABLE_TIMEOUT (1000 ms in the Module 5
        // library), and the whole loop waits with it: no wheel_ticks, no cmd_vel, no 500 ms drive timeout. On this
        // car's Wi-Fi, a lifted test (floor_logs/lifted_duty_steps) showed wheel_ticks stalls of 1.01-1.04 s while the
        // motors ran, with heading messages missing over the same intervals. Best effort never waits; a lost heading
        // or status message is replaced by the next one (10 Hz heading, status every 1 s). Only tools/run_logger.py
        // subscribes to these two topics, and it already subscribes best effort.
        // Build K: the instructor's IMU publisher (best effort in the guide too) in place of J2's heading publisher.
        check_rcl(
            // Best effort, like all sensor streams: a lost reading is replaced
            // 20 ms later by a newer one, so waiting for a resend is pointless.
            rclc_publisher_init_best_effort(
                &imu_publisher,
                &node,
                ROSIDL_GET_MSG_TYPE_SUPPORT(sensor_msgs, msg, Imu),
                "/pico/imu/data"),
            "IMU publisher") &&
        (feed_in_create(), true) &&
        check_rcl(
            rclc_publisher_init_best_effort(
                &drive_status_publisher,
                &node,
                ROSIDL_GET_MSG_TYPE_SUPPORT(std_msgs, msg, Int32),
                "/pico/drive/status"),
            "drive status publisher") &&
        (feed_in_create(), true) &&
        check_rcl(
            rclc_subscription_init_best_effort(
                &cmd_vel_subscription,
                &node,
                ROSIDL_GET_MSG_TYPE_SUPPORT(geometry_msgs, msg, Twist),
                "/pico/cmd_vel"),
            "cmd_vel subscription") &&
        (feed_in_create(), true) &&
        // Build K: the instructor's /pico/imu/std subscription. CHANGED after the port review (K-B1): best effort,
        // not the guide's reliable. A reliable input stream makes the client send an ACKNACK for every message and
        // agent heartbeat from inside rclc_executor_spin_some, where the send hold never sees it, so on a stalling
        // link a 1 s credit wait there plus one in the next publish could pass the 2 s driving watchdog; and the
        // client acknowledges even when rmw had no buffer for the data. A reliable `ros2 topic pub` still matches a
        // best-effort subscriber; the console line and wheel_ticks TK_IMU_STD_* confirm that a change arrived.
        check_rcl(
            rclc_subscription_init_best_effort(
                &imu_std_subscription,
                &node,
                ROSIDL_GET_MSG_TYPE_SUPPORT(std_msgs, msg, Float32MultiArray),
                "/pico/imu/std"),
            "IMU uncertainty subscription") &&
        check_rcl(
            rclc_executor_init(&executor, &support.context, 2, &allocator),
            "rclc_executor_init") &&
        check_rcl(
            rclc_executor_add_subscription(
                &executor,
                &cmd_vel_subscription,
                &cmd_vel_message,
                cmd_vel_callback,
                ON_NEW_DATA),
            "cmd_vel executor subscription") &&
        check_rcl(
            rclc_executor_add_subscription(
                &executor,
                &imu_std_subscription,
                &imu_std_message,
                imu_std_callback,
                ON_NEW_DATA),
            "IMU uncertainty executor subscription");
}

// Build G: tear everything down without waiting for the (unreachable) agent: destroy timeout 0, every fini attempted,
// errors ignored (fini on an entity that was never created only returns an error).
static void entities_destroy(void) {
    if (support_ready) {
        (void) rmw_uros_set_context_entity_destroy_session_timeout(rcl_context_get_rmw_context(&support.context), 0);
    }
    // (results collected only to satisfy warn_unused_result: a failed fini changes nothing here)
    rcl_ret_t ignored = rcl_publisher_fini(&wheel_ticks_publisher, &node);
    ignored |= rcl_publisher_fini(&imu_publisher, &node);
    ignored |= rcl_publisher_fini(&drive_status_publisher, &node);
    ignored |= rcl_subscription_fini(&cmd_vel_subscription, &node);
    ignored |= rcl_subscription_fini(&imu_std_subscription, &node);   // Build K
    ignored |= rclc_executor_fini(&executor);
    ignored |= rcl_node_fini(&node);
    if (support_ready) {
        ignored |= rclc_support_fini(&support);
    }
    (void) ignored;
    rcl_reset_error();
    support_ready = false;
    session_up = false;
}

// Build G: one time sync. Returns true when the agent answered (the liveness check). The clock offset for the stale-
// command guard is taken only from a fast answer that agrees with the stored offset; three answers that agree with
// each other but not with the stored offset replace it (the stored one was the outlier).
static bool time_sync(void) {
    uint32_t start_us = time_us_32();
    bool answered = rmw_uros_sync_session(50) == RMW_RET_OK;
    uint32_t took_us = time_us_32() - start_us;
    if (!answered) {
        pending_valid = false;
        return false;
    }
    int64_t offset = rmw_uros_epoch_millis() - (int64_t) now_ms();
    if (took_us > SYNC_FAST_US) {
        sync_rejects++;
        pending_valid = false;
    } else if (!have_offset) {
        // The first offset: a reply to an earlier, unanswered sync can be read inside this window, so take the offset
        // only when two fast answers in a row agree (review G2-SYNC-FIRST).
        if (pending_valid && llabs(offset - pending_offset_ms) <= SYNC_AGREE_MS) {
            epoch_offset_ms = offset;
            have_offset = true;
            pending_valid = false;
        } else {
            pending_offset_ms = offset;
            pending_valid = true;
        }
    } else if (llabs(offset - epoch_offset_ms) <= SYNC_AGREE_MS) {
        epoch_offset_ms = offset;
        reject_streak = 0;
    } else {
        sync_rejects++;
        reject_streak = (reject_streak > 0 && llabs(offset - reject_offset_ms) <= SYNC_AGREE_MS) ? reject_streak + 1 : 1;
        reject_offset_ms = offset;
        if (reject_streak >= 3) {
            epoch_offset_ms = offset;
            reject_streak = 0;
        }
    }
    return true;
}

int main(void) {
    // Build A (safety.c): classify this boot before anything else touches the watchdog registers.
    int boot_kind = safety_boot();
    drive_armed = !safety_boot_was_abnormal();
    need_arm_marker = !drive_armed;   // Build G: after an abnormal boot only the arm marker re-arms (ARM_MARKER)
    safety_boot_details(&boot_chip_reset, &boot_watchdog_reason, boot_fault);
    stdio_init_all();
    sleep_ms(1500);
    diag_init();
    tb6612_init();
    drive_control_init();
    encoders_init();
    printf("Encoders ready on GP%d/GP%d (left) and GP%d/GP%d (right).\n",
           ENCODER_LEFT_A_PIN, ENCODER_LEFT_B_PIN, ENCODER_RIGHT_A_PIN, ENCODER_RIGHT_B_PIN);

    // /pico/wheel_ticks carries two numbers: [left, right] total encoder counts.
    // micro-ROS needs the array memory set up in advance.
    // Build D: followed by the diagnostic fields (TK_* above), TK_FIELDS numbers in all.
    wheel_ticks_message.data.data = wheel_ticks_buffer;
    wheel_ticks_message.data.size = TK_FIELDS;
    wheel_ticks_message.data.capacity = TK_FIELDS;
    wheel_ticks_message.layout.dim.data = NULL;
    wheel_ticks_message.layout.dim.size = 0;
    wheel_ticks_message.layout.dim.capacity = 0;
    wheel_ticks_message.layout.data_offset = 0;

    // Build K, from the instructor's pico_fusion.c: the IMU message and the uncertainty array, set up in advance.
    imu_std_message.data.data = imu_std_buffer;
    imu_std_message.data.size = 0;
    imu_std_message.data.capacity = sizeof(imu_std_buffer) / sizeof(imu_std_buffer[0]);
    imu_std_message.layout.dim.data = NULL;
    imu_std_message.layout.dim.size = 0;
    imu_std_message.layout.dim.capacity = 0;
    imu_std_message.layout.data_offset = 0;

    imu_message.header.frame_id.data = imu_frame_id;
    imu_message.header.frame_id.size = strlen(imu_frame_id);
    imu_message.header.frame_id.capacity = sizeof(imu_frame_id);

    safety_phase(PH_WIFI_INIT);
    if (cyw43_arch_init()) {
        printf("Wi-Fi initialization failed.\n");
        return 1;
    }
    cyw43_arch_enable_sta_mode();
    // CHANGED for Build G (2026-10-20; AI-assisted: Claude Opus 5.5 via Claude Code): the watchdog is armed from here
    // on, with the long timeout until a micro-ROS session is up (nothing below blocks for long any more), and the
    // Wi-Fi join runs in the background (wifi_link.c) instead of a 30 s blocking join that rebooted on failure.
    safety_watchdog_arm(WATCHDOG_CONNECT_MS);
    wifi_link_init();

    // The robot can still drive without the IMU, but it will not publish IMU data.
    // Build K: the guide's driver (IMU mode, gyroscope in rad/s) and its console lines.
    safety_phase(PH_IMU_INIT);
    bool imu_ready = bno055_init();
    if (imu_ready) {
        printf("BNO055 ready in IMU mode. Keep the robot still while the gyro calibrates.\n");
    } else {
        printf("BNO055 not found; /pico/imu/data will not be published.\n");
    }

    static picow_udp_transport_context_t transport_context = {
        .agent_ip = ROS_AGENT_IP,
        .agent_port = ROS_AGENT_PORT,
        .pcb = NULL,
        .receive_head = 0,
        .receive_tail = 0,
        .receive_count = 0,
    };
    if (rmw_uros_set_custom_transport(
            false,
            &transport_context,
            picow_udp_transport_open,
            picow_udp_transport_close,
            picow_udp_transport_write,
            picow_udp_transport_read) != RMW_RET_OK) {
        printf("Could not configure the micro-ROS UDP transport.\n");
        return 1;
    }
    client_key = make_client_key();
    printf("micro-ROS Agent at %s:%u, client key 0x%08lx.\n", ROS_AGENT_IP, (unsigned int) ROS_AGENT_PORT,
           (unsigned long) client_key);

    // Build A: the boot report goes out on /pico/drive/status 5 times at 1 Hz after each new session (values >= 1000
    // never collide with the drive statuses 0-2).
    printf("Boot report %ld (kind %d), previous boot %ld%s.\n", (long) safety_boot_report(), boot_kind,
           (long) safety_prev_boot_report(), drive_armed ? "" : "; motion waits for the arm marker on /pico/cmd_vel");
    printf("Boot details: chip_reset 0x%08lx, watchdog reason 0x%lx, previous fault pc 0x%08lx lr 0x%08lx "
           "cfsr 0x%08lx.\n", (unsigned long) boot_chip_reset, (unsigned long) boot_watchdog_reason,
           (unsigned long) boot_fault[0], (unsigned long) boot_fault[1], (unsigned long) boot_fault[2]);
    int boot_reports_left = 0;
    absolute_time_t next_boot_report = get_absolute_time();
    int32_t last_status = DRIVE_STATUS_STOPPED;
    absolute_time_t next_ticks_publish = make_timeout_time_ms(20);
    absolute_time_t next_imu_read = make_timeout_time_ms(100);   // Build K: IMU reads while nothing is published
    absolute_time_t next_status_publish = make_timeout_time_ms(1000);
    absolute_time_t next_log = make_timeout_time_ms(1000);
    uint32_t log_count = 0;          // Build K: the J2 diagnostic lines print every CONSOLE_DIAG_EVERY log lines
    bool clock_reported = false;     // Build K: the guide's "Clock synchronized." line, once
    // Build G: the session supervisor's clocks
    absolute_time_t next_agent_ping = get_absolute_time();
    absolute_time_t next_time_sync = get_absolute_time();
    uint32_t last_alive_ms = 0, session_joins = 0;
    uint32_t no_agent_since_ms = now_ms(), last_forced_rejoin_ms = 0;
    bool forced_rejoin_done = false;
    uint32_t run_watchdog_ms = 0;   // Build G.1: the timeout armed while a session is up (0 = none yet)
    bool ticks_parked = false;      // Build G.1 Flash B: wheel_ticks at the parked rate
#if WIFI_SESSION_TOLERANCE
    // Build J1: the session supervisor's state (see SESSION_QUIET_MS)
    uint32_t last_sync_answered_ms = 0, sync_miss_streak = 0, sync_due_since_ms = 0, last_agent_check_ms = 0;
    uint32_t agent_samples = 0, first_sample_ms = 0;
    bool sync_was_due = false, link_down_episode = false;
#endif
#if WIFI_ROAM_MODE >= 1
    // Build J2: the current delivery-stall episode for the node's service record (wifi_roam_note_stall): its peak silence
    // beyond the sync period, the node it began on, and whether it must not be charged (see STALL_EPISODE_MS)
    uint32_t stall_episode_ms = 0;
    int32_t stall_node = 0;
    bool stall_skip = false;
#endif

    uint32_t last_top_us = time_us_32();
    while (true) {
        safety_watchdog_feed();
        // ADDED for Build G.1 (2026-10-21): while a session is up, WATCHDOG_RUN_MS when driving or commanded within the
        // last second, WATCHDOG_PARKED_MS otherwise (safety.h); re-armed only when that changes.
        bool parked_now = last_status != DRIVE_STATUS_DRIVING && now_ms() - last_command_rx_ms > 1000;
        wifi_link_set_driving(last_status == DRIVE_STATUS_DRIVING);   // Build J: the radio guard (verify NEW-2)
        if (!parked_now && ticks_parked) {
            next_ticks_publish = get_absolute_time();   // Flash B: commanded again, so back to 50 Hz at once
        }
        ticks_parked = parked_now;
        if (session_up) {
#if WIFI_SESSION_TOLERANCE
            // Build J1 (design review must-fix): a kept session no longer means a working link, so the long watchdog
            // whenever the link is not up or in its grace period (rejoins block on the radio).
            uint32_t want_ms = wifi_link_busy() ? WATCHDOG_CONNECT_MS
                                                : parked_now ? WATCHDOG_PARKED_MS : WATCHDOG_RUN_MS;
            send_hold_cap_ms = parked_now ? SEND_HOLD_MAX_PARKED_MS : SEND_HOLD_MAX_DRIVING_MS;
            if (sends_held() && (int32_t) (picow_udp_last_rx_ms() - last_stall_ms) > 0) {
                send_hold_until_ms = now_ms();   // verify J-TEL-1: the agent got through after the stall: resume
            }
            if (!parked_now) {
                // review J-TEL-1 / J1-6: a long hold set while parked must not hold 50 Hz telemetry once driving starts
                send_hold_ms = sat(send_hold_ms, SEND_HOLD_MAX_DRIVING_MS);
                if (sends_held() && (int32_t) (send_hold_until_ms - (last_stall_ms + SEND_HOLD_MAX_DRIVING_MS)) > 0) {
                    send_hold_until_ms = last_stall_ms + SEND_HOLD_MAX_DRIVING_MS;
                }
            }
#else
            uint32_t want_ms = parked_now ? WATCHDOG_PARKED_MS : WATCHDOG_RUN_MS;
#endif
            if (want_ms != run_watchdog_ms) {
                safety_watchdog_arm(want_ms);
                run_watchdog_ms = want_ms;
            }
        }
        // Build D: time every pass and every step that can block (diag.h).
        uint32_t top_us = time_us_32();
        diag_step(DIAG_STEP_LOOP, top_us - last_top_us);
        last_top_us = top_us;
        loop_passes++;

        // Build G: the Wi-Fi link (wifi_link.c). No radio call unless the link changes state.
        safety_phase(PH_WIFI_SUPERVISE);
#if WIFI_ROAM_MODE >= 1
        {
            // Build J2 (review FIXCHECK-J2-R1): the session's budget, so a chip-roam grace cannot outlast it
            uint32_t silent = now_ms() - last_alive_ms;
            wifi_link_set_session_left_ms(!session_up ? UINT32_MAX
                                          : silent >= SESSION_LOST_J1_MS ? 0 : SESSION_LOST_J1_MS - silent);
        }
#endif
        bool link_up = wifi_link_update(now_ms(), last_status != DRIVE_STATUS_DRIVING);
        if (wifi_link_gave_up()) {
            printf("Wi-Fi: no link for %d s; rebooting.\n", WIFI_REBOOT_AFTER_MS / 1000);
            drive_control_stop();
            return 1;   // safety.c _exit: motors off, reboot
        }

#if WIFI_SESSION_TOLERANCE
        // Build J1: the micro-ROS session rides through delivery stalls and Wi-Fi rejoins (see SESSION_QUIET_MS).
        if (session_up) {
            uint32_t t = now_ms();
            if (sync_pending && rmw_uros_epoch_synchronized()) {
                // the reply to an unanswered sync arrived late (applied during a later spin): the agent is alive
                last_alive_ms = t;
                last_sync_answered_ms = t;
                sync_miss_streak = 0;
                sync_pending = false;
                agent_samples = 0;   // review J1-3: any answer clears the agent-lost samples
            }
            bool sync_due = time_reached(next_time_sync);
            if (sync_due && !sync_was_due) {
                sync_due_since_ms = t;
            }
            sync_was_due = sync_due;
            if (link_up && sync_due && (!sends_held() || t - sync_due_since_ms >= SYNC_HOLD_MAX_MS)) {
                safety_phase(PH_TIME_SYNC);
                uint32_t sync_start_us = time_us_32();
                bool answered = time_sync();
                note_send(sync_start_us);
                if (answered) {
                    last_alive_ms = now_ms();
                    last_sync_answered_ms = last_alive_ms;
                    sync_miss_streak = 0;
                    agent_samples = 0;   // review J1-3
                } else {
                    sync_misses++;
                    sync_miss_streak++;
                }
                sync_pending = !answered;
                uint32_t shift = sync_miss_streak <= 1 ? 0 : sync_miss_streak - 1;
                uint32_t retry_ms = SYNC_RETRY_MS << (shift > 2 ? 2 : shift);   // 250, 500, then 1000 ms
                next_time_sync = make_timeout_time_ms(answered ? SYNC_PERIOD_MS : sat(retry_ms, SYNC_RETRY_MAX_MS));
                sync_was_due = false;
            }
            // Proof of life: any datagram from the agent (picow_udp_transport.h), or cmd_vel DATA.
            uint32_t rx_ms = picow_udp_last_rx_ms();
            if (rx_ms != 0 && (int32_t) (rx_ms - last_alive_ms) > 0) {
                last_alive_ms = rx_ms;
            }
            uint32_t data_ms = last_data_ms;
            if ((int32_t) (data_ms - last_alive_ms) > 0) {
                last_alive_ms = data_ms;
            }
            t = now_ms();
            uint32_t silence = t - last_alive_ms;
            if (!link_up) {
                link_down_episode = true;
            } else if (link_down_episode) {
                link_down_episode = false;
                links_survived++;
                printf("micro-ROS: the Wi-Fi link is back; session %lu kept.\n", (unsigned long) sessions);
            }
            int previous_state = session_state;
            session_state = !link_up ? SESSION_SUSPENDED
                          : silence < SESSION_QUIET_MS ? SESSION_ACTIVE
                          : silence < DISARM_SILENCE_MS ? SESSION_QUIET : SESSION_SILENT;
#if WIFI_ROAM_MODE >= 1
            // Build J2: the current node's service record (wifi_roam.c, design 4.4): service time while parked on a
            // working link, and each completed stall episode charged to the node it began on.
            // CHANGED after the J2 review (J2-ROAM-1/2, J2-R3): a parked session hears from the agent only once per 1 s
            // sync, so the stall is the silence beyond SYNC_PERIOD_MS (the raw silence reached 1 s every second and
            // charged a healthy node about 30 stall-s/min). An episode with a link loss (the block's business), a proven
            // agent restart or a session rebuild is not charged, and one episode charges at most STALL_CHARGE_MAX_MS, so
            // an agent pause cannot pin a node at the 12 dB cap (an answered probe proves nothing: the stall may just
            // have ended; fix verification FIXCHECK-J2-ROAM-2).
            wifi_roam_tick(t, parked_now && link_up);
            uint32_t excess = silence > SYNC_PERIOD_MS ? silence - SYNC_PERIOD_MS : 0;
            if (!link_up) {
                stall_skip = true;
            }
            if (excess >= STALL_EPISODE_MS) {
                if (stall_episode_ms == 0) {
                    stall_node = wifi_roam_current();
                }
                if (excess > stall_episode_ms) {
                    stall_episode_ms = excess;
                }
            } else if (stall_episode_ms > 0 || stall_skip) {
                if (stall_episode_ms > 0 && !stall_skip && parked_now) {
                    wifi_roam_note_stall(stall_node, sat(stall_episode_ms - STALL_FREE_MS, STALL_CHARGE_MAX_MS));
                }
                stall_episode_ms = 0;
                stall_skip = false;
            }
#endif
            if (session_state == SESSION_ACTIVE && previous_state != SESSION_ACTIVE) {
                // verify J-TEL-3: back to the parked tick rate (Build K: 50 Hz) and the normal poll rate at once
                absolute_time_t soon = make_timeout_time_ms(TICKS_PARKED_PERIOD_MS);
                if (absolute_time_diff_us(soon, next_ticks_publish) > 0) {
                    next_ticks_publish = soon;
                }
                wifi_link_poll_normal(t);
            }
            // The wheels already stopped through the 500 ms command timeout. A host may still be running a pattern, so
            // after a silence of 3 s or more the car waits for the arm marker, as after a rebuild (review G-SAFE-1): seen
            // here while the silence lasts, or through the transport's latch when it ended inside a blocking call
            // (review J1-1; cmd_vel_callback checks the latch too).
            if (picow_udp_take_long_gap()) {
                disarm_for_silence(PICOW_UDP_LONG_GAP_MS, "seen when the gap ended");
            }
            if (silence >= DISARM_SILENCE_MS) {
                disarm_for_silence(silence, "ongoing");
            }
            // The agent-lost check (two "unknown client" pongs): only parked with the 8 s watchdog, link up, no send hold,
            // after a run of unanswered syncs (review J1-4).
            bool agent_gone = false;
            if (link_up && parked_now && !sends_held() && sync_miss_streak >= AGENT_CHECK_MISSES &&
                t - last_sync_answered_ms >= AGENT_CHECK_SILENT_MS && !rmw_uros_epoch_synchronized() &&
                t - last_agent_check_ms >= AGENT_CHECK_EVERY_MS) {
                last_agent_check_ms = t;
                safety_phase(PH_PING);
                uint32_t infos_before = picow_udp_info_count();
                uint32_t ping_start_us = time_us_32();
                bool pinged = rmw_uros_ping_agent(200, 1) == RMW_RET_OK;
                bool new_info = picow_udp_info_count() != infos_before;
                note_send_allowing(ping_start_us, pinged || new_info ? 0 : 200000);
                if (rmw_uros_epoch_synchronized() || pinged) {
                    // a late time-sync reply arrived during the ping, or the agent answered from inside our session:
                    // the session is alive (review J-TAP-1, J1-3, J1-12)
                    last_alive_ms = now_ms();
                    agent_samples = 0;
                    if (rmw_uros_epoch_synchronized()) {
                        last_sync_answered_ms = last_alive_ms;
                        sync_miss_streak = 0;
                        sync_pending = false;
                    }
                } else if (new_info && picow_udp_last_info_status() == 0) {
                    // the agent answered "unknown client": it no longer has this session (restarted)
                    if (agent_samples > 0 && t - first_sample_ms > AGENT_CHECK_WINDOW_MS) {
                        agent_samples = 0;
                    }
                    if (agent_samples == 0) {
                        first_sample_ms = t;
                    }
                    agent_gone = ++agent_samples >= 2;
#if WIFI_ROAM_MODE >= 1
                    stall_skip = true;   // review J2-ROAM-2: the agent restarted; not the node's doing
#endif
                }
                // no answer at all: a link problem, which proves nothing either way
                silence = now_ms() - last_alive_ms;   // review J1-12: the 20 s rule below sees what the probe proved
            }
            uint32_t ip = cyw43_state.netif[CYW43_ITF_STA].ip_addr.addr;
            bool ip_changed = link_up && ip != 0 && session_ip != 0 && ip != session_ip;
            bool too_long = silence >= SESSION_LOST_J1_MS;
            if (agent_gone || too_long || ip_changed) {
                const char *why = agent_gone ? "the agent no longer knows this session"
                                : too_long ? "20 s without a word from the agent" : "the IP address changed";
                if (agent_gone) {
                    rebuilds_agent++;
                } else if (too_long) {
                    rebuilds_silence++;
                } else {
                    rebuilds_ip++;
                }
                printf("micro-ROS: session lost (%s; last word %lu ms ago); motors stopped, reconnecting.\n", why,
                       (unsigned long) silence);
                drive_control_stop();
                safety_watchdog_arm(WATCHDOG_CONNECT_MS);
                run_watchdog_ms = 0;
                safety_phase(PH_SESSION);
                entities_destroy();
                session_state = SESSION_DOWN;
                agent_samples = 0;
                link_down_episode = false;
#if WIFI_ROAM_MODE >= 1
                stall_episode_ms = 0;   // review J2-ROAM-2: the new session must not charge the old one's silence
                stall_skip = false;
#endif
                next_agent_ping = make_timeout_time_ms(AGENT_PING_PERIOD_MS);
                // review J1-8: the forced-rejoin clock runs from the last proof of life, not from this rebuild
                no_agent_since_ms = link_up ? last_alive_ms : now_ms();
                forced_rejoin_done = false;
            }
        } else if (!link_up) {
            no_agent_since_ms = now_ms();   // only time with the link up counts toward a forced rejoin
            forced_rejoin_done = false;
        } else if (now_ms() - no_agent_since_ms > REJOIN_AFTER_J1_MS && !forced_rejoin_done &&
                   wifi_link_radio_evidence() &&
                   (last_forced_rejoin_ms == 0 || now_ms() - last_forced_rejoin_ms > REJOIN_EVERY_MS)) {
            // J1: a stopped agent or Spark never causes a rejoin; only radio evidence of a dead association does.
            last_forced_rejoin_ms = now_ms();
            forced_rejoin_done = true;
            forced_rejoins++;
            wifi_link_force_rejoin(now_ms(), "no agent for 30 s and the radio doubts the association");
        } else if (time_reached(next_agent_ping)) {
            next_agent_ping = make_timeout_time_ms(AGENT_PING_PERIOD_MS);
            safety_phase(PH_AGENT_WAIT);
            if (rmw_uros_ping_agent(100, 1) == RMW_RET_OK) {
                printf("micro-ROS Agent connected.\n");   // Build K: the guide's line, before each session is made
                safety_phase(PH_SESSION);
                if (entities_create()) {
                    session_up = true;
                    sessions++;
                    session_joins = wifi_link_joins();
                    session_ip = cyw43_state.netif[CYW43_ITF_STA].ip_addr.addr;
                    picow_udp_reset_latches();   // a new session starts without an old gap
                    quarantine_on = false;
                    last_alive_ms = now_ms();
                    last_data_ms = last_alive_ms;
                    last_sync_answered_ms = last_alive_ms;
                    sync_miss_streak = 0;
                    sync_pending = false;
                    session_state = SESSION_ACTIVE;
                    safety_phase(PH_TIME_SYNC);
                    bool synced = time_sync();
                    next_time_sync = make_timeout_time_ms(synced ? SYNC_PERIOD_MS : 200);
                    // Build A's rule, extended to reconnects: a host may still be running a pattern, so after a
                    // reconnect the car waits for the arm marker (ARM_MARKER) before it drives again.
                    if (sessions > 1) {
                        drive_armed = false;
                        need_arm_marker = true;
                    }
                    boot_reports_left = 5;
                    next_boot_report = make_timeout_time_ms(500);
                    printf("micro-ROS: session %lu ready (time sync %s)%s.\n", (unsigned long) sessions,
                           synced ? "ok" : "failed", drive_armed ? "" : "; motion waits for the arm marker on /pico/cmd_vel");
                    // Build K: the guide's line (its /pico/imu/data starts once the gyro is calibrated and the clock is set)
                    printf("micro-ROS node ready. Publishing /pico/wheel_ticks and /pico/imu/data, "
                           "listening on /pico/cmd_vel.\n");
                    safety_watchdog_arm(WATCHDOG_RUN_MS);
                    run_watchdog_ms = WATCHDOG_RUN_MS;   // the next pass switches to WATCHDOG_PARKED_MS if parked
                } else {
                    printf("micro-ROS: entity creation failed; retrying.\n");
                    entities_destroy();
                }
            }
        }
        (void) session_joins;   // J1 keeps the session across rejoins (the Build I rule below used it)
#else
        // Build G: the micro-ROS session. Lost when the link goes, when the Wi-Fi had to rejoin (a new association
        // can mean a new address mapping on the agent side), or when the agent stops answering pings.
        if (session_up) {
            if (sync_pending && rmw_uros_epoch_synchronized()) {
                // the reply to an unanswered sync arrived late (the library applies it during a later spin): the agent
                // is alive. No clock offset is taken from it. Checked before a due retry, which would clear the flag.
                last_alive_ms = now_ms();
                sync_pending = false;
            }
            if (time_reached(next_time_sync) && !sends_held()) {   // Flash B: held syncs go out when the hold ends
                safety_phase(PH_TIME_SYNC);
                uint32_t sync_start_us = time_us_32();
                bool answered = time_sync();
                note_send(sync_start_us);
                if (answered) {
                    last_alive_ms = now_ms();
                } else {
                    sync_misses++;
                }
                sync_pending = !answered;
                // review G2-LIVE-1: retry an unanswered sync soon, so a ~2 s stall gets many tries, not three
                next_time_sync = make_timeout_time_ms(answered ? SYNC_PERIOD_MS : SYNC_RETRY_MS);
            }
            uint32_t data_ms = last_data_ms;
            if ((int32_t) (data_ms - last_alive_ms) > 0) {
                last_alive_ms = data_ms;
            }
            bool lost = !link_up || wifi_link_joins() != session_joins ||
                        now_ms() - last_alive_ms > SESSION_LOST_MS;
            if (lost) {
                printf("micro-ROS: session lost (link %d, joins %lu -> %lu, last answer %lu ms ago); motors stopped, "
                       "reconnecting.\n", link_up ? 1 : 0, (unsigned long) session_joins,
                       (unsigned long) wifi_link_joins(), (unsigned long) (now_ms() - last_alive_ms));
                rebuilds_j0++;   // Build J0: counted for the J0/J1 comparison
                drive_control_stop();
                safety_watchdog_arm(WATCHDOG_CONNECT_MS);
                run_watchdog_ms = 0;
                safety_phase(PH_SESSION);
                entities_destroy();
                next_agent_ping = make_timeout_time_ms(AGENT_PING_PERIOD_MS);
                no_agent_since_ms = now_ms();
                forced_rejoin_done = false;
            }
        } else if (!link_up) {
            no_agent_since_ms = now_ms();   // only time with the link up counts toward a forced rejoin
            forced_rejoin_done = false;
        } else if (now_ms() - no_agent_since_ms > REJOIN_AFTER_MS && !forced_rejoin_done &&
                   (last_forced_rejoin_ms == 0 || now_ms() - last_forced_rejoin_ms > REJOIN_EVERY_MS)) {
            // Review G-WIFI-1: the driver can keep saying "up" after the radio lost its node. No agent answer for this
            // long: rejoin once (if the agent is merely stopped, this costs one rejoin a minute and nothing else).
            last_forced_rejoin_ms = now_ms();
            forced_rejoin_done = true;
            forced_rejoins++;   // Build J0: counted for the comparison (review J-TEL-4)
            wifi_link_force_rejoin(now_ms(), "no agent answer while the link looked up");
        } else if (time_reached(next_agent_ping)) {
            next_agent_ping = make_timeout_time_ms(AGENT_PING_PERIOD_MS);
            safety_phase(PH_AGENT_WAIT);
            if (rmw_uros_ping_agent(100, 1) == RMW_RET_OK) {
                printf("micro-ROS Agent connected.\n");   // Build K: the guide's line, before each session is made
                safety_phase(PH_SESSION);
                if (entities_create()) {
                    session_up = true;
                    sessions++;
                    session_joins = wifi_link_joins();
                    last_alive_ms = now_ms();
                    last_data_ms = last_alive_ms;
                    sync_pending = false;
                    safety_phase(PH_TIME_SYNC);
                    bool synced = time_sync();
                    next_time_sync = make_timeout_time_ms(synced ? SYNC_PERIOD_MS : 200);
                    // Build A's rule, extended to reconnects: a host may still be running a pattern, so after a
                    // reconnect the car waits for the arm marker (ARM_MARKER) before it drives again.
                    if (sessions > 1) {
                        drive_armed = false;
                        need_arm_marker = true;
                    }
                    boot_reports_left = 5;
                    next_boot_report = make_timeout_time_ms(500);
                    printf("micro-ROS: session %lu ready (time sync %s)%s.\n", (unsigned long) sessions,
                           synced ? "ok" : "failed", drive_armed ? "" : "; motion waits for the arm marker on /pico/cmd_vel");
                    // Build K: the guide's line (its /pico/imu/data starts once the gyro is calibrated and the clock is set)
                    printf("micro-ROS node ready. Publishing /pico/wheel_ticks and /pico/imu/data, "
                           "listening on /pico/cmd_vel.\n");
                    safety_watchdog_arm(WATCHDOG_RUN_MS);
                    run_watchdog_ms = WATCHDOG_RUN_MS;   // the next pass switches to WATCHDOG_PARKED_MS if parked
                } else {
                    printf("micro-ROS: entity creation failed; retrying.\n");
                    entities_destroy();
                }
            }
        }
        session_state = session_up ? SESSION_ACTIVE : SESSION_DOWN;   // Build J0: telemetry only
#endif
        // Build J1: nothing is sent while the link is down (it would fail); in J0 a session implies a link.
        bool can_send = session_up && link_up;
        // J1: a lighter load (design 4.3) while the session is not active: ticks every 500 ms and no heading while parked
        bool quiet = WIFI_SESSION_TOLERANCE && session_up && session_state != SESSION_ACTIVE;

        if (session_up) {
            safety_phase(PH_SPIN);
            uint32_t spin_start_us = time_us_32();
            rclc_executor_spin_some(&executor, RCL_MS_TO_NS(10));
            diag_step(DIAG_STEP_SPIN, time_us_32() - spin_start_us);
            // review J1-2: once a quarantine is active, take every held command now (the transport queue and rmw's own
            // input history), inside the window, before any blocking step; then keep the window open while held
            // datagrams still wait in the receive queue.
            if (quarantine_active(now_ms())) {
                for (int i = 0; i < 8; i++) {
                    uint32_t before = cmd_callbacks;
                    rclc_executor_spin_some(&executor, 0);
                    if (cmd_callbacks == before) {
                        break;
                    }
                }
                if (picow_udp_queue_count() > 0) {
                    quarantine_until_ms = now_ms() + QUARANTINE_MS;
                }
            }
        } else {
            sleep_ms(10);   // the loop's usual pace, without the executor's 10 ms wait
        }

        safety_phase(PH_VSYS);
        diag_sample_vsys();

        safety_phase(PH_DRIVE);
        int32_t status = drive_control_update(now_ms());
        if (status == DRIVE_STATUS_TIMEOUT_STOP && last_status != DRIVE_STATUS_TIMEOUT_STOP) {
            printf("No /pico/cmd_vel for 500 ms; wheels stopped.\n");
        }
        if (can_send && (status != last_status || time_reached(next_status_publish))) {
            if (sends_held()) {
                next_status_publish = get_absolute_time();   // Flash B: goes out when the hold ends
            } else {
                safety_phase(PH_STATUS_PUB);
                publish_drive_status(status);
                next_status_publish = make_timeout_time_ms(1000);
            }
        }
        last_status = status;

        if (can_send && boot_reports_left > 0 && time_reached(next_boot_report) && !sends_held()) {
            safety_phase(PH_STATUS_PUB);
            publish_drive_status(safety_boot_report());
            boot_reports_left--;
            next_boot_report = make_timeout_time_ms(1000);
        }

        // 50 Hz (Flash B to J2: 10 Hz while parked): total encoder counts for the odometry node
        // Build K: 50 Hz while parked too (TICKS_PARKED_PERIOD_MS), and the IMU message right after the counts.
        if (can_send && time_reached(next_ticks_publish) && !sends_held()) {
            safety_phase(PH_TICKS_PUB);
            encoders_read(&wheel_ticks_buffer[TK_LEFT], &wheel_ticks_buffer[TK_RIGHT]);
            fill_diag_fields(status, imu_ready);
            diag_reset(DIAG_WIN_TICKS);
            ticks_sent++;
            uint32_t publish_start_us = time_us_32();
            if (rcl_publish(&wheel_ticks_publisher, &wheel_ticks_message, NULL) !=
                RCL_RET_OK) {
                rcl_reset_error();
                publish_failures++;
            }
            uint32_t ticks_send_us = time_us_32() - publish_start_us;   // Build K (K-B6)
            diag_step(DIAG_STEP_PUB, ticks_send_us);
            note_send(publish_start_us);

            // CHANGED for Build K (2026-10-25; AI-assisted: Claude Opus 5.5 via Claude Code): the IMU, read and published
            // back to back with the counts, as in the instructor's 50 Hz block (J2 read a heading at 10 Hz on its own).
            if (imu_ready) {
                imu_sample();
                safety_phase(PH_IMU_PUB);
                // Guide: wait for the first full gyro calibration before publishing, so the EKF never starts from an
                // uncalibrated heading. Build K also waits for the vetted clock offset (the message's stamp, see
                // fill_imu_message), skips a reading when the counts' send has just started a send hold (Flash B),
                // and sends none while the session is quiet and the car parked (J1's lighter load, as J2's heading).
                // After the review (K-B6): none either when the counts' send took IMU_SKIP_AFTER_SEND_US or more
                // without starting a hold, so a slow radio cannot cost two ~0.2 s sends in one pass.
                if (imu_reading_valid && gyro_was_calibrated && have_offset && !sends_held() && !(quiet && parked_now) &&
                    ticks_send_us < IMU_SKIP_AFTER_SEND_US) {
                    fill_imu_message(&imu_reading, calibration.gyro == 3);
                    uint32_t imu_pub_start_us = time_us_32();
                    if (rcl_publish(&imu_publisher, &imu_message, NULL) != RCL_RET_OK) {
                        rcl_reset_error();
                        publish_failures++;
                    } else {
                        imu_sent++;
                    }
                    diag_step(DIAG_STEP_PUB, time_us_32() - imu_pub_start_us);
                    note_send(imu_pub_start_us);
                }
            }

            uint32_t period_ms = !parked_now ? TICKS_PERIOD_MS : quiet ? TICKS_QUIET_PERIOD_MS : TICKS_PARKED_PERIOD_MS;
            next_ticks_publish = delayed_by_ms(next_ticks_publish, period_ms);
            if (time_reached(next_ticks_publish)) {
                next_ticks_publish = make_timeout_time_ms(period_ms);
            }
        } else if (imu_ready && !can_send && time_reached(next_imu_read)) {
            // Build K: no session (or no link): keep reading at 10 Hz for the console's yaw and the calibration gate.
            imu_sample();
            next_imu_read = make_timeout_time_ms(100);
        }

        // Build G: one Wi-Fi chip query at most (RSSI, BSSID or channel in turn), timed as DIAG_STEP_RADIO, and only
        // while parked: each query is a blocking radio call that can stall the loop for a second or more (review
        // G-BLK-1; Build E removed such a call from the driving loop for that reason).
        bool parked = status != DRIVE_STATUS_DRIVING && now_ms() - last_command_rx_ms > 1000;
        // Build J1 (design 4.3, review WL-J1-2 / J-TAP-4): slower polling only while the session is quiet (in SILENT and
        // with the session down the zombie check needs the normal rate), and none within 1 s of a bus-credit timeout.
        wifi_event_counts_t radio_ec;
        wifi_events_counts(&radio_ec);
        bool credit_trouble = WIFI_SESSION_TOLERANCE && radio_ec.last_stall_timeout_ms != 0 &&
                              now_ms() - radio_ec.last_stall_timeout_ms < 1000;
        wifi_link_poll_radio(now_ms(), parked && !credit_trouble,
                             session_up && run_watchdog_ms != 0 ? run_watchdog_ms : WATCHDOG_CONNECT_MS,
                             WIFI_SESSION_TOLERANCE && session_state == SESSION_QUIET);

        if (time_reached(next_log)) {
            safety_phase(PH_LOG);
            uint32_t log_start_us = time_us_32();
            // CHANGED for Build E (2026-10-19): Build D read the Wi-Fi chip's VBUS GPIO here (cyw43_arch_gpio_get), an
            // SPI request that once took 1.0 s after a battery power-up (floor_logs/d16_vsys_after_move, log step
            // 1,008,844 us) and froze the main loop. VSYS tells the same: about 4.5 V on USB, 3.4 V from the AMS1117.
            vbus_present = diag_vsys_max_mv(DIAG_WIN_LOG) > 4200;
            // CHANGED for Build K (2026-10-25; AI-assisted: Claude Opus 5.5 via Claude Code): the instructor's 1 Hz
            // calibration read and Ticks line (pico_fusion.c), word for word; the guide's step 10.2 / item 4 look for
            // "gyro 3" here. J2's three diagnostic lines below now print every CONSOLE_DIAG_EVERY seconds (their worst
            // cases cover that window), so the guide's lines stay readable in the serial console; the same numbers go
            // out at 50 Hz in /pico/wheel_ticks, and Wi-Fi chip events still print as they come.
            // ADDED for Build K rev b (review round 2, runtime lens): a BNO055 missed at boot (seen on this car on
            // 2026-10-22, a loose wire) is looked for again every 5 s; bno055_setup_imu_mode checks the chip ID first.
            if (!imu_ready && log_count % 5 == 0 && bno055_setup_imu_mode()) {
                imu_ready = true;
                imu_resetups++;
                printf("BNO055 found after boot; IMU mode set up. Keep the robot still while the gyro calibrates.\n");
            }
            if (imu_ready) {
                calibration_read_ok = bno055_read_calibration(&calibration);
                // ADDED for Build K rev b (AI-assisted: Claude Opus 5.5 via Claude Code): a BNO055 that restarted (a
                // supply blip on its wires resets it into CONFIG mode, fusion off: all-zero quaternion, CALIB_STAT 0)
                // is set up in IMU mode again (~50 ms, bno055_setup_imu_mode). Its heading then restarts at 0 and its
                // gyro recalibrates; until gyro 3 the IMU messages carry 100x the variance (the guide's rule), so the
                // EKF leans on the wheels meanwhile.
                bno055_state_t st;
                if (bno055_read_state(&st)) {
                    imu_state = st;
                    if (st.mode != 0x08) {
                        imu_resetups++;
                        bool again = bno055_setup_imu_mode();
                        printf("BNO055 was in mode 0x%02X (status %u, error %u), not IMU mode; set up again: %s.\n",
                               (unsigned) st.mode, (unsigned) st.status, (unsigned) st.error, again ? "ok" : "FAILED");
                        imu_fail_streak = 0;   // read at the normal rate again at once
                    }
                }
            }
            if (have_offset && !clock_reported) {
                printf("Clock synchronized.\n");   // the guide's line; Build K: the vetted offset (time_sync) exists
                clock_reported = true;
            }
            int32_t left = 0, right = 0;
            encoders_read(&left, &right);
            printf("Ticks L %ld  R %ld  (errors %lu) | yaw %.1f deg  gyro z %+.3f rad/s | "
                   "cal sys %u gyro %u accel %u | drive %ld | %lu commands\n",
                   (long) left, (long) right, (unsigned long) encoders_error_count(),
                   imu_reading_valid ? yaw_degrees(&imu_reading) : 0.0f,
                   imu_reading_valid ? imu_reading.gz : 0.0f,
                   calibration.system, calibration.gyro, calibration.accel,
                   (long) status, (unsigned long) commands_received);
            bool diag_lines = (log_count++ % CONSOLE_DIAG_EVERY) == 0;
            // Build D: the last second's worst cases (diag.h). Build K: the last CONSOLE_DIAG_EVERY seconds'.
            float duty_left, duty_right;
            drive_control_duties(&duty_left, &duty_right);
            if (diag_lines) {
            printf("Diag up %lu ms | VSYS %ld-%ld mV | loop max %lu us (spin %lu, pub %lu, imu %lu, log %lu) | "
                   "duty L %+.2f R %+.2f STBY %d | edges %lu | link %d | USB %d | fails imu %lu pub %lu | "
                   "boot %ld\n",
                   (unsigned long) now_ms(), (long) diag_vsys_min_mv(DIAG_WIN_LOG),
                   (long) diag_vsys_max_mv(DIAG_WIN_LOG),
                   (unsigned long) diag_step_max_us(DIAG_WIN_LOG, DIAG_STEP_LOOP),
                   (unsigned long) diag_step_max_us(DIAG_WIN_LOG, DIAG_STEP_SPIN),
                   (unsigned long) diag_step_max_us(DIAG_WIN_LOG, DIAG_STEP_PUB),
                   (unsigned long) diag_step_max_us(DIAG_WIN_LOG, DIAG_STEP_IMU),
                   (unsigned long) diag_step_max_us(DIAG_WIN_LOG, DIAG_STEP_LOG),
                   duty_left, duty_right, (sio_hw->gpio_out & (1u << TB6612_STBY_PIN)) ? 1 : 0,
                   (unsigned long) encoders_edge_count(),
                   cyw43_tcpip_link_status(&cyw43_state, CYW43_ITF_STA), vbus_present ? 1 : 0,
                   (unsigned long) imu_failures, (unsigned long) publish_failures,
                   (long) safety_boot_report());
            // Build G: the radio and the two supervisors.
            printf("Wi-Fi RSSI %ld dBm | node ..%06lx ch %ld | joins %lu fails %lu losses %lu roams %lu | "
                   "session %s (%lu made, %lu sync misses, %lu rejects) | clock %s | stale cmds %lu, last age %ld ms | "
                   "radio max %lu us | send stalls %lu\n",
                   (long) wifi_link_rssi_dbm(), (unsigned long) wifi_link_bssid_low(), (long) wifi_link_channel(),
                   (unsigned long) wifi_link_joins(), (unsigned long) wifi_link_join_failures(),
                   (unsigned long) wifi_link_losses(), (unsigned long) wifi_link_bssid_changes(),
                   session_up ? "up" : "down", (unsigned long) sessions, (unsigned long) sync_misses,
                   (unsigned long) sync_rejects, have_offset ? "ok" : "none", (unsigned long) stale_commands,
                   (long) last_command_age_ms,
                   (unsigned long) diag_step_max_us(DIAG_WIN_LOG, DIAG_STEP_RADIO),
                   (unsigned long) send_stalls);
            }   // Build K: end of the CONSOLE_DIAG_EVERY lines (Diag, Wi-Fi)
            // ADDED for Build J: the chip's events since the last line (wifi_events.c), and the session supervisor.
            wifi_event_t events[8];
            uint32_t n_events = wifi_events_take(events, 8);
            for (uint32_t i = 0; i < n_events; i++) {
                const char *name = wifi_events_name(events[i].type);
                if (name != NULL) {
                    printf("Wi-Fi event %s", name);
                } else {
                    printf("Wi-Fi event %u", (unsigned) events[i].type);
                }
                printf(" at %lu ms: flags 0x%x, status %lu, reason %lu\n", (unsigned long) events[i].ms,
                       (unsigned) events[i].flags, (unsigned long) events[i].status, (unsigned long) events[i].reason);
            }
            wifi_event_counts_t ec;
            wifi_events_counts(&ec);
            uint32_t rx_ms = picow_udp_last_rx_ms();
            if (diag_lines) {   // Build K
            printf("Build J%d: link state %ld, session state %d, last agent datagram %ld ms ago (%lu received, %lu "
                   "dropped) | disarms %lu, quarantined %lu, rebuilds %lu/%lu/%lu/%lu, kept %lu, forced rejoins %lu | "
                   "events %lu (LINK down %lu up %lu, kicks %lu/%lu/%lu, roam %lu/%lu/%lu, overruns %lu) | "
                   "timeouts credit %lu ioctl %lu send %lu | netif down %lu up %lu | PM %ld\n",
                   WIFI_ROAM_MODE >= 1 ? 2 : WIFI_SESSION_TOLERANCE ? 1 : 0, (long) wifi_link_state_code(), session_state,
                   rx_ms == 0 ? -1L : (long) (now_ms() - rx_ms), (unsigned long) picow_udp_rx_count(),
                   (unsigned long) picow_udp_rx_drops(), (unsigned long) silence_disarms,
                   (unsigned long) quarantine_drops, (unsigned long) rebuilds_agent, (unsigned long) rebuilds_silence,
                   (unsigned long) rebuilds_ip, (unsigned long) rebuilds_j0, (unsigned long) links_survived,
                   (unsigned long) forced_rejoins, (unsigned long) ec.events, (unsigned long) ec.link_downs,
                   (unsigned long) ec.link_ups, (unsigned long) ec.deauth_ind, (unsigned long) ec.disassoc_ind,
                   (unsigned long) ec.disassoc, (unsigned long) ec.roam, (unsigned long) ec.roam_prep,
                   (unsigned long) ec.roam_start, (unsigned long) ec.overruns, (unsigned long) ec.stall_timeouts,
                   (unsigned long) ec.ioctl_timeouts, (unsigned long) ec.send_failures,
                   (unsigned long) wifi_link_netif_downs(), (unsigned long) wifi_link_netif_ups(),
                   (long) wifi_link_pm());
#if WIFI_ROAM_MODE >= 1
            printf("Build J2: node ..%06lx for %lu s (service %lu.%lu stall-s/min, penalty %ld dB) | chip roams %lu, ARPs "
                   "%lu, graces held %lu | settings %s (checks %lu, drift %lu) | last host join ..%06lx (lead %ld dB, %lu "
                   "heard; %lu by score) | blocked %lu\n", (unsigned long) wifi_roam_current(),
                   (unsigned long) wifi_roam_dwell_s(now_ms()), (unsigned long) (wifi_roam_service_x10(wifi_roam_current()) / 10),
                   (unsigned long) (wifi_roam_service_x10(wifi_roam_current()) % 10), (long) wifi_roam_penalty_db(wifi_roam_current()),
                   (unsigned long) wifi_link_chip_roams(), (unsigned long) wifi_link_gratuitous_arps(),
                   (unsigned long) wifi_link_grace_extensions(), wifi_link_roam_settings_ok() ? "as asked" : "NOT as asked",
                   (unsigned long) wifi_link_settings_checks(), (unsigned long) wifi_link_settings_drift(),
                   (unsigned long) wifi_link_join_choice(), (long) wifi_link_join_margin_db(),
                   (unsigned long) wifi_link_join_heard(), (unsigned long) wifi_link_host_joins(),
                   (unsigned long) wifi_roam_blocked_count(now_ms()));
#endif
            diag_reset(DIAG_WIN_LOG);
            }   // Build K: end of the CONSOLE_DIAG_EVERY lines (Build J, Build J2); the window resets with them
            diag_step(DIAG_STEP_LOG, time_us_32() - log_start_us);
            next_log = make_timeout_time_ms(1000);
        }
    }
}
