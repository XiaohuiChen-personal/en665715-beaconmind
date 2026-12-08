#ifndef DRIVE_CONTROL_H
#define DRIVE_CONTROL_H

#include <stdbool.h>
#include <stdint.h>

enum {
    DRIVE_STATUS_STOPPED = 0,
    DRIVE_STATUS_DRIVING = 1,
    DRIVE_STATUS_TIMEOUT_STOP = 2,
};

void drive_control_init(void);

// Apply a velocity command: linear in m/s (forward is positive) and angular
// in rad/s (counterclockwise, a left turn, is positive). Returns the status.
int32_t drive_control_command(float linear, float angular, uint32_t now_ms);

// Call often. Stops the wheels if no command arrived for DRIVE_TIMEOUT_MS.
int32_t drive_control_update(uint32_t now_ms);

void drive_control_stop(void);

// ADDED for Build D (2026-10-18; AI-assisted: Claude Opus 5.5 via Claude Code): the duties applied per WHEEL now
// (-1.0 to 1.0, after MIN_DUTY and, since Build E, the soft-start ramp; 0 after a stop). Whether the driver is enabled is the STBY pin (tb6612.h).
void drive_control_duties(float *left, float *right);

// ADDED for Build F (2026-10-19; AI-assisted: Claude Opus 5.5 via Claude Code): start-assists since boot, and whether
// one is running now (drive_control.c, STALL_COUNTS).
uint32_t drive_control_assists(void);
bool drive_control_assisting(void);

// ADDED for Build I (2026-10-22; AI-assisted: Claude Opus 5.5 via Claude Code): stall cut-offs since boot, and the
// wheels held at 0 now: bit 0 left cut off, 1 right cut off (until the next stop or reversal), 2 left locked, 3 right
// locked (until the Pico restarts) (drive_control.c, CUTOFF_MS).
uint32_t drive_control_cutoffs(void);
uint32_t drive_control_cut_off_wheels(void);

// ADDED for Build K (2026-10-25; AI-assisted: Claude Opus 5.5 via Claude Code): the open-loop speed-to-duty map's
// smallest duty and full-PWM wheel speed (m/s). A value <= 0 keeps the current one; a value outside the accepted range
// (drive_control.c) is ignored and makes the call return false. Applies from the next command; lasts until restart.
bool drive_control_set_map(float min_duty, float max_wheel_speed_mps);
void drive_control_get_map(float *min_duty, float *max_wheel_speed_mps);

#endif
