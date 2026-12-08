// ADDED for Build G (2026-10-20; AI-assisted: Claude Opus 5.5 via Claude Code): see wifi_link.h. Facts checked against
// pico-sdk 2.3.1 / cyw43-driver v1.1.1 (cyw43_ctrl.c: cyw43_ioctl takes the driver lock; cyw43_wifi_get_rssi,
// cyw43_wifi_get_bssid, cyw43_wifi_join, cyw43_wifi_leave; cyw43_lwip.c: cyw43_tcpip_link_status reads cached state,
// no radio call; cyw43_ll.h: ioctl numbers). The raw ioctl numbers for the interference mode and the roaming iovars
// follow cyw43-driver v2.0.0 (cyw43_ll.h, its roaming helpers), re-implemented here because SDK 2.3.1 lacks them.
// Revised after an adversarial review (findings G-BLK-1/3, G-WIFI-1..6): radio queries only while parked, a zombie-link
// check and a forced rejoin, the long watchdog before a disconnect, tolerant join-state handling, settings re-applied
// and read back after every join, and readbacks that can tell a failed read from a real 0.
// Build G.1 (2026-10-21): WIFI_PIN_NODE pins the car to one mesh node (the eero at its usual floor area), with a
// fallback to the strongest node after PIN_TRIES misses in a row.
#include "wifi_link.h"

#include <stdio.h>
#include <string.h>

#include "lwip/dhcp.h"
#include "lwip/etharp.h"
#include "lwip/netif.h"
#include "pico/cyw43_arch.h"
#include "pico/stdlib.h"

#include "diag.h"
#include "safety.h"
#include "wifi_config.h"
#include "wifi_events.h"
#include "wifi_roam.h"

// Raw ioctl numbers: Broadcom WLC command << 1, | 1 for a set (cyw43_ll.c, cyw43_ll_ioctl).
#define IOCTL_GET_ROAM_TRIGGER 0x6c         // WLC_GET_ROAM_TRIGGER (54)
#define IOCTL_GET_INTERFERENCE_MODE 0x1a6   // WLC_GET_INTERFERENCE_MODE (211)
#define IOCTL_SET_INTERFERENCE_MODE 0x1a9   // WLC_SET_INTERFERENCE_MODE (212)
// ADDED for Build J (2026-10-24; AI-assisted: Claude Opus 5.5 via Claude Code): read-backs for the roaming design
// (reference/hardware/wifi-roaming-design-2026-10-23.md, 4.2 and 4.4; numbers as in cyw43-driver v2.0.0 cyw43_ll.h and
// Infineon WHD whd_wlioctl.h: WLC_GET_ROAM_DELTA 56, WLC_GET_ROAM_SCAN_PERIOD 58, WLC_GET_PM 85).
#define IOCTL_GET_ROAM_DELTA 0x70
#define IOCTL_GET_ROAM_SCAN_PERIOD 0x74
#define IOCTL_GET_PM 0xaa
#define IOCTL_SET_PM 0xad   // WLC_SET_PM 86 (J1: one call instead of cyw43_wifi_pm's 7 after a rejoin; review WL-J1-3)
// ADDED for Build J2: the chip's roam settings as 4-byte int32 sets, as cyw43-driver v2.0.0 writes them
// (cyw43_wifi_set_roam_params; numbers WLC_SET_ROAM_TRIGGER 55, WLC_SET_ROAM_DELTA 57, WLC_SET_ROAM_SCAN_PERIOD 59 as in
// Infineon WHD whd_wlioctl.h). Linux brcmfmac sends the trigger as {value, band}; the 4-byte form leaves the band to the
// firmware, which is 2.4 GHz only on the CYW43439 (review J2-DRV-6). Each is read back with the GETs above.
#define IOCTL_SET_ROAM_TRIGGER 0x6f
#define IOCTL_SET_ROAM_DELTA 0x73
#define IOCTL_SET_ROAM_SCAN_PERIOD 0x77

// Build J2: the pin applies only outside roaming mode 1; the scan before each join is used by both.
#define PIN_ACTIVE (WIFI_PIN_BSSID && WIFI_ROAM_MODE == 0)
#define SCAN_JOIN (WIFI_PIN_BSSID || WIFI_ROAM_MODE >= 1)
#define ROAM_GRACE_MS 5000        // J2: an up-to-joining link waits this long for the chip to reassociate (design 4.4)
// ...longer while the chip shows a roam in progress, but never beyond this. CHANGED after the J2 review (J2-R1): 12 s,
// not 15 s; the session budget below also ends it early (ROAM_HOST_PATH_MS).
#define ROAM_GRACE_MAX_MS 12000
#define CHIP_QUIET_MS 10000       // "recent" chip roam activity: within this long (it holds the grace open)
// Review FIXCHECK-J2-R1: the 12 s cap counts from the LINK down, which a beacon loss reports about 8 s after the last
// beacon, so the grace also ends early once the session has less than this left before its 20 s rebuild (the main loop
// tells wifi_link_set_session_left_ms): the host path's back-off, scan and join need about this long.
#define ROAM_HOST_PATH_MS 7000
#define LOST_NODE_BLOCK_MS 60000  // a node that lost the car is left out of the next host join for this long
#define SETTINGS_CHECK_MS 72000   // J2: the chip roam settings are read back this often while parked (they may drift)
// cyw43_do_ioctl returns 0 for any reply and copies back only what the reply holds, so a GET buffer is pre-filled with
// this pattern: if it comes back unchanged, the read failed (G-WIFI-4).
#define SENTINEL 0xA5A5A5A5u

#define JOIN_TIMEOUT_MS 15000   // a join that has not given an IP address by then is abandoned and retried
#define JOIN_SETTLE_MS 500      // LINK_DOWN this long after a join request: the join was dropped (G-WIFI-3)
#define BADAUTH_GRACE_MS 3000   // BADAUTH is also set on transient AUTH timeouts; the radio may still succeed (G-WIFI-2)
#define LINK_GRACE_MS 3000      // up -> joining / no-IP for longer than this counts as a lost link
#define BACKOFF_FIRST_MS 500
#define BACKOFF_MAX_MS 8000
#define RADIO_POLL_MS 333       // one query per poll, three values in rotation: each about 1 s old at most
#define RADIO_POLL_SLOW_MS 1500 // Build J1: the poll period while the session is quiet (design 4.3, lighter load)
#define SLOW_QUERY_US 100000    // a query slower than this pauses polling for SLOW_PAUSE_MS (G-WIFI-6)
#define SLOW_PAUSE_MS 5000
#define ZERO_BSSID_LIMIT 3      // this many all-zero BSSID reads in a row while "up": the radio has lost the node
// Build J2: a chip roam leaves the BSSID unset while it runs, so mode 1 waits for twice as many (reset by roam events)
#define ZERO_LIMIT (WIFI_ROAM_MODE >= 1 ? 2 * ZERO_BSSID_LIMIT : ZERO_BSSID_LIMIT)

// CHANGED for Build J: LINK_LOST_PENDING (WIFI_SESSION_TOLERANCE builds) holds a lost link until the wheels have
// stopped, so the blocking leave and join never run while the car is being driven.
typedef enum { LINK_JOINING, LINK_UP, LINK_BACKOFF, LINK_LOST_PENDING } link_state_t;

