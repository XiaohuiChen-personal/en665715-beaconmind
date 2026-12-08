#ifndef WIFI_EVENTS_H
#define WIFI_EVENTS_H

// ADDED for Build J (2026-10-24; AI-assisted: Claude Opus 5.5 via Claude Code): the Wi-Fi chip's events, seen without
// a single radio call. cyw43-driver v1.1.1 dumps every async event through CYW43_PRINTF when CYW43_TRACE_ASYNC_EV is
// set (cyw43_ctrl.c, cyw43_dump_async_event, called before the driver's own handler), and warns through it on a bus
// credit timeout, an ioctl timeout and a failed send. car_cyw43_printf (cyw43_hook.h) reads those calls' arguments
// directly (no formatting, no USB output for them), keeps counters, and queues the events in a small ring that the
// main loop drains for the console. Every other driver print is forwarded to printf as before. The approach follows
// the design's event tap (reference/hardware/wifi-roaming-design-2026-10-23.md, section 4.2), re-implemented here.

#include <stdbool.h>
#include <stdint.h>

// cyw43 event numbers used here (cyw43_ll.h; 19, 32 and 37 follow the Broadcom numbering).
enum {
    WIFI_EV_SET_SSID = 0, WIFI_EV_JOIN = 1, WIFI_EV_AUTH = 3, WIFI_EV_DEAUTH = 5, WIFI_EV_DEAUTH_IND = 6,
    WIFI_EV_ASSOC = 7, WIFI_EV_DISASSOC = 11, WIFI_EV_DISASSOC_IND = 12, WIFI_EV_LINK = 16, WIFI_EV_ROAM = 19,
    WIFI_EV_PRUNE = 23, WIFI_EV_ROAM_PREP = 32, WIFI_EV_ROAM_START = 37, WIFI_EV_PSK_SUP = 46,
    WIFI_EV_ESCAN_RESULT = 69,
};

typedef struct {
    uint32_t ms;       // the driver's time stamp (ms since boot)
    uint16_t type;     // WIFI_EV_*, 0xffff if the dump named an event this table does not know
    uint16_t flags;    // for LINK, bit 0 = up
    uint32_t status;
    uint32_t reason;
} wifi_event_t;

typedef struct {
    uint32_t events;          // events parsed (scan results excluded)
    uint32_t escan_results;   // scan results: counted only, never queued (a scan would flood the ring)
    uint32_t overruns;        // events dropped because the ring was full
    uint32_t link_ups, link_downs, last_link_down_reason;
    uint32_t deauth_ind, disassoc_ind, disassoc, deauth;   // kicks and own disconnects
    uint32_t last_kick_type, last_kick_reason;
    uint32_t roam, roam_prep, roam_start;                  // roam-related events (19 needs the event mask, wifi_link.c)
    uint32_t auth_fail, psk_fail;                          // AUTH / PSK_SUP with a failure status
    uint32_t roam_ok, auth_ok;                             // Build J2: ROAM with status 0 (a chip roam), AUTH status 0
    uint32_t stall_timeouts;    // "[CYW43] STALL(...): timeout": a send waited 1 s for bus credits
    uint32_t last_stall_timeout_ms;   // when the last one was printed (ms since boot; 0 = none)
    uint32_t ioctl_timeouts;    // "[CYW43] do_ioctl(...): timeout"
    uint32_t send_failures;     // "[CYW43] send_ethernet failed"
} wifi_event_counts_t;

// Copies the counters (taken under the cyw43 lock).
void wifi_events_counts(wifi_event_counts_t *out);
// Takes up to max queued events out of the ring (under the cyw43 lock); returns how many.
uint32_t wifi_events_take(wifi_event_t *out, uint32_t max);
// A short name for the console ("LINK", "AUTH", ... or "ev%u" style numbers are left to the caller).
const char *wifi_events_name(uint16_t type);

#endif
