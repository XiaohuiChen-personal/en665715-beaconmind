// ADDED for Build J2 (2026-10-24; AI-assisted: Claude Opus 5.5 via Claude Code): see wifi_roam.h. The service record
// and the score follow the design's per-node service record (reference/hardware/wifi-roaming-design-2026-10-23.md, 4.4):
// penalty = min(12 dB, 3 dB x stall-seconds per minute), halved until the node has served 2 min; the record lives in RAM
// and is seeded from the priors at boot, so a reboot does not forget the wireless-backhaul nodes.
#include "wifi_roam.h"

#include <stddef.h>

#define NODES_MAX 8
#define MINUTE_MS 60000
#define PENALTY_MAX_DB 12
#define PENALTY_DB_PER_STALL_S 3
#define FULL_RECORD_MS 120000     // below this much service the penalty counts half

typedef struct {
    bool used;
    int32_t low;
    int8_t prior_db;
    uint32_t service_ms;          // parked service with a working session, since boot
    uint32_t minute_ms, minute_stall_ms;
    uint32_t service_x10;         // average stall-seconds per minute x 10 (updated once per served minute)
    // One block per reason, each with its own expiry (final check J2-RG3-1): a lost link and a failed join
    bool lost_on, failed_on;
    uint32_t lost_until_ms, failed_until_ms;
} node_t;

static node_t nodes[NODES_MAX];
static int32_t current;
static uint32_t dwell_start_ms, last_tick_ms;
static bool ticked;

static node_t *find(int32_t low) {
    for (int i = 0; i < NODES_MAX; i++) {
        if (nodes[i].used && nodes[i].low == low) {
            return &nodes[i];
        }
    }
    return NULL;
}

static node_t *find_or_add(int32_t low) {
    node_t *n = find(low);
    if (n != NULL || low == 0) {
        return n;
    }
    node_t *slot = NULL;
    for (int i = 0; i < NODES_MAX && slot == NULL; i++) {
        if (!nodes[i].used) {
            slot = &nodes[i];
        }
    }
    if (slot == NULL) {
        // full: reuse the least-served node without a prior, an unblocked one first (review J2-ROAM-4: the whole table is
        // searched, not just up to the first candidate)
        for (int i = 0; i < NODES_MAX; i++) {
            node_t *c = &nodes[i];
            if (c->prior_db != 0 || c->low == current) {
                continue;
            }
            bool slot_blocked = slot != NULL && (slot->lost_on || slot->failed_on);   // flags as last seen (a
            bool c_blocked = c->lost_on || c->failed_on;                               // preference only)
            if (slot == NULL || (slot_blocked && !c_blocked) ||
                (slot_blocked == c_blocked && c->service_ms < slot->service_ms)) {
                slot = c;
            }
        }
    }
    if (slot == NULL) {
        return NULL;
    }
    *slot = (node_t) {.used = true, .low = low};
    return slot;
}

void wifi_roam_init(void) {
    static const struct { int32_t low; int8_t db; } priors[] = WIFI_NODE_PRIORS;
    for (size_t i = 0; i < sizeof priors / sizeof priors[0]; i++) {
        node_t *n = find_or_add(priors[i].low);
        if (n != NULL) {
            n->prior_db = priors[i].db;
        }
    }
#if defined(WIFI_PIN_NODE)
    if (WIFI_PIN_NODE != 0) {
        node_t *n = find_or_add(WIFI_PIN_NODE);
        if (n != NULL) {
            n->prior_db = (int8_t) (n->prior_db + WIFI_PREFER_DB);
        }
    }
#endif
}

void wifi_roam_on_node(int32_t low, uint32_t now_ms) {
    if (low != current) {
        current = low;
        dwell_start_ms = now_ms;
        (void) find_or_add(low);
    }
}

void wifi_roam_tick(uint32_t now_ms, bool serving) {
    uint32_t dt = ticked ? now_ms - last_tick_ms : 0;
    last_tick_ms = now_ms;
    ticked = true;
    if (dt > 1000) {
        dt = 1000;   // a long blocking pass is not service time
    }
    node_t *n = serving ? find(current) : NULL;
    if (n == NULL) {
        return;
    }
    n->service_ms += dt;
    n->minute_ms += dt;
    if (n->minute_ms >= MINUTE_MS) {
        uint32_t minute_x10 = n->minute_stall_ms / 100;   // stall-seconds in this minute x 10
        n->service_x10 = (7 * n->service_x10 + 3 * minute_x10) / 10;
        n->minute_ms = 0;
        n->minute_stall_ms = 0;
    }
}

void wifi_roam_note_stall(int32_t low, uint32_t stall_ms) {
    node_t *n = find(low);
    if (n != NULL) {
        n->minute_stall_ms += stall_ms;
    }
}

static void expire_blocks(node_t *n, uint32_t now_ms) {
    if (n->lost_on && (int32_t) (now_ms - n->lost_until_ms) >= 0) {
        n->lost_on = false;
    }
    if (n->failed_on && (int32_t) (now_ms - n->failed_until_ms) >= 0) {
        n->failed_on = false;
    }
}