static link_state_t state = LINK_BACKOFF;
static uint32_t state_since_ms, join_started_ms, down_since_ms, grace_since_ms, badauth_since_ms, wait_ms;
static uint32_t backoff_ms = BACKOFF_FIRST_MS;
static bool in_grace, in_badauth, gave_up, seen_not_up;
static uint32_t joins, join_failures, losses, bssid_changes, last_join_ms;
static uint32_t next_poll_ms, poll_index, zero_bssid_reads;
static int32_t rssi_dbm, bssid_low, channel;
static bool have_bssid;
static int32_t interference_readback = -1, roam_off_readback = -1, roam_trigger_readback;
// Build J: more read-backs, and what the radio and lwIP report about the link
static int32_t roam_delta_readback = -1, roam_scan_period_readback = -1, pm_readback = -1;
static int32_t event19_readback = -1;            // 1 ROAM events on (read back), 0 off, -1 not read, -2 mask not valid
static uint32_t timeouts_in_row;                 // radio queries that failed (a timeout or an error), in a row
static uint32_t radio_guard;                     // blocking radio calls made while driving (must stay 0)
static volatile bool driving_now;                // the main loop's drive state (wifi_link_set_driving)
static bool settings_pending;                    // J1: link up, but its radio settings wait for the wheels to stop
static volatile uint32_t netif_link_downs, netif_link_ups;
// Build J2: the chip's roams as the event tap sees them, and the host's node choice
static uint32_t chip_roams, gratuitous_arps, grace_extensions, settings_drift, settings_checks, host_joins;
static bool roam_settings_ok, grace_extended;
static int32_t join_choice, join_margin_db;
static uint32_t join_heard;
#if WIFI_ROAM_MODE >= 1
static uint32_t seen_roam_ok, seen_roam_activity, seen_reset_events, last_chip_activity_ms, last_settings_check_ms;
static bool chip_active_seen, arp_pending;
// review J2-DRV-5 / J2-R2: the settings check reads one item per parked poll, in rotation, and judges only a full one
enum { CHECK_ROAM_OFF, CHECK_TRIGGER, CHECK_DELTA, CHECK_PERIOD, CHECK_PM, CHECK_INTERFERENCE, CHECK_ITEMS };
static uint32_t check_item, checks_left;
static uint32_t badauth_graces;   // review J2-DRV-1: graces given to a stale BADAUTH (a failed roam attempt) while up
static uint32_t session_left_ms = UINT32_MAX;   // review FIXCHECK-J2-R1: ms before the main loop rebuilds the session
static uint32_t grace_start_left_ms;            // round 3 (J2-RG-3): session_left_ms when the current grace began
static bool slot_bad, rotation_incomplete;      // round 3 (J2-RG-1): a slow or failed call in this slot / rotation
static bool slow_pause;                         // ...and no settings slot until SLOW_PAUSE_MS after slow_since_ms
static uint32_t slow_since_ms;                  // (a flag plus a start time: wrap-safe at any uptime, J2-RG3-4)
#endif

static uint32_t now(void) {
    return to_ms_since_boot(get_absolute_time());
}

// Every radio call goes through here, so DIAG_STEP_RADIO sees its time (it can block for up to 1 s, or longer when the
// bus has no credits). Returns that time.
// Build J: design rule 4.1.2, no blocking radio call while the car is driven (each may take 1-2 s). Counted, not
// prevented: the callers already run only parked or with the wheels stopped; the counter proves it in every test.
static void radio_guard_check(void) {
    if (driving_now) {
        radio_guard++;
    }
}

void wifi_link_set_driving(bool driving) {
    driving_now = driving;
}

static uint32_t last_ioctl_us;   // Build J2 (review REG-4): the last radio_ioctl's time and result, for the settings check
static int last_ioctl_result;

static uint32_t radio_ioctl(uint32_t cmd, size_t len, uint8_t *buf, int *result) {
    radio_guard_check();
    uint32_t start_us = time_us_32();
    int r = cyw43_ioctl(&cyw43_state, cmd, len, buf, CYW43_ITF_STA);
    uint32_t took_us = time_us_32() - start_us;
    diag_step(DIAG_STEP_RADIO, took_us);
    if (result != NULL) {
        *result = r;
    }
    last_ioctl_us = took_us;
    last_ioctl_result = r;
    return took_us;
}

static int32_t radio_get_i32(uint32_t cmd, size_t len) {
    uint32_t buf[3] = {SENTINEL, SENTINEL, SENTINEL};
    int result;
    if (len > sizeof buf) {
        return -1;
    }
    radio_ioctl(cmd, len, (uint8_t *) buf, &result);
    return (result != 0 || buf[0] == SENTINEL) ? -1 : (int32_t) buf[0];
}

static int __attribute__((unused)) radio_set_u32(uint32_t cmd, uint32_t value) {
    int result;
    radio_ioctl(cmd, sizeof value, (uint8_t *) &value, &result);
    return result;
}

// iovars: the name and its terminating zero, then the parameter and the little-endian value (set) or room for the
// reply (get). CHANGED for Build J (2026-10-24; AI-assisted: Claude Opus 5.5 via Claude Code; design review must-fix):
// one length-checked buffer instead of two 24-byte ones, which longer names such as "bsscfg:event_msgs" (18 + 4 + 19
// bytes) would overflow. A request that does not fit is refused. A GET counts as failed when the reply left the first
// olen bytes of the pre-filled buffer unchanged (the driver ignores the firmware's status, cyw43_ll.c).
#define IOVAR_BUF_MAX 64
static uint8_t iovar_buf[IOVAR_BUF_MAX];

static int iovar_set(const char *name, const void *value, size_t vlen) {
    size_t n = strlen(name) + 1;
    if (n + vlen > sizeof iovar_buf) {
        return -1;
    }
    memcpy(iovar_buf, name, n);
    memcpy(iovar_buf + n, value, vlen);
    int result;
    radio_ioctl(CYW43_IOCTL_SET_VAR, n + vlen, iovar_buf, &result);
    return result;
}

static bool iovar_get(const char *name, const void *param, size_t plen, void *out, size_t olen) {
    size_t n = strlen(name) + 1;
    size_t len = n + plen + olen;
    if (len > sizeof iovar_buf || olen > len) {
        return false;
    }
    uint8_t before[IOVAR_BUF_MAX];
    memset(iovar_buf, 0xA5, sizeof iovar_buf);
    memcpy(iovar_buf, name, n);
    if (plen > 0) {
        memcpy(iovar_buf + n, param, plen);
    }
    memcpy(before, iovar_buf, len);
    int result;
    radio_ioctl(CYW43_IOCTL_GET_VAR, len, iovar_buf, &result);
    if (result != 0 || memcmp(before, iovar_buf, olen) == 0) {
        return false;
    }
    memcpy(out, iovar_buf, olen);
    return true;
}

static int __attribute__((unused)) iovar_set_u32(const char *name, uint32_t value) {
    return iovar_set(name, &value, sizeof value);
}

static int32_t iovar_get_i32(const char *name) {
    int32_t value;
    return iovar_get(name, NULL, 0, &value, sizeof value) ? value : -1;
}

// ADDED for Build J (observe only): let the chip report its own roam attempts (event 19, ROAM), which the driver masks
// at start-up (cyw43_ll.c, the "bsscfg:event_msgs" write) and then ignores in its handler; wifi_events.c counts them.
// The mask is read first and written back with only bit 19 set, and only if it looks like the driver's own mask (the
// events the driver relies on are on, those it switches off are off), so a misread can never switch an event off.
static void enable_roam_events(void) {
    uint8_t mask[19];
    uint32_t bsscfg = 0;
    if (!iovar_get("bsscfg:event_msgs", &bsscfg, sizeof bsscfg, mask, sizeof mask)) {
        event19_readback = -1;
        return;
    }
#define EV_ON(m, i) ((((m)[(i) / 8]) >> ((i) % 8)) & 1u)
    bool valid = EV_ON(mask, 0) && EV_ON(mask, 3) && EV_ON(mask, 16) && EV_ON(mask, 46) && EV_ON(mask, 69) &&
                 !EV_ON(mask, 20) && !EV_ON(mask, 44) && !EV_ON(mask, 71);
    if (!valid) {
        event19_readback = -2;
        return;
    }
    if (!EV_ON(mask, 19)) {
        uint8_t value[4 + sizeof mask];
        mask[19 / 8] |= (uint8_t) (1u << (19 % 8));
        memcpy(value, &bsscfg, 4);
        memcpy(value + 4, mask, sizeof mask);
        (void) iovar_set("bsscfg:event_msgs", value, sizeof value);
        if (!iovar_get("bsscfg:event_msgs", &bsscfg, sizeof bsscfg, mask, sizeof mask)) {
            event19_readback = -1;
            return;
        }
    }
    event19_readback = (int32_t) EV_ON(mask, 19);
#undef EV_ON
}

