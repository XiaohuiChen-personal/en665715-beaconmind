#ifndef ENCODERS_H
#define ENCODERS_H

#include <stdint.h>

// Course robot wiring: left GP18/GP19, right GP20/GP21 (instructor's values).
// CHANGED for Xiaohui Chen's car (2026-10-16; AI-assisted: Claude Opus 5.5 via Claude Code). The car's encoders are
// wired to GP16/GP17 and GP18/GP19 (reference/hardware/wiring-plan.md section 4), and its front is the camera / caster
// end, where driver channel A drives the RIGHT wheel (Module 6, IMU-verified). The Module 5 pin test saw channel A's
// motor only on GP18/GP19, so in this frame GP18/GP19 is the right encoder and GP16/GP17 the left one. The bench test
// (guide step 7.5) checks it: turning the LEFT wheel must change Ticks L.
#define ENCODER_LEFT_A_PIN 16
#define ENCODER_LEFT_B_PIN 17
#define ENCODER_RIGHT_A_PIN 18
#define ENCODER_RIGHT_B_PIN 19

// Counts per wheel turn with x4 decoding: 12 PPR x 90 gear ratio x 4 edges
#define ENCODER_COUNTS_PER_REV 4320

// ADDED for Build H (2026-10-22; AI-assisted: Claude Opus 5.5 via Claude Code). The left motor fitted on 2026-10-22
// gives the normal ~4,320 edges per wheel turn, but its two channels are not a clean quadrature pair: the decoder
// turns only 67-80 % of them into net counts (hand turns, motors off: 1.27-1.49 edges per count; the right encoder
// 1.00), and the share changed when the plug was re-seated. Yet in every 20 ms window where the wheel moved (about
// 1,500 windows, floor_logs/m24_cal and m24_lifted) the decoded direction was right, and the edges matched the IMU
// heading. In edge mode an encoder counts every edge as one count, signed by the direction the decoder has been
// seeing lately (encoders.c), so it gives about 4,320 counts per turn again (the floor log suggests 0.5-2 % more;
// measure it before relying on it). 0 = plain x4 decoding.
#define ENCODER_LEFT_EDGE_MODE 1
#define ENCODER_RIGHT_EDGE_MODE 0

// Start counting edges on both channels of both encoders (x4 decoding).
void encoders_init(void);

// Total counts since power-on. Both wheels count UP when the robot drives forward.
void encoders_read(int32_t *left, int32_t *right);

// Number of impossible transitions seen (both A and B changed at once).
// Should stay at or near 0; a growing number means missed edges or noise.
uint32_t encoders_error_count(void);

// ADDED for Build D (2026-10-18; AI-assisted: Claude Opus 5.5 via Claude Code): all encoder edges seen since power-on.
uint32_t encoders_edge_count(void);

// ADDED for Build H (2026-10-22; AI-assisted: Claude Opus 5.5 via Claude Code): the plain x4 quadrature counts, the
// same signs as encoders_read(). Equal to encoders_read() for an encoder not in edge mode.
void encoders_read_quadrature(int32_t *left, int32_t *right);

#endif
