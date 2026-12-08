#ifndef WIFI_ROAM_H
#define WIFI_ROAM_H

// ADDED for Build J2 (2026-10-24; AI-assisted: Claude Opus 5.5 via Claude Code): the host's node choice for roaming
// mode 1 (wifi_link.h WIFI_ROAM_MODE; reference/hardware/wifi-roaming-design-2026-10-23.md, section 4.4). No radio calls:
// a small table of mesh nodes (the last three bytes of each 2.4 GHz BSSID) with a configured prior, a service record
// (stall-seconds per minute while parked on that node) and a block. At every host join wifi_link.c scores the nodes the
// scan heard and joins the best by BSSID; the chip's own roaming covers emergencies in between.
//
// Priors: the home mesh has two satellites with a wireless backhaul near the car (..b955c8 and ..b75a08; which room each
// stands in is left out of this public copy), whose 1 Mb/s mesh frames on channel 6 and second radio hop cost the car
// service even at a stronger signal (on 2026-10-21 one of them lost about 5 times more than a wired node at the same
// spot), so they start 6 dB down; the wired nodes start at 0. WIFI_PIN_NODE, if set,
// becomes a preference of WIFI_PREFER_DB instead of a pin. Override WIFI_NODE_PRIORS in wifi_config.h for another home.

// REDACTED for the public repository (2026-12-08; AI-assisted: Claude Opus 5.5 via Claude Code): room names removed
// from the comment above; the code is unchanged.

#include <stdbool.h>
#include <stdint.h>

#include "wifi_config.h"

#ifndef WIFI_NODE_PRIORS
#define WIFI_NODE_PRIORS {{0xb955c8, -6}, {0xb75a08, -6}}
#endif
#ifndef WIFI_PREFER_DB
#define WIFI_PREFER_DB 3
#endif

void wifi_roam_init(void);
// The node the car is on now (from the BSSID poll), 0 = none.
void wifi_roam_on_node(int32_t low, uint32_t now_ms);
// Every main-loop pass: service time on the current node accrues while parked with a working session.
void wifi_roam_tick(uint32_t now_ms, bool serving);
// A completed delivery stall of stall_ms, charged to node low (the node the car was on when it began; 0 = nobody).
// pico_odometry.c decides what counts: the silence beyond the 1 s sync period, beyond 0.5 s, in episodes of 1 s or more.
void wifi_roam_note_stall(int32_t low, uint32_t stall_ms);
// Keep a node out of host joins for ms; the last usable node is never excluded. reason: WIFI_BLOCK_LOST_LINK (it
// dropped the car) or WIFI_BLOCK_JOIN_FAILED (a join to it failed; never chosen while blocked, even by the delta rule).
enum { WIFI_BLOCK_LOST_LINK = 1, WIFI_BLOCK_JOIN_FAILED = 2 };
void wifi_roam_block(int32_t low, uint32_t ms, uint32_t now_ms, int reason);
// Index of the best node among n heard ones (lows, rssi from the join scan), or -1 if n == 0; *margin_db = its score
// lead over the runner-up among the nodes considered (99 when alone, or when the delta rule below picked it).
// Considered: unblocked nodes (all of them if every heard node is blocked), and of those only the ones at or above
// floor_dbm while any is; if none is, the strongest considered node replaces the score's pick when it is more than
// delta_db stronger (wifi_link.c passes the chip's roam trigger and delta); with chip_roams (the chip's roam engine is
// on) that strongest node may be one blocked only for a lost link, since the chip would roam straight back to it.
int wifi_roam_choose(const int32_t *lows, const int16_t *rssi, int n, uint32_t now_ms, int floor_dbm, int delta_db,
                     bool chip_roams, int *margin_db);

int32_t wifi_roam_current(void);
uint32_t wifi_roam_dwell_s(uint32_t now_ms);
int32_t wifi_roam_score_bonus_db(int32_t low, uint32_t now_ms);   // prior - service penalty (no RSSI, no block)
int32_t wifi_roam_penalty_db(int32_t low);
uint32_t wifi_roam_service_x10(int32_t low);   // stall-seconds per minute x 10 (the node's average)
uint32_t wifi_roam_blocked_count(uint32_t now_ms);

#endif