// ADDED for Build J: lwIP's view of the link (the driver takes the netif down on DISASSOC and on LINK down events).
static void netif_link_changed(struct netif *netif) {
    if (netif_is_link_up(netif)) {
        netif_link_ups++;
    } else {
        netif_link_downs++;
    }
}

// Registered once the driver has added the station netif (cyw43_lwip.c, netif_add clears the callback), and again if
// it was cleared.
static void watch_netif(void) {
    struct netif *netif = &cyw43_state.netif[CYW43_ITF_STA];
    if (netif->name[0] == 'w' && netif->link_callback != netif_link_changed) {
        cyw43_arch_lwip_begin();
        netif_set_link_callback(netif, netif_link_changed);
        cyw43_arch_lwip_end();
    }
}

// The interference mode (and, when pinning, roaming off), written and then read back. Called at start-up and again
// after every join, because reports disagree on whether the radio keeps them across an association (G-WIFI-5).
// Build J1: each radio call is bounded (about 2 s at worst: a 1 s credit wait plus a 1 s reply wait), so the watchdog is
// fed between them (review WL-J1-3); a real hang inside one still trips it. J0 keeps Build I's sequence.
static void feed_between_calls(void) {
#if WIFI_SESSION_TOLERANCE
    safety_watchdog_feed();
#endif
}

// Build J (observe only): the rest of the chip's roam settings (design 4.4: firmware defaults delta 20, period 10).
// J0 reads them at boot only, so its joins make Build I's calls (review J1-10); J1 after every join as well.
static void read_roam_settings(void) {
    roam_delta_readback = radio_get_i32(IOCTL_GET_ROAM_DELTA, 4);
    feed_between_calls();
    roam_scan_period_readback = radio_get_i32(IOCTL_GET_ROAM_SCAN_PERIOD, 4);
}

#if WIFI_ROAM_MODE >= 1
// Build J2: the four chip roam settings, from their latest read-backs.
static bool roam_settings_as_asked(void) {
    return roam_off_readback == 0 && roam_trigger_readback == WIFI_ROAM_TRIGGER_DBM &&
           roam_delta_readback == WIFI_ROAM_DELTA_DB && roam_scan_period_readback == WIFI_ROAM_SCAN_PERIOD_S;
}

// A read-back known to differ from its target (-1 = unknown, which proves nothing).
static bool roam_settings_mismatch(void) {
    return (roam_off_readback != -1 && roam_off_readback != 0) ||
           (roam_trigger_readback != -1 && roam_trigger_readback != WIFI_ROAM_TRIGGER_DBM) ||
           (roam_delta_readback != -1 && roam_delta_readback != WIFI_ROAM_DELTA_DB) ||
           (roam_scan_period_readback != -1 && roam_scan_period_readback != WIFI_ROAM_SCAN_PERIOD_S);
}
#endif

static void apply_radio_settings(void) {
#if WIFI_INTERFERENCE_MODE >= 0
    (void) radio_set_u32(IOCTL_SET_INTERFERENCE_MODE, (uint32_t) WIFI_INTERFERENCE_MODE);
    feed_between_calls();
#endif
#if PIN_ACTIVE
    (void) iovar_set_u32("roam_off", 1);
    feed_between_calls();
#elif WIFI_ROAM_MODE >= 1
    // Build J2: the chip's roam engine on, with emergency-only settings (wifi_link.h WIFI_ROAM_TRIGGER_DBM ...).
    // CHANGED after the J2 review (J2-R2): the knobs first, and roam_off 0 only once the trigger reads back as asked; a
    // trigger that did not take (the firmware's -75, or a failed write) leaves the engine off (roam_off 1), as in J1.
    (void) radio_set_u32(IOCTL_SET_ROAM_TRIGGER, (uint32_t) (int32_t) WIFI_ROAM_TRIGGER_DBM);
    feed_between_calls();
    (void) radio_set_u32(IOCTL_SET_ROAM_DELTA, WIFI_ROAM_DELTA_DB);
    feed_between_calls();
    (void) radio_set_u32(IOCTL_SET_ROAM_SCAN_PERIOD, WIFI_ROAM_SCAN_PERIOD_S);
    feed_between_calls();
    roam_trigger_readback = radio_get_i32(IOCTL_GET_ROAM_TRIGGER, 4);
    feed_between_calls();
    if (roam_trigger_readback != -1) {   // review REG-1: a failed read decides nothing
        (void) iovar_set_u32("roam_off", roam_trigger_readback == WIFI_ROAM_TRIGGER_DBM ? 0 : 1);
        feed_between_calls();
    }
#endif
    interference_readback = radio_get_i32(IOCTL_GET_INTERFERENCE_MODE, 4);
    feed_between_calls();
    roam_off_readback = iovar_get_i32("roam_off");
    feed_between_calls();
    roam_trigger_readback = radio_get_i32(IOCTL_GET_ROAM_TRIGGER, 4);   // 4 bytes, as cyw43-driver v2.0.0 reads it:
                                                                        // an 8-byte buffer is read as [value, band]
#if WIFI_SESSION_TOLERANCE
    feed_between_calls();
    read_roam_settings();
#endif
#if WIFI_ROAM_MODE >= 1
    roam_settings_ok = roam_settings_as_asked();
#endif
}

static void power_saving_off(void) {
    radio_guard_check();
    uint32_t start_us = time_us_32();
    (void) cyw43_wifi_pm(&cyw43_state, CYW43_NONE_PM);
    diag_step(DIAG_STEP_RADIO, time_us_32() - start_us);
}

#if SCAN_JOIN
#define PIN_TRIES 3   // pinned-node attempts in a row (not heard, join failed, link short) before one takes the strongest
#define PIN_STABLE_MS 30000   // a pinned link lost sooner than this counts as a miss (a node that keeps dropping the car)

typedef struct {
    bool have;
    uint8_t bssid[6];
    int16_t rssi;
    uint16_t channel;
} scan_node_t;

#define SCAN_LIST_MAX 8   // our SSID's nodes listed on the console after each scan

static volatile bool scan_have;
static scan_node_t scan_best, scan_pin;   // the strongest node of our SSID, and the pinned node (WIFI_PIN_NODE)
static scan_node_t scan_list[SCAN_LIST_MAX];
static uint32_t scan_list_n, scan_results;   // our nodes heard (distinct BSSIDs); scan results received
#if PIN_ACTIVE
static uint32_t pin_misses;
static bool joining_pinned;
#endif

static void keep_node(scan_node_t *node, const cyw43_ev_scan_result_t *result) {
    memcpy(node->bssid, result->bssid, sizeof node->bssid);
    node->rssi = result->rssi;
    node->channel = result->channel;
    node->have = true;
}

// Called by the driver (its background context) for every scan result: keep the strongest node of our SSID, and the
// pinned node if it is heard.
static int scan_result(void *env, const cyw43_ev_scan_result_t *result) {
    (void) env;
    size_t n = strlen(WIFI_SSID);
    if (result != NULL) {
        scan_results++;
    }
    if (result == NULL || result->ssid_len != n || memcmp(result->ssid, WIFI_SSID, n) != 0) {
        return 0;
    }
    uint32_t i = 0;
    while (i < scan_list_n && memcmp(scan_list[i].bssid, result->bssid, 6) != 0) {
        i++;
    }
    if (i < SCAN_LIST_MAX && (i == scan_list_n || result->rssi > scan_list[i].rssi)) {
        keep_node(&scan_list[i], result);
        scan_list_n = i == scan_list_n ? i + 1 : scan_list_n;
    }
    if (!scan_best.have || result->rssi > scan_best.rssi) {
        keep_node(&scan_best, result);
    }
    int32_t low = ((int32_t) result->bssid[3] << 16) | ((int32_t) result->bssid[4] << 8) | result->bssid[5];
    if (WIFI_PIN_NODE != 0 && low == WIFI_PIN_NODE) {
        keep_node(&scan_pin, result);
    }
    scan_have = true;
    return 0;
}