static bool is_blocked(node_t *n, uint32_t now_ms) {
    if (n == NULL) {
        return false;
    }
    expire_blocks(n, now_ms);
    return n->lost_on || n->failed_on;
}

// A live failed-join block (the delta rule never overrides it; REG-2).
static bool join_failed(node_t *n, uint32_t now_ms) {
    return is_blocked(n, now_ms) && n->failed_on;
}

void wifi_roam_block(int32_t low, uint32_t ms, uint32_t now_ms, int reason) {
    node_t *n = find_or_add(low);
    if (n == NULL) {
        return;
    }
    expire_blocks(n, now_ms);
    bool *on = reason == WIFI_BLOCK_JOIN_FAILED ? &n->failed_on : &n->lost_on;
    uint32_t *until = reason == WIFI_BLOCK_JOIN_FAILED ? &n->failed_until_ms : &n->lost_until_ms;
    uint32_t t = now_ms + ms;
    if (!*on || (int32_t) (t - *until) > 0) {
        *until = t;   // each reason extends only its own expiry
    }
    *on = true;
}

int32_t wifi_roam_penalty_db(int32_t low) {
    node_t *n = find(low);
    if (n == NULL) {
        return 0;
    }
    uint32_t p = PENALTY_DB_PER_STALL_S * n->service_x10 / 10;
    if (p > PENALTY_MAX_DB) {
        p = PENALTY_MAX_DB;
    }
    if (n->service_ms < FULL_RECORD_MS) {
        p /= 2;
    }
    return (int32_t) p;
}

int32_t wifi_roam_score_bonus_db(int32_t low, uint32_t now_ms) {
    (void) now_ms;
    node_t *n = find(low);
    return (n != NULL ? n->prior_db : 0) - wifi_roam_penalty_db(low);
}

// CHANGED after the J2 fix verification (FIXCHECK-J2-R3, REG-2): blocked nodes are left out unless every heard node is
// blocked; nodes below floor_dbm (the chip's roam trigger) are left out while an eligible node at or above it is heard,
// since joining one would keep the chip roam-scanning; and when every eligible node is below it, the strongest eligible
// one is taken if it is more than delta_db stronger than the score's pick (the chip's own roam would move there).
// Round 3 (J2-RG-2): while the chip's roam engine is on, that last rule also counts a node blocked only for a lost link
// (the chip ignores the host's blocks and would roam straight back to it); a node blocked for a failed join never is.
int wifi_roam_choose(const int32_t *lows, const int16_t *rssi, int n, uint32_t now_ms, int floor_dbm, int delta_db,
                     bool chip_roams, int *margin_db) {
    bool all_blocked = true, any_above = false;
    for (int i = 0; i < n; i++) {
        if (!is_blocked(find(lows[i]), now_ms)) {
            all_blocked = false;
        }
    }
    for (int i = 0; i < n; i++) {
        if ((all_blocked || !is_blocked(find(lows[i]), now_ms)) && rssi[i] >= floor_dbm) {
            any_above = true;
        }
    }
    int best = -1, strongest = -1, best_score = 0, second_score = 0;
    bool have_second = false;
    for (int i = 0; i < n; i++) {
        bool eligible = all_blocked || !is_blocked(find(lows[i]), now_ms);
        if (!eligible || (any_above && rssi[i] < floor_dbm)) {
            continue;
        }
        int score = rssi[i] + (int) wifi_roam_score_bonus_db(lows[i], now_ms);
        if (best < 0 || score > best_score) {
            if (best >= 0) {
                second_score = best_score;
                have_second = true;
            }
            best = i;
            best_score = score;
        } else if (!have_second || score > second_score) {
            second_score = score;
            have_second = true;
        }
    }
    for (int i = 0; i < n && best >= 0 && !any_above; i++) {
        node_t *nd = find(lows[i]);
        bool eligible = all_blocked || !is_blocked(nd, now_ms);
        bool chip_target = eligible || (chip_roams && !join_failed(nd, now_ms));
        if (chip_target && (strongest < 0 || rssi[i] > rssi[strongest])) {
            strongest = i;
        }
    }
    if (best >= 0 && !any_above && strongest >= 0 && rssi[strongest] - rssi[best] > delta_db) {
        best = strongest;   // review J2-ROAM-6: where the chip would roam to at once
        have_second = false;
    }
    if (margin_db != NULL) {
        *margin_db = best < 0 ? 0 : !have_second ? 99 : best_score - second_score;
    }
    return best;
}

int32_t wifi_roam_current(void) {
    return current;
}

uint32_t wifi_roam_dwell_s(uint32_t now_ms) {
    return current == 0 ? 0 : (now_ms - dwell_start_ms) / 1000;
}

uint32_t wifi_roam_service_x10(int32_t low) {
    node_t *n = find(low);
    return n != NULL ? n->service_x10 : 0;
}

uint32_t wifi_roam_blocked_count(uint32_t now_ms) {
    uint32_t count = 0;
    for (int i = 0; i < NODES_MAX; i++) {
        if (nodes[i].used && is_blocked(&nodes[i], now_ms)) {
            count++;
        }
    }
    return count;
}
