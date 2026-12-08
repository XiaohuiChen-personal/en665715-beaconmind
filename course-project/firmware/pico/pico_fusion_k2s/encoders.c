#include "encoders.h"

#include "hardware/gpio.h"
#include "hardware/sync.h"
#include "hardware/timer.h"

// The motors are mirror-mounted, so their raw counts have opposite signs. On the
// course robot the RIGHT encoder counts DOWN when the robot drives forward, so it
// is flipped and both wheels count up for forward motion (tested on the robot).
// If the bench test in the guide shows a wheel counting the wrong way, flip its sign.
#define LEFT_SIGN (+1)
#define RIGHT_SIGN (-1)

// Quadrature decoder lookup table.
// Index = 4 * previous_state + current_state, where state = 2*A + B.
// +1 / -1 = one step forward / backward, 0 = no change or an impossible jump.
static const int8_t QDEC[16] = {
     0, -1, +1,  0,
    +1,  0,  0, -1,
    -1,  0,  0, +1,
     0, +1, -1,  0,
};

// ADDED for Build H (2026-10-22; AI-assisted: Claude Opus 5.5 via Claude Code): edge mode (encoders.h). The direction
// is the running sum of the decoded steps, clamped to +-EDGE_TREND_MAX: a lost quadrature cycle dips it by about 2,
// so the clamp keeps it on the right side while the wheel turns one way, and a reversal flips it after about
// EDGE_TREND_MAX net steps (~0.5 mm of wheel travel counted the wrong way). After EDGE_REST_US without an edge the
// wheel has stopped, so the sum restarts from 0 and the next move sets the direction within a few edges.
#define EDGE_TREND_MAX 8
#define EDGE_REST_US 50000

typedef struct {
    uint pin_a;
    uint pin_b;
    uint8_t state;
    volatile int32_t count;
    // Build H
    bool edge_mode;
    volatile int32_t quad;      // plain x4 count (= count when not in edge mode)
    int8_t trend;               // edge mode: recent decoded direction
    uint32_t last_edge_us;
} encoder_t;

static encoder_t left_enc = {ENCODER_LEFT_A_PIN, ENCODER_LEFT_B_PIN, 0, 0, ENCODER_LEFT_EDGE_MODE, 0, 0, 0};
static encoder_t right_enc = {ENCODER_RIGHT_A_PIN, ENCODER_RIGHT_B_PIN, 0, 0, ENCODER_RIGHT_EDGE_MODE, 0, 0, 0};
static volatile uint32_t error_count = 0;
// ADDED for Build D (2026-10-18; AI-assisted: Claude Opus 5.5 via Claude Code): every encoder interrupt. With clean
// signals one edge = one count, so edges far above the count change (or growing errors) mean noise on the encoder
// wires, e.g. from the motors' brushes.
static volatile uint32_t edge_count = 0;

static uint8_t read_state(const encoder_t *enc) {
    return (uint8_t) ((gpio_get(enc->pin_a) << 1) | gpio_get(enc->pin_b));
}

static void update(encoder_t *enc) {
    uint8_t now = read_state(enc);
    uint8_t index = (uint8_t) ((enc->state << 2) | now);
    // Index 3, 6, 9, 12: both A and B changed at once, so an edge was missed
    if (now != enc->state && QDEC[index] == 0) {
        error_count++;
    }
    enc->quad += QDEC[index];
    enc->state = now;
    if (!enc->edge_mode) {
        enc->count += QDEC[index];
        return;
    }
    // Build H edge mode: this edge is one count in the recent direction (none while that is still unknown)
    uint32_t now_us = time_us_32();
    if (now_us - enc->last_edge_us > EDGE_REST_US) {
        enc->trend = 0;
    }
    enc->last_edge_us = now_us;
    int trend = enc->trend + QDEC[index];
    enc->trend = (int8_t) (trend > EDGE_TREND_MAX ? EDGE_TREND_MAX : trend < -EDGE_TREND_MAX ? -EDGE_TREND_MAX : trend);
    if (enc->trend > 0) {
        enc->count++;
    } else if (enc->trend < 0) {
        enc->count--;
    }
}

// Runs on every rising AND falling edge of all four encoder pins (x4 decoding)
static void encoder_irq(uint gpio, uint32_t events) {
    (void) events;
    edge_count++;
    if (gpio == ENCODER_LEFT_A_PIN || gpio == ENCODER_LEFT_B_PIN) {
        update(&left_enc);
    } else if (gpio == ENCODER_RIGHT_A_PIN || gpio == ENCODER_RIGHT_B_PIN) {
        update(&right_enc);
    }
}

static void setup_pin(uint pin) {
    gpio_init(pin);
    gpio_set_dir(pin, GPIO_IN);
    gpio_pull_up(pin);
}

void encoders_init(void) {
    const uint pins[] = {ENCODER_LEFT_A_PIN, ENCODER_LEFT_B_PIN,
                         ENCODER_RIGHT_A_PIN, ENCODER_RIGHT_B_PIN};
    for (int i = 0; i < 4; i++) {
        setup_pin(pins[i]);
    }
    left_enc.state = read_state(&left_enc);
    right_enc.state = read_state(&right_enc);

    const uint32_t edges = GPIO_IRQ_EDGE_RISE | GPIO_IRQ_EDGE_FALL;
    gpio_set_irq_enabled_with_callback(pins[0], edges, true, &encoder_irq);
    for (int i = 1; i < 4; i++) {
        gpio_set_irq_enabled(pins[i], edges, true);
    }
}

void encoders_read(int32_t *left, int32_t *right) {
    // Pause interrupts briefly so both counts come from the same instant
    uint32_t irq_state = save_and_disable_interrupts();
    int32_t l = left_enc.count;
    int32_t r = right_enc.count;
    restore_interrupts(irq_state);
    *left = LEFT_SIGN * l;
    *right = RIGHT_SIGN * r;
}

// ADDED for Build H (2026-10-22; AI-assisted: Claude Opus 5.5 via Claude Code).
void encoders_read_quadrature(int32_t *left, int32_t *right) {
    uint32_t irq_state = save_and_disable_interrupts();
    int32_t l = left_enc.quad;
    int32_t r = right_enc.quad;
    restore_interrupts(irq_state);
    *left = LEFT_SIGN * l;
    *right = RIGHT_SIGN * r;
}

uint32_t encoders_error_count(void) {
    return error_count;
}

uint32_t encoders_edge_count(void) {
    return edge_count;
}