// Blocks for one all-channel scan (a few seconds), feeding the watchdog; only while not connected.
static bool scan_for_best_node(void) {
    scan_have = false;
    scan_best.have = scan_pin.have = false;
    scan_list_n = scan_results = 0;
    // Directed at our SSID: the nodes answer the probe for it. An undirected scan (about 0.7 s) heard a random subset of
    // the nodes on 2026-10-21, once missing one at -44 dBm.
    cyw43_wifi_scan_options_t options = {0};
    options.ssid_len = strlen(WIFI_SSID);
    memcpy(options.ssid, WIFI_SSID, options.ssid_len);
    safety_phase(PH_WIFI_SCAN);
    radio_guard_check();   // Build J
    uint32_t start_ms = now();
    if (cyw43_wifi_scan(&cyw43_state, &options, NULL, scan_result) != 0) {
        printf("Wi-Fi scan: could not start.\n");
        return false;
    }
    absolute_time_t until = make_timeout_time_ms(8000);
    while (cyw43_wifi_scan_active(&cyw43_state) && !time_reached(until)) {
        safety_watchdog_feed();
        sleep_ms(20);
    }
    printf("Wi-Fi scan: %lu ms, %lu results; our nodes:", (unsigned long) (now() - start_ms),
           (unsigned long) scan_results);
    for (uint32_t i = 0; i < scan_list_n; i++) {
        printf(" ..%02x%02x%02x %d dBm ch %u;", scan_list[i].bssid[3], scan_list[i].bssid[4], scan_list[i].bssid[5],
               scan_list[i].rssi, (unsigned) (scan_list[i].channel & 0xff));
    }
    printf(scan_list_n == 0 ? " none.\n" : "\n");
    return scan_have;
}
#endif

static void go_backoff(uint32_t now_ms);

// ADDED 2026-11-25 (static-address build; AI-assisted: Claude Fable 5.2 via Claude Code): the car's access point is
// the only network this build joins, and on it the DHCP lease ran out after 60 minutes because renewals were not taken
// (the lease-expiry dropouts of 2026-11-25). So no DHCP: the client the driver started is stopped (it has no lease
// yet at boot, so nothing is sent) and the address is set by hand. Called before every join; a second call changes
// nothing. lwIP calls only, no radio call. With an address on the netif, cyw43_tcpip_link_status() reads "up" as soon
// as the driver has the link up (associated and keyed), which is what wifi_link_update() waits for.
static void use_static_address(void) {
    struct netif *netif = &cyw43_state.netif[CYW43_ITF_STA];
    ip4_addr_t ip, mask, gw;
    IP4_ADDR(&ip, 10, 42, 0, 138);       // the address the access point's DHCP gave this Pico all along
    IP4_ADDR(&mask, 255, 255, 255, 0);
    IP4_ADDR(&gw, 10, 42, 0, 1);         // the Spark's access point (the micro-ROS agent's host)
    cyw43_arch_lwip_begin();
    dhcp_release_and_stop(netif);
    netif_set_addr(netif, &ip, &mask, &gw);
    cyw43_arch_lwip_end();
}

static void start_join(uint32_t now_ms) {
    int result;
    use_static_address();   // static-address build: before every join, the first one included
    // ADDED for Build J (design review must-fix): a join makes up to two fed scans and about 11 blocking ioctls in one
    // driver call; arm the long watchdog here, whatever the caller had (the session may be kept across a rejoin).
    safety_watchdog_arm(WATCHDOG_CONNECT_MS);
    radio_guard_check();
    uint32_t start_us = time_us_32();
#if WIFI_ROAM_MODE >= 1
    // Build J2: the host picks the node (wifi_roam.c) from one directed all-channel scan; the link is down, so leaving
    // the channel costs nothing. If the scan heard none of our nodes, the SSID join below lets the chip choose.
    (void) scan_for_best_node();
    int32_t lows[SCAN_LIST_MAX];
    int16_t rssis[SCAN_LIST_MAX];
    for (uint32_t i = 0; i < scan_list_n; i++) {
        lows[i] = ((int32_t) scan_list[i].bssid[3] << 16) | ((int32_t) scan_list[i].bssid[4] << 8) | scan_list[i].bssid[5];
        rssis[i] = scan_list[i].rssi;
    }
    int margin = 0;
    // reviews J2-ROAM-6, FIXCHECK-J2-R3, REG-2: nodes below the chip's roam trigger only when no unblocked node above
    // it is heard, and then the strongest unblocked one if it is more than the roam delta stronger (wifi_roam.h)
    int pick = wifi_roam_choose(lows, rssis, (int) scan_list_n, now_ms, WIFI_ROAM_TRIGGER_DBM, WIFI_ROAM_DELTA_DB,
                                roam_off_readback == 0, &margin);
    join_heard = scan_list_n;
    join_choice = pick >= 0 ? lows[pick] : 0;
    join_margin_db = margin;
    if (pick >= 0) {
        const scan_node_t *node = &scan_list[pick];
        host_joins++;
        printf("Wi-Fi: joining node ..%06lx by score (RSSI %d dBm, bonus %ld dB, lead %d dB over the next of %lu "
               "heard).\n", (unsigned long) lows[pick], node->rssi, (long) wifi_roam_score_bonus_db(lows[pick], now_ms),
               margin, (unsigned long) scan_list_n);
        safety_phase(PH_WIFI_JOIN);
        start_us = time_us_32();
        result = cyw43_wifi_join(&cyw43_state, strlen(WIFI_SSID), (const uint8_t *) WIFI_SSID, strlen(WIFI_PASSWORD),
                                 (const uint8_t *) WIFI_PASSWORD, CYW43_AUTH_WPA2_AES_PSK, node->bssid,
                                 node->channel & 0xff);
    } else
#elif PIN_ACTIVE
    (void) scan_for_best_node();
    bool pin_turn = WIFI_PIN_NODE != 0 && pin_misses < PIN_TRIES;
    if (pin_turn && !scan_pin.have) {
        (void) scan_for_best_node();   // one scan can miss a node: look once more before counting a miss
    }
    joining_pinned = pin_turn && scan_pin.have;
    if (pin_turn && !scan_pin.have) {
        // Not heard in this scan: try again after the back-off rather than settle on another node for the whole session
        // (roaming is off, so the car would stay there).
        pin_misses++;
        join_failures++;
        printf("Wi-Fi: pinned node ..%06x not heard in the scan (%lu of %d); scanning again.\n",
               (unsigned) WIFI_PIN_NODE, (unsigned long) pin_misses, PIN_TRIES);
        go_backoff(now_ms);
        return;
    }
    if (WIFI_PIN_NODE != 0 && !joining_pinned) {
        printf("Wi-Fi: pinned node missed %d times in a row; this join takes the strongest node.\n", PIN_TRIES);
        pin_misses = 0;   // the join after this one tries the pinned node again
    }
    const scan_node_t *node = joining_pinned ? &scan_pin : &scan_best;
    if (node->have) {
        printf("Wi-Fi: joining %s node ..%02x:%02x:%02x (RSSI %d dBm, channel %u).\n",
               joining_pinned ? "the pinned" : "the strongest", node->bssid[3], node->bssid[4], node->bssid[5],
               node->rssi, (unsigned) (node->channel & 0xff));
        safety_phase(PH_WIFI_JOIN);
        start_us = time_us_32();
        result = cyw43_wifi_join(&cyw43_state, strlen(WIFI_SSID), (const uint8_t *) WIFI_SSID, strlen(WIFI_PASSWORD),
                                 (const uint8_t *) WIFI_PASSWORD, CYW43_AUTH_WPA2_AES_PSK, node->bssid,
                                 node->channel & 0xff);
    } else
#endif
    {
        safety_phase(PH_WIFI_JOIN);
        result = cyw43_arch_wifi_connect_async(WIFI_SSID, WIFI_PASSWORD, CYW43_AUTH_WPA2_AES_PSK);
    }
    diag_step(DIAG_STEP_RADIO, time_us_32() - start_us);
    state = LINK_JOINING;
    state_since_ms = join_started_ms = now_ms;
    in_badauth = false;
    // An "up" seen after this join request only counts once a not-up has been seen, unless the link is already not up
    // now (the normal case: the join and DHCP may finish before the next update, e.g. during the IMU's start-up wait).
    seen_not_up = cyw43_tcpip_link_status(&cyw43_state, CYW43_ITF_STA) != CYW43_LINK_UP;
    if (result != 0) {
        printf("Wi-Fi: join request failed (%d).\n", result);
    }
}

