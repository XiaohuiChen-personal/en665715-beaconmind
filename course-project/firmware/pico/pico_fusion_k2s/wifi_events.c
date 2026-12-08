// ADDED for Build J (2026-10-24; AI-assisted: Claude Opus 5.5 via Claude Code): see wifi_events.h.
#include "wifi_events.h"

#include <stdarg.h>
#include <stdio.h>
#include <string.h>

#include "pico/cyw43_arch.h"
#include "pico/time.h"

// The formats below are copied from cyw43-driver v1.1.1 (cyw43_ctrl.c cyw43_dump_async_event; cyw43_ll.c and
// cyw43_lwip.c CYW43_WARN, which prefixes "[CYW43] "). Another driver version may print differently: stop the build.
#if CYW43_VERSION != 0x010100
#error "wifi_events.c parses cyw43-driver v1.1.x event dumps; check cyw43_ctrl.c's formats before using this driver"
#endif

#define FMT_EVENT_START "[% 8d] ASYNC(%04x,"
#define FMT_EVENT_END ",%u,%u,%u)\n"
#define FMT_STALL "[CYW43] STALL(%u;%u-%u): timeout\n"
#define FMT_IOCTL_TIMEOUT "[CYW43] do_ioctl(%u, %u, %u): timeout\n"
#define FMT_SEND_FAILED "[CYW43] send_ethernet failed: %d\n"

// The driver's name table (cyw43_ctrl.c cyw43_async_event_name_table): an event with a name is dumped as "%s", any
// other as "%u".
static const struct { uint16_t type; const char *name; } NAMES[] = {
    {0, "SET_SSID"}, {1, "JOIN"}, {3, "AUTH"}, {6, "DEAUTH_IND"}, {7, "ASSOC"}, {11, "DISASSOC"},
    {12, "DISASSOC_IND"}, {16, "LINK"}, {46, "PSK_SUP"}, {69, "ESCAN_RESULT"}, {80, "CSA_COMPLETE_IND"},
    {87, "ASSOC_REQ_IE"}, {88, "ASSOC_RESP_IE"},
};

#define RING_SIZE 32
static wifi_event_t ring[RING_SIZE];
static uint32_t ring_head, ring_tail;   // head: next write (producer: the driver); tail: next read (the main loop)
static wifi_event_counts_t counts;
static int parse_step;                   // 0 idle, 1 start seen, 2 name / number seen
static wifi_event_t current;

static void finish_event(void) {
    wifi_event_t *e = &current;
    if (e->type == WIFI_EV_ESCAN_RESULT) {
        counts.escan_results++;
        return;
    }
    counts.events++;
    switch (e->type) {
    case WIFI_EV_LINK:
        if (e->status == 0 && (e->flags & 1)) {
            counts.link_ups++;
        } else if (e->status == 0) {
            counts.link_downs++;
            counts.last_link_down_reason = e->reason;
        }
        break;
    case WIFI_EV_DEAUTH_IND: counts.deauth_ind++; break;
    case WIFI_EV_DISASSOC_IND: counts.disassoc_ind++; break;
    case WIFI_EV_DISASSOC: counts.disassoc++; break;
    case WIFI_EV_DEAUTH: counts.deauth++; break;
    case WIFI_EV_ROAM:
        counts.roam++;
        if (e->status == 0) {
            counts.roam_ok++;   // Build J2: the chip moved to another node by itself
        }
        break;
    case WIFI_EV_ROAM_PREP: counts.roam_prep++; break;
    case WIFI_EV_ROAM_START: counts.roam_start++; break;
    case WIFI_EV_AUTH:
        if (e->status != 0 && e->status != 6) {   // 6: an unsolicited auth frame, ignored by the driver too
            counts.auth_fail++;
        } else if (e->status == 0) {
            counts.auth_ok++;
        }
        break;
    case WIFI_EV_PSK_SUP:
        if (e->status != 6) {   // 6 = keyed
            counts.psk_fail++;
        }
        break;
    default:
        break;
    }
    if (e->type == WIFI_EV_DEAUTH_IND || e->type == WIFI_EV_DISASSOC_IND || e->type == WIFI_EV_DISASSOC ||
        e->type == WIFI_EV_DEAUTH) {
        counts.last_kick_type = e->type;
        counts.last_kick_reason = e->reason;
    }
    if (ring_head - ring_tail >= RING_SIZE) {
        counts.overruns++;   // keep the oldest: they show how an episode began
        return;
    }
    ring[ring_head % RING_SIZE] = *e;
    ring_head++;
}

// Runs in the driver's context (its background worker, or the main loop inside a driver call), always under the cyw43
// lock, so one call at a time: the three calls of one event dump arrive in order.
int car_cyw43_printf(const char *fmt, ...) {
    va_list ap;
    va_start(ap, fmt);
    int result = 0;
    if (strcmp(fmt, FMT_EVENT_START) == 0) {
        current.ms = (uint32_t) va_arg(ap, int);
        current.flags = (uint16_t) va_arg(ap, unsigned int);
        parse_step = 1;
    } else if (parse_step == 1 && strcmp(fmt, "%s") == 0) {
        const char *name = va_arg(ap, const char *);
        current.type = 0xffff;
        for (size_t i = 0; i < sizeof NAMES / sizeof NAMES[0]; i++) {
            if (strcmp(NAMES[i].name, name) == 0) {
                current.type = NAMES[i].type;
                break;
            }
        }
        parse_step = 2;
    } else if (parse_step == 1 && strcmp(fmt, "%u") == 0) {
        current.type = (uint16_t) va_arg(ap, unsigned int);
        parse_step = 2;
    } else if (parse_step == 2 && strcmp(fmt, FMT_EVENT_END) == 0) {
        current.status = va_arg(ap, unsigned int);
        current.reason = va_arg(ap, unsigned int);
        (void) va_arg(ap, unsigned int);   // interface
        finish_event();
        parse_step = 0;
    } else {
        parse_step = 0;
        if (strcmp(fmt, FMT_STALL) == 0) {
            counts.stall_timeouts++;
            counts.last_stall_timeout_ms = to_ms_since_boot(get_absolute_time());
        } else if (strcmp(fmt, FMT_IOCTL_TIMEOUT) == 0) {
            counts.ioctl_timeouts++;
        } else if (strcmp(fmt, FMT_SEND_FAILED) == 0) {
            counts.send_failures++;
        }
        result = vprintf(fmt, ap);   // every other print (and the warnings) still reaches the console, as before
    }
    va_end(ap);
    return result;
}

void wifi_events_counts(wifi_event_counts_t *out) {
    cyw43_arch_lwip_begin();
    *out = counts;
    cyw43_arch_lwip_end();
}

uint32_t wifi_events_take(wifi_event_t *out, uint32_t max) {
    uint32_t n = 0;
    cyw43_arch_lwip_begin();
    while (n < max && ring_tail != ring_head) {
        out[n++] = ring[ring_tail % RING_SIZE];
        ring_tail++;
    }
    cyw43_arch_lwip_end();
    return n;
}

const char *wifi_events_name(uint16_t type) {
    switch (type) {
    case WIFI_EV_ROAM: return "ROAM";
    case WIFI_EV_PRUNE: return "PRUNE";
    case WIFI_EV_ROAM_PREP: return "ROAM_PREP";
    case WIFI_EV_ROAM_START: return "ROAM_START";
    case WIFI_EV_DEAUTH: return "DEAUTH";
    default:
        for (size_t i = 0; i < sizeof NAMES / sizeof NAMES[0]; i++) {
            if (NAMES[i].type == type) {
                return NAMES[i].name;
            }
        }
        return NULL;
    }
}