static void poll_one(uint32_t now_ms);

static void go_backoff(uint32_t now_ms) {
    // The disassociate below is a blocking radio call; while connected the 2 s watchdog would still be in force (G-BLK-3).
    safety_watchdog_arm(WATCHDOG_CONNECT_MS);
    safety_phase(PH_WIFI_SUPERVISE);
    radio_guard_check();   // Build J (counted after the arm above, so it reads 0 unless a caller is wrong)
    uint32_t start_us = time_us_32();
    (void) cyw43_wifi_leave(&cyw43_state, CYW43_ITF_STA);   // reset the driver's join state before the next try
    diag_step(DIAG_STEP_RADIO, time_us_32() - start_us);
    // Take the netif link down here, as the driver does on EV_DISASSOC: if the radio was already unassociated (a zombie
    // link) the leave may produce no event, and the stale "up" would end the next join at once (review G2-WIFI-1).
    cyw43_arch_lwip_begin();
    netif_set_link_down(&cyw43_state.netif[CYW43_ITF_STA]);
    cyw43_arch_lwip_end();
    state = LINK_BACKOFF;
    state_since_ms = now_ms;
    wait_ms = backoff_ms + (time_us_32() % (backoff_ms / 4 + 1));   // jitter, so retries do not lock step
    backoff_ms = backoff_ms * 2 > BACKOFF_MAX_MS ? BACKOFF_MAX_MS : backoff_ms * 2;
}

static void lose_link(uint32_t now_ms, const char *why) {
    losses++;
    down_since_ms = now_ms;
    printf("Wi-Fi: link lost (%s); rejoining%s.\n", why,
           WIFI_SESSION_TOLERANCE ? " once the wheels have stopped" : "");
#if PIN_ACTIVE
    if (joining_pinned && now_ms - state_since_ms < PIN_STABLE_MS) {   // state_since_ms: when the link came up
        pin_misses++;
    }
#endif
#if WIFI_ROAM_MODE >= 1
    // J2: the next host join tries another node first. bssid_low is the node the car is known to be on: the host join's
    // choice until a BSSID read confirms it, 0 after a chip roam until one does (review J2-DRV-4, J2-ROAM-3, J2-R4).
    if (bssid_low != 0) {
        wifi_roam_block(bssid_low, LOST_NODE_BLOCK_MS, now_ms, WIFI_BLOCK_LOST_LINK);
    }
#endif
    backoff_ms = BACKOFF_FIRST_MS;
#if WIFI_SESSION_TOLERANCE
    // Build J1: the leave and the netif-down of go_backoff block on the radio; they run on the first update with the
    // wheels stopped (after a real loss the 500 ms command timeout has already stopped them).
    state = LINK_LOST_PENDING;
    state_since_ms = now_ms;
#else
    go_backoff(now_ms);
#endif
}

static void apply_link_up_settings(void);

static void on_link_up(uint32_t now_ms) {
    joins++;
    last_join_ms = now_ms - join_started_ms;
    backoff_ms = BACKOFF_FIRST_MS;
    state = LINK_UP;
    state_since_ms = now_ms;
    in_grace = false;
    have_bssid = false;   // the first BSSID read after a join is the new baseline, not a roam
    zero_bssid_reads = 0;
    timeouts_in_row = 0;
#if WIFI_ROAM_MODE >= 1
    bssid_low = join_choice;   // review J2-ROAM-3: the node just joined (0 after an SSID join), until a read confirms it
    wifi_roam_on_node(join_choice, now_ms);
    chip_active_seen = false;  // review FIXCHECK-J2-R1: this join's own AUTH and PSK_SUP results never hold a grace
#endif
#if WIFI_SESSION_TOLERANCE
    settings_pending = true;   // run by wifi_link_update once the wheels have stopped (verify NEW-3)
#else
    apply_link_up_settings();
#endif
}

// The radio half of a link-up: power saving and the settings with their read-backs, then the console line.
static void apply_link_up_settings(void) {
    settings_pending = false;
    safety_phase(PH_WIFI_SUPERVISE);
#if WIFI_SESSION_TOLERANCE
    // CHANGED for Build J1: the session may be kept across this rejoin, so the main loop's 8 s or 2 s watchdog could be
    // armed; these radio calls run under the long one, and only with the wheels stopped (wifi_link_update). The driver
    // applies its default power-save mode PM2 only when the first interface comes up (cyw43_ctrl.c, cyw43_wifi_set_up;
    // wifi_link_init switches it off then), so after a rejoin PM is read and, only if it reads on, switched off with a
    // single SET_PM; a failed read changes nothing (review WL-J1-3).
    safety_watchdog_arm(WATCHDOG_CONNECT_MS);
    pm_readback = radio_get_i32(IOCTL_GET_PM, 4);
    if (pm_readback > 0) {
        feed_between_calls();
        (void) radio_set_u32(IOCTL_SET_PM, 0);
        feed_between_calls();
        pm_readback = radio_get_i32(IOCTL_GET_PM, 4);
    }
    feed_between_calls();
#else
    // The driver puts the radio into power-save mode PM2 when the interface comes up (cyw43_ctrl.c,
    // cyw43_wifi_set_up), and PM2 held /pico/wheel_ticks for up to 3.8 s on 2026-10-17: switch it off after every join.
    // The session is down here, so the long watchdog is in force for these few radio calls.
    power_saving_off();
#endif
    apply_radio_settings();
    uint8_t *ip = (uint8_t *) &cyw43_state.netif[CYW43_ITF_STA].ip_addr.addr;
    printf("Wi-Fi: connected after %lu ms (join %lu), IP %d.%d.%d.%d; interference mode %ld, roam_off %ld, "
           "roam trigger %ld dBm.\n", (unsigned long) last_join_ms, (unsigned long) joins, ip[0], ip[1], ip[2], ip[3],
           (long) interference_readback, (long) roam_off_readback, (long) roam_trigger_readback);
}

void wifi_link_init(void) {
    uint32_t now_ms = now();
    down_since_ms = now_ms;
    wifi_roam_init();   // Build J2 (harmless in J0/J1: the table is only read by mode 1's joins)
    safety_phase(PH_RADIO_CFG);
    // ADDED for Build J (observe only): the driver dumps every async event through CYW43_PRINTF, which wifi_events.c
    // reads (cyw43_hook.h); and the chip reports its own roam attempts (event 19) as well.
    cyw43_state.trace_flags |= CYW43_TRACE_ASYNC_EV;
    watch_netif();   // review WL-J0-4: before the first join, so the boot's link-up is counted
    enable_roam_events();
    power_saving_off();
    pm_readback = radio_get_i32(IOCTL_GET_PM, 4);
    apply_radio_settings();
#if !WIFI_SESSION_TOLERANCE
    read_roam_settings();   // J0: at boot only
#endif
    safety_phase(PH_WIFI_SUPERVISE);
    printf("Wi-Fi radio (Build J%d, roam mode %d): PM %ld; interference mode %ld (asked %d); ROAM events %ld; "
           "roam_off %ld; roam trigger %ld dBm, delta %ld, scan period %ld; BSSID pinning %s",
           WIFI_ROAM_MODE >= 1 ? 2 : WIFI_SESSION_TOLERANCE ? 1 : 0, WIFI_ROAM_MODE, (long) pm_readback,
           (long) interference_readback, WIFI_INTERFERENCE_MODE,
           (long) event19_readback, (long) roam_off_readback, (long) roam_trigger_readback, (long) roam_delta_readback,
           (long) roam_scan_period_readback, PIN_ACTIVE ? "on" : "off");
    if (PIN_ACTIVE && WIFI_PIN_NODE != 0) {
        printf(" (node ..%06x)", (unsigned) WIFI_PIN_NODE);
    } else if (PIN_ACTIVE) {
        printf(" (strongest node)");
    }
    printf(".\n");
    printf("Connecting to Wi-Fi...\n");
    start_join(now_ms);
}

#if WIFI_ROAM_MODE >= 1
// Build J2: what the chip's roam engine did, from the event tap (no radio call): a roam in progress or just done, a
// completed roam (ROAM status 0: queue a gratuitous ARP and a full settings check, since a roam profile may change
// them), and events that show the association is alive clear the zombie count.
// CHANGED after the J2 review: "in progress" is ROAM_PREP, ROAM_START, a successful ROAM, or an AUTH or 4-way handshake
// result (the chip trying a candidate), not a failed ROAM, which only ends an attempt (J2-R1, J2-DRV-1); "alive" is a
// successful ROAM, an AUTH 0 or a LINK up, not a ROAM of any status (J2-DRV-3).
static void watch_chip_roams(uint32_t now_ms) {
    wifi_event_counts_t ec;
    wifi_events_counts(&ec);
    uint32_t activity = ec.roam_ok + ec.roam_prep + ec.roam_start + ec.auth_ok + ec.auth_fail + ec.psk_fail;
    if (activity != seen_roam_activity) {
        seen_roam_activity = activity;
        last_chip_activity_ms = now_ms;
        chip_active_seen = true;
    }
    if (ec.roam_ok != seen_roam_ok) {
        chip_roams += ec.roam_ok - seen_roam_ok;
        seen_roam_ok = ec.roam_ok;
        arp_pending = true;
        checks_left = CHECK_ITEMS;
        check_item = 0;
        rotation_incomplete = false;
        // review J2-DRV-4: the car is on a node the host has not read yet; until a BSSID read names it, a loss blocks
        // nothing and the service record charges nobody (the poll's first read is a new baseline, not a second roam)
        bssid_low = 0;
        have_bssid = false;
        wifi_roam_on_node(0, now_ms);
        printf("Wi-Fi: the chip roamed (%lu so far).\n", (unsigned long) chip_roams);
    }
    uint32_t alive = ec.roam_ok + ec.auth_ok + ec.link_ups;
    if (alive != seen_reset_events) {
        seen_reset_events = alive;
        zero_bssid_reads = 0;
    }
}

static bool chip_roaming_recently(uint32_t now_ms) {
    return chip_active_seen && now_ms - last_chip_activity_ms < CHIP_QUIET_MS;
}
#endif

// The grace a link that dropped from up to joining or no-IP gets before it counts as lost.
static uint32_t grace_limit_ms(uint32_t now_ms) {
#if WIFI_ROAM_MODE >= 1
    // J2: time for the chip to reassociate by itself, held open while it reports roam activity (up to the maximum), but
    // not once the session budget is short (round 3, J2-RG-3)
    if (chip_roaming_recently(now_ms) && now_ms - grace_since_ms < ROAM_GRACE_MAX_MS &&
        session_left_ms >= ROAM_HOST_PATH_MS) {
        if (now_ms - grace_since_ms >= ROAM_GRACE_MS && !grace_extended) {
            grace_extended = true;   // counted once per grace
            grace_extensions++;
        }
        return ROAM_GRACE_MAX_MS;
    }
    return ROAM_GRACE_MS;
#else
    (void) now_ms;
    return LINK_GRACE_MS;
#endif
}

// Build J2 (review FIXCHECK-J2-R1): the grace ends early when the host path would no longer make it before the session
// rebuild; J0/J1 keep their fixed grace.
// CHANGED in round 3 (J2-RG-3): only a grace that began with time for the host path is cut for the budget; one that
// began with less keeps its base 5 s (the chip's reassociation is then the only way to keep the session) and is never
// extended (grace_limit_ms).
static bool grace_over_budget(void) {
#if WIFI_ROAM_MODE >= 1
    return grace_start_left_ms >= ROAM_HOST_PATH_MS && session_left_ms < ROAM_HOST_PATH_MS;
#else
    return false;
#endif
}

void wifi_link_set_session_left_ms(uint32_t ms) {
#if WIFI_ROAM_MODE >= 1
    session_left_ms = ms;
#else
    (void) ms;
#endif
}

bool wifi_link_update(uint32_t now_ms, bool motors_idle) {
    int status = cyw43_tcpip_link_status(&cyw43_state, CYW43_ITF_STA);   // cached state, no radio call
    watch_netif();   // Build J: no radio call either
#if WIFI_ROAM_MODE >= 1
    watch_chip_roams(now_ms);
#endif
#if !WIFI_SESSION_TOLERANCE
    (void) motors_idle;   // Build I behaviour: leave and join at once
#endif
    switch (state) {
    case LINK_LOST_PENDING:   // Build J1 (lose_link)
        if (motors_idle) {
            go_backoff(now_ms);
        }
        break;
    case LINK_JOINING: {
        bool failed = false;
        if (status != CYW43_LINK_UP) {
            seen_not_up = true;
        }
        if (status == CYW43_LINK_UP && seen_not_up) {   // an "up" left over from before this join does not count
            on_link_up(now_ms);   // J1: the bookkeeping now, the radio settings once the wheels stop (verify NEW-3)
        } else if (status == CYW43_LINK_UP) {
            // still the old state: wait (the timeout below ends it if the driver never moves)
        } else if (status == CYW43_LINK_FAIL || status == CYW43_LINK_NONET) {
            failed = true;   // the final SET_SSID results
        } else if (status == CYW43_LINK_BADAUTH) {
            if (!in_badauth) {
                in_badauth = true;
                badauth_since_ms = now_ms;
            }
            failed = now_ms - badauth_since_ms > BADAUTH_GRACE_MS;
        } else if (status == CYW43_LINK_DOWN) {
            failed = now_ms - join_started_ms > JOIN_SETTLE_MS;   // a DISASSOC cleared the join: it cannot complete
        } else {
            in_badauth = false;
        }
        if (!failed && state == LINK_JOINING && now_ms - join_started_ms > JOIN_TIMEOUT_MS) {
            failed = true;
        }
        if (failed) {
            join_failures++;
#if PIN_ACTIVE
            if (joining_pinned) {
                pin_misses++;
            }
#endif
#if WIFI_ROAM_MODE >= 1
            if (join_choice != 0) {
                wifi_roam_block(join_choice, LOST_NODE_BLOCK_MS, now_ms, WIFI_BLOCK_JOIN_FAILED);   // J2: another next time
            }
#endif
            printf("Wi-Fi: join failed (status %d after %lu ms); retrying.\n", status,
                   (unsigned long) (now_ms - join_started_ms));
#if WIFI_SESSION_TOLERANCE
            state = LINK_LOST_PENDING;   // Build J1: the leave in go_backoff waits for the wheels too (not a loss)
            state_since_ms = now_ms;
#else
            go_backoff(now_ms);
#endif
        }
        break;
    }
    case LINK_UP:
#if WIFI_SESSION_TOLERANCE
        if (settings_pending && motors_idle) {
            apply_link_up_settings();
        }
#endif
#if PIN_ACTIVE
        if (joining_pinned && now_ms - state_since_ms >= PIN_STABLE_MS) {
            pin_misses = 0;   // the pinned node has held the car long enough
        }
#endif
        if (status == CYW43_LINK_UP) {
            in_grace = false;
        } else if ((status == CYW43_LINK_JOIN || status == CYW43_LINK_NOIP ||
                    (WIFI_ROAM_MODE >= 1 && status == CYW43_LINK_BADAUTH)) &&
                   (!in_grace || (now_ms - grace_since_ms < grace_limit_ms(now_ms) && !grace_over_budget()))) {
            // Build J2 (review J2-DRV-1): v1.1.1 sets its join state to BADAUTH on any failed AUTH or 4-way handshake,
            // a chip roam attempt's too, and only a later AUTH 0 clears it; the netif hides that until the link goes
            // down. The password worked at this link's join, so while up a BADAUTH is a failed roam attempt: give
            // the chip the same grace for its next one.
            if (!in_grace) {
                in_grace = true;         // the radio may be re-associating by itself, or DHCP renewing
                grace_since_ms = now_ms;
                grace_extended = false;
#if WIFI_ROAM_MODE >= 1
                grace_start_left_ms = session_left_ms;
                if (status == CYW43_LINK_BADAUTH) {
                    badauth_graces++;
                    printf("Wi-Fi: link down after a failed roam attempt (BADAUTH); waiting for the chip.\n");
                }
#endif
            }
        } else {
            char why[24];
            snprintf(why, sizeof why, "status %d", status);
            lose_link(now_ms, why);
        }
        break;
    case LINK_BACKOFF:
#if WIFI_SESSION_TOLERANCE
        // Build J1: never join while the wheels turn. J2 adds no chip-quiet wait here (review J2-DRV-2, J2-R1): every way
        // into BACKOFF passes go_backoff's leave, so the chip is no longer associated and has no roam left to protect.
        if (now_ms - state_since_ms >= wait_ms && motors_idle) {
#else
        if (now_ms - state_since_ms >= wait_ms) {
#endif
            start_join(now_ms);
        }
        break;
    }
    if (state != LINK_UP && now_ms - down_since_ms > WIFI_REBOOT_AFTER_MS) {
        gave_up = true;
    }
    return state == LINK_UP;
}

void wifi_link_force_rejoin(uint32_t now_ms, const char *why) {
    if (state == LINK_UP) {
        lose_link(now_ms, why);
    }
}

bool wifi_link_gave_up(void) {
    return gave_up;
}

bool wifi_link_busy(void) {
    return state != LINK_UP || in_grace;
}

bool wifi_link_radio_evidence(void) {
    // review WL-J1-5: 2 not-associated reads in a row (3 end the link through the zombie check), or 3 queries in a row
    // that failed outright; slow but answered queries are not evidence
    return zero_bssid_reads >= 2 || timeouts_in_row >= 3;
}

uint32_t wifi_link_radio_guard(void) { return radio_guard; }

void wifi_link_poll_normal(uint32_t now_ms) {
    if ((int32_t) (next_poll_ms - (now_ms + RADIO_POLL_MS)) > 0) {
        next_poll_ms = now_ms + RADIO_POLL_MS;
    }
}

#if WIFI_ROAM_MODE >= 1
// Build J2: one item of the settings check: read it back, and rewrite it once if it drifted (review J2-DRV-5, J2-R2).
// CHANGED after the fix verification (REG-1, FIXCHECK-J2-R2, REG-4): roam_off is judged from a trigger read in the same
// slot (a failed read decides nothing); every rewrite is read back at once, so the read-backs, wheel_ticks field 69 and
// the "as asked" flag describe the chip after the write; and the calls obey the slow-query pause and count failures like
// the normal poll.
// Round 3 (J2-RG-1): a slow or failed call ends its slot (no SET after it), pauses the settings check from the end of
// that call, and leaves the rotation's "as asked" verdict as it was.
static void after_check_call(uint32_t now_ms) {
    (void) now_ms;
    timeouts_in_row = last_ioctl_result != 0 ? timeouts_in_row + 1 : 0;
    if (last_ioctl_result != 0 || last_ioctl_us > SLOW_QUERY_US) {
        slot_bad = true;
        rotation_incomplete = true;
        uint32_t end_ms = now();
        slow_pause = true;
        slow_since_ms = end_ms;
        next_poll_ms = end_ms + SLOW_PAUSE_MS;   // the radio is busy or short of credits: leave it alone (G-WIFI-6)
    }
}

static int32_t check_get_i32(uint32_t cmd, uint32_t now_ms) {
    int32_t value = radio_get_i32(cmd, 4);
    after_check_call(now_ms);
    return value;
}

static int32_t check_get_roam_off(uint32_t now_ms) {
    int32_t value = iovar_get_i32("roam_off");
    after_check_call(now_ms);
    return value;
}

// One item: read; if it drifted (and every call so far in the slot was quick), rewrite it and read it back.
static int32_t check_one(uint32_t get_cmd, uint32_t set_cmd, int32_t want, uint32_t now_ms, bool *drift) {
    int32_t value = check_get_i32(get_cmd, now_ms);
    if (!slot_bad && value != -1 && value != want) {
        *drift = true;
        (void) radio_set_u32(set_cmd, (uint32_t) want);
        after_check_call(now_ms);
        if (!slot_bad) {
            value = check_get_i32(get_cmd, now_ms);
        }
    }
    return value;
}

static void check_settings_item(uint32_t item, uint32_t now_ms) {
    bool drift = false;
    slot_bad = false;
    switch (item) {
    case CHECK_ROAM_OFF:
    case CHECK_TRIGGER: {
        // Round 3 (J2-RG-4): a drifted trigger is rewritten here first, so the engine is judged from the trigger the
        // chip has after this slot (the engine stays off when the trigger did not take, apply_radio_settings). The
        // trigger slot runs the same body, a retry of the roam_off slot if that one was cut short (J2-RG3-2).
        int32_t trigger = check_one(IOCTL_GET_ROAM_TRIGGER, IOCTL_SET_ROAM_TRIGGER, WIFI_ROAM_TRIGGER_DBM, now_ms, &drift);
        if (trigger != -1) {
            roam_trigger_readback = trigger;   // kept even from a bad slot, like the other items (J2-RG4-1)
        }
        if (slot_bad) {
            break;   // roam_off is judged only in a clean slot
        }
        roam_off_readback = check_get_roam_off(now_ms);
        int32_t want = trigger == WIFI_ROAM_TRIGGER_DBM ? 0 : 1;
        if (!slot_bad && trigger != -1 && roam_off_readback >= 0 && roam_off_readback != want) {
            drift = true;
            (void) iovar_set_u32("roam_off", (uint32_t) want);
            after_check_call(now_ms);
            if (!slot_bad) {
                roam_off_readback = check_get_roam_off(now_ms);
            }
        }
        break;
    }
    case CHECK_DELTA: {
        int32_t delta = check_one(IOCTL_GET_ROAM_DELTA, IOCTL_SET_ROAM_DELTA, WIFI_ROAM_DELTA_DB, now_ms, &drift);
        if (delta != -1) {
            roam_delta_readback = delta;
        }
        break;
    }
    case CHECK_PERIOD: {
        int32_t period = check_one(IOCTL_GET_ROAM_SCAN_PERIOD, IOCTL_SET_ROAM_SCAN_PERIOD, WIFI_ROAM_SCAN_PERIOD_S, now_ms,
                                   &drift);
        if (period != -1) {
            roam_scan_period_readback = period;
        }
        break;
    }
    case CHECK_PM: {
        int32_t pm = check_one(IOCTL_GET_PM, IOCTL_SET_PM, 0, now_ms, &drift);
        if (pm != -1) {
            pm_readback = pm;
        }
        break;
    }
    default:
#if WIFI_INTERFERENCE_MODE >= 0
        {
            int32_t mode = check_one(IOCTL_GET_INTERFERENCE_MODE, IOCTL_SET_INTERFERENCE_MODE, WIFI_INTERFERENCE_MODE,
                                     now_ms, &drift);
            if (mode != -1) {
                interference_readback = mode;
            }
        }
#else
        interference_readback = check_get_i32(IOCTL_GET_INTERFERENCE_MODE, now_ms);
#endif
        break;
    }
    if (drift) {
        settings_drift++;
        printf("Wi-Fi: chip setting %lu had drifted; rewritten.\n", (unsigned long) item);
    }
}
#endif

void wifi_link_poll_radio(uint32_t now_ms, bool parked, uint32_t watchdog_after_ms, bool slow) {
    if (!parked || state != LINK_UP || in_grace || settings_pending || (int32_t) (now_ms - next_poll_ms) < 0) {
        return;
    }
    next_poll_ms = now_ms + (slow ? RADIO_POLL_SLOW_MS : RADIO_POLL_MS);
    safety_phase(PH_RADIO_POLL);
    safety_watchdog_arm(WATCHDOG_CONNECT_MS);   // the car is parked: a slow query must not trip the 2 s watchdog
#if WIFI_ROAM_MODE >= 1
    if (arp_pending) {
        // Build J2: after a chip roam, tell the mesh's bridges where the car's MAC is now (parked: the send may wait)
        arp_pending = false;
        gratuitous_arps++;
        radio_guard_check();
        cyw43_arch_lwip_begin();
        etharp_gratuitous(&cyw43_state.netif[CYW43_ITF_STA]);
        cyw43_arch_lwip_end();
    } else if ((checks_left > 0 || now_ms - last_settings_check_ms >= SETTINGS_CHECK_MS) &&
               (!slow_pause || now_ms - slow_since_ms >= SLOW_PAUSE_MS)) {
        slow_pause = false;
        // Build J2: the chip's settings, read back after every chip roam and about every 72 s while parked, since a roam
        // profile can change them (wl 7.10 wlc_roam_prof_update, L). CHANGED after the J2 review (J2-DRV-5, J2-R2): all
        // six in rotation, one read per poll; a drifted value is rewritten once with its own SET and counted; the "as
        // asked" flag is judged from the fresh read-backs once the rotation is complete.
        if (checks_left == 0) {
            checks_left = CHECK_ITEMS;
            check_item = 0;
            rotation_incomplete = false;
        }
        last_settings_check_ms = now_ms;
        check_settings_item(check_item++ % CHECK_ITEMS, now_ms);
        if (--checks_left == 0) {
            if (!rotation_incomplete) {
                settings_checks++;   // full checks only (J2-RG-1)
                roam_settings_ok = roam_settings_as_asked();
            } else if (roam_settings_mismatch()) {
                roam_settings_ok = false;   // an incomplete rotation still reports a value it saw drift (J2-RG3-3)
            }
        }
    } else {
        poll_one(now_ms);
    }
#else
    poll_one(now_ms);
#endif
    if (state == LINK_UP) {
        safety_watchdog_arm(watchdog_after_ms);   // (a lost link leaves the long watchdog for the rejoin)
    }
}

static void poll_one(uint32_t now_ms) {
    uint32_t took_us = 0;
    switch (poll_index++ % 3) {
    case 0: {
        int32_t rssi = 0;
        radio_guard_check();
        uint32_t start_us = time_us_32();
        int result = cyw43_wifi_get_rssi(&cyw43_state, &rssi);
        if (result == 0 && rssi != 0) {
            rssi_dbm = rssi;
        }
        took_us = time_us_32() - start_us;
        diag_step(DIAG_STEP_RADIO, took_us);
        timeouts_in_row = result != 0 ? timeouts_in_row + 1 : 0;   // Build J
        break;
    }
    case 1: {
        // CHANGED for Build J (design review must-fix): the buffer is pre-filled with 0xA5, not 0. A reply that left it
        // unchanged or all zero means "not associated" (a NOTASSOCIATED reply copies nothing back); a failed call (a
        // timeout) means "unknown" and neither counts toward nor resets the zombie check.
        uint8_t b[6];
        memset(b, 0xA5, sizeof b);
        radio_guard_check();
        uint32_t start_us = time_us_32();
        int result = cyw43_wifi_get_bssid(&cyw43_state, b);
        took_us = time_us_32() - start_us;
        diag_step(DIAG_STEP_RADIO, took_us);
#if WIFI_ROAM_MODE >= 1
        watch_chip_roams(now_ms);   // review REG-3: a roam handled during this read makes it the new baseline, once
#endif
        if (result != 0) {
            timeouts_in_row++;
            break;
        }
        timeouts_in_row = 0;
        static const uint8_t zero[6] = {0};
        static const uint8_t fill[6] = {0xA5, 0xA5, 0xA5, 0xA5, 0xA5, 0xA5};
        if (memcmp(b, zero, sizeof zero) == 0 || memcmp(b, fill, sizeof fill) == 0) {
            // The driver may still say "up" while the radio is not associated (it acts only on some disconnect
            // events), so a run of these means a zombie link (G-WIFI-1).
            if (++zero_bssid_reads >= ZERO_LIMIT) {
                lose_link(now_ms, "radio reports no node");
                return;
            }
            break;
        }
        zero_bssid_reads = 0;
        int32_t low = ((int32_t) b[3] << 16) | ((int32_t) b[4] << 8) | b[5];
        wifi_roam_on_node(low, now_ms);   // Build J2: the node the car is on (its dwell timer and service record)
        {
            if (have_bssid && low != bssid_low) {
                bssid_changes++;
                printf("Wi-Fi: node changed ..%06lx -> ..%06lx without a link loss.\n", (unsigned long) bssid_low,
                       (unsigned long) low);
                // Tell the mesh's bridges where our MAC address is now (the radio's own roam sends nothing).
                cyw43_arch_lwip_begin();
                etharp_gratuitous(&cyw43_state.netif[CYW43_ITF_STA]);
                cyw43_arch_lwip_end();
            }
            bssid_low = low;
            have_bssid = true;
        }
        break;
    }
    default: {
        uint32_t info[3] = {SENTINEL, SENTINEL, SENTINEL};   // channel_info_t: hw_channel, target, scan_channel
        int result;
        took_us = radio_ioctl(CYW43_IOCTL_GET_CHANNEL, sizeof info, (uint8_t *) info, &result);
        if (result == 0 && info[0] != SENTINEL && info[0] > 0 && info[0] < 200) {
            channel = (int32_t) info[0];
        }
        timeouts_in_row = result != 0 ? timeouts_in_row + 1 : 0;   // Build J
        break;
    }
    }
    if (took_us > SLOW_QUERY_US) {
        next_poll_ms = now_ms + SLOW_PAUSE_MS;   // the radio is busy or the bus is short of credits: leave it alone
    }
}

int32_t wifi_link_rssi_dbm(void) { return rssi_dbm; }
int32_t wifi_link_bssid_low(void) { return bssid_low; }
int32_t wifi_link_channel(void) { return channel; }
uint32_t wifi_link_joins(void) { return joins; }
uint32_t wifi_link_join_failures(void) { return join_failures; }
uint32_t wifi_link_losses(void) { return losses; }
uint32_t wifi_link_bssid_changes(void) { return bssid_changes; }
uint32_t wifi_link_last_join_ms(void) { return last_join_ms; }
int32_t wifi_link_interference_mode(void) { return interference_readback; }
int32_t wifi_link_roam_off(void) { return roam_off_readback; }
int32_t wifi_link_roam_trigger_dbm(void) { return roam_trigger_readback; }
// ADDED for Build J
int32_t wifi_link_roam_delta(void) { return roam_delta_readback; }
int32_t wifi_link_roam_scan_period(void) { return roam_scan_period_readback; }
int32_t wifi_link_pm(void) { return pm_readback; }
int32_t wifi_link_roam_events(void) { return event19_readback; }
uint32_t wifi_link_netif_downs(void) { return netif_link_downs; }
uint32_t wifi_link_netif_ups(void) { return netif_link_ups; }

uint32_t wifi_link_chip_roams(void) { return chip_roams; }
uint32_t wifi_link_gratuitous_arps(void) { return gratuitous_arps; }
uint32_t wifi_link_grace_extensions(void) { return grace_extensions; }
uint32_t wifi_link_settings_drift(void) { return settings_drift; }
uint32_t wifi_link_settings_checks(void) { return settings_checks; }
bool wifi_link_roam_settings_ok(void) { return roam_settings_ok; }
int32_t wifi_link_join_choice(void) { return join_choice; }
int32_t wifi_link_join_margin_db(void) { return join_margin_db; }
uint32_t wifi_link_join_heard(void) { return join_heard; }
uint32_t wifi_link_host_joins(void) { return host_joins; }

int32_t wifi_link_state_code(void) {
    switch (state) {
    case LINK_BACKOFF: return 0;
    case LINK_JOINING: return 1;
    case LINK_UP: return in_grace ? 3 : 2;
    case LINK_LOST_PENDING: return 4;
    }
    return 15;
}
