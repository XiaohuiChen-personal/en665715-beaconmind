#include "drive_control.h"

#include <stdbool.h>

#include "hardware/structs/sio.h"
#include "pico/time.h"

#include "encoders.h"
#include "tb6612.h"

// ===== Calibrate these for your robot =====
// CALIBRATED for Xiaohui Chen's car (2026-10-17; AI-assisted: Claude Opus 5.5 via Claude Code).
// Instructor values: WHEEL_SEPARATION_M 0.127f, MAX_WHEEL_SPEED_MPS 0.40f, MIN_DUTY 0.40f. With them, the first
// driven check on the floor (floor_logs/dircheck_*): `move_test.py turn 20` stalled at 18.5 deg and timed out (its
// slowest command, 0.3 rad/s, maps to duty ~0.43, too weak to pivot this car), and `straight 0.2` veered +13 deg left
// (right wheel 4665 counts vs left 4042) because 0.40 m/s, about twice this car's top speed, shrinks the heading
// hold's speed difference to a small duty difference. These values only shape the open-loop drive; odometry is not
// affected (it uses its own wheel_diameter / wheel_separation parameters).
// Distance between the centers of the two drive wheels, in meters.
// Course robot: 5 in center to center (4 in between the inside edges of the
// wheels, plus half of each 1 in wide wheel).
// This car: 0.1335 m = (outer 0.160 + inner 0.107) / 2, measured 2026-10-10 (course-project/configs/car.json).
#define WHEEL_SEPARATION_M 0.1335f
// Wheel speed at full PWM, in m/s. TT 1:90 motors: about 0.38 m/s with no load
// (113 RPM). With encoders you can measure it (PID guide, Step 6).
// This car: 0.215 m/s, the consistent fit of the Module 6 floor calibration (course-project/research/
// 2026-10-11-sim-to-real-drive-lessons.md, F4).
#define MAX_WHEEL_SPEED_MPS 0.215f
// Smallest PWM fraction that turns a wheel under load. Lower commands are
// raised to at least this value so the motors do not stall.
// This car: 0.46, so the slowest pivot command (0.3 rad/s -> 0.02 m/s per wheel) gets duty ~0.51; Module 6 measured
// pivots moving at duty 0.464 (research note F3), and duty ~0.43 stalled here.
// 0.58, 0.70 and 0.55 (with a kick-start) were tried with the 20 kHz PWM experiment (tb6612.c) and reverted with it.
#define MIN_DUTY 0.46f

// Same limits as the Gazebo robot's DiffDrive plugin
#define MAX_LINEAR_MPS 0.30f
#define MAX_ANGULAR_RPS 1.50f

// Stop if no command arrives for this long (lost Wi-Fi, crashed agent, ...)
#define DRIVE_TIMEOUT_MS 500

// ADDED for Xiaohui Chen's car (2026-10-17; AI-assisted: Claude Opus 5.5 via Claude Code): kick-start. When a wheel
// starts from rest or reverses, it gets full power for KICK_MS, then its normal duty. The 1.2 kHz PWM used to give
// this breakaway torque at every pulse; at 20 kHz (tb6612.c, the Wi-Fi fix) the current is smooth and a pivot left one
// wheel stuck. The kick is ended by drive_control_update, which the main loop calls every ~10 ms.
// 0 = off: the firmware flashed for the final runs (UF2 4e488b94) has no kick. A 50 ms kick was built (UF2 2c06ce82)
// for the right wheel's occasional stuck right pivots but never flashed: the kick drives both wheels at full duty at
// the same moment, the very load that sags the AA pack (evidence/precheck-notes.md). It was first written for the
// 20 kHz experiment.
#define KICK_MS 0
#define KICK_DUTY 1.0f

// ADDED for Xiaohui Chen's car (2026-10-19; AI-assisted: Claude Opus 5.5 via Claude Code), Build E: soft start.
// Build D's black box (floor_logs/d17_battery_floor_vsys) caught the battery-only crash: 23 ms after both wheels
// jumped from 0 to duty 0.71 on the floor, the Pico's VSYS fell from 3.40 V to 1.64 V (its regulator needs >= 1.8 V)
// and the chip took a HardFault. Two stalled motors draw their largest current at the first instant, through about
// 2 ohm of battery holder, cells and wiring (evidence/precheck-notes.md). Here a rising duty is ramped: it climbs by
// at most 1.0 per RAMP_MS_FULL (0 -> 0.71 in ~210 ms), so the current builds while the motors gain speed and
// back-EMF. Falling duties and stops apply at once; a reversal drops to 0 first and then ramps. The step per update
// is capped at RAMP_MAX_STEP_MS of elapsed time, so a stale timestamp or a stalled loop never turns into a jump.
#define RAMP_MS_FULL 300
#define RAMP_MAX_STEP_MS 30

// ADDED for Xiaohui Chen's car (2026-10-19; AI-assisted: Claude Opus 5.5 via Claude Code), Build F: start-assist.
// The right motor sometimes does not start at all: lifted on USB power (floor_logs/d21_newboard_lifted, with a new
// TB6612 board) it stayed at 0 counts for 8 s at duty 0.96 and in 4 of 4 start pulses, then started 3 of 3 times a
// minute later with nothing changed (d22_right_starts); a finger flick always freed it. That is a worn brushed motor
// stopping on a bad commutator spot. Until the motor is replaced: when a wheel is commanded, has reached its ramped
// duty, and its encoder moves fewer than STALL_COUNTS in STALL_MS (a turning wheel makes thousands of counts per
// second), it gets a reverse jog (ASSIST_REVERSE_MS) and a forward push (ASSIST_FORWARD_MS) at ASSIST_DUTY, then its
// normal duty again: the electronic finger flick. At most ASSIST_MAX_TRIES per start (reset when the wheel moves,
// stops or reverses), never both wheels at once (two stalled motors' current stacked on the weak battery is what
// crashed the Pico), and a zero command stops a wheel at once, mid-assist included.
#define STALL_COUNTS 15
#define STALL_MS 250
#define ASSIST_REVERSE_MS 60
#define ASSIST_FORWARD_MS 120
#define ASSIST_DUTY 0.8f
#define ASSIST_MAX_TRIES 3
// Only forward progress counts, and the tries reset only after RESET_COUNTS of it since the last assist (1/20 turn):
// on the first held-wheel test (floor_logs/d24_assist_hold) the tyre's rubber sprang back and forth by more than
// STALL_COUNTS after each jog, which reset the tries every time (11 assists in 5 s instead of 3).
#define RESET_COUNTS 216
// Build F.2 (2026-10-19, from an independent review): the deadman timer also drops STBY when an assist phase runs
// more than ASSIST_OVERDUE_MS past its planned end (the main loop ends the phases, so a stalled loop would otherwise
// leave a reverse jog on until the 600 ms deadman), and the forward push is never weaker than the command itself.
#define ASSIST_OVERDUE_MS 50

// ADDED for Build I (2026-10-22; AI-assisted: Claude Opus 5.5 via Claude Code): stall cut-off. After its last assist
// a stalled wheel used to keep its commanded duty for as long as the command lasted: the right motor fitted 2026-10-20
// sat powered and stalled for 76-83 s in all during the 2026-10-22 diagnosis runs, in stretches of up to 2.9 s at duty
// 0.71-0.96 (evidence/new-motor-bench-2026-10-20.md), while it went from slow to not turning at all; Pololu warns a
// stall can damage a motor within seconds. Now, once its ASSIST_MAX_TRIES are used, a wheel that makes fewer than
// STALL_COUNTS of forward progress in CUTOFF_MS gets 0 until its next fresh start (a stop or a reversal): about 2 s of
// stall per start at most (ramp, three assists, CUTOFF_MS). A test pattern or a controller restarts a jammed wheel every
// few seconds, so LOCKOUT_CUTOFFS cut-offs in a row (no start between them turned the wheel HEALTHY_COUNTS, one turn)
// lock that wheel at 0 until the Pico restarts. The other wheel keeps driving. Reported in wheel_ticks
// (pico_odometry.c: TK_CUTOFFS, flags bits 9-12).
#define CUTOFF_MS 500
#define LOCKOUT_CUTOFFS 3
#define HEALTHY_COUNTS ENCODER_COUNTS_PER_REV

static int32_t status = DRIVE_STATUS_STOPPED;
// volatile: also read by the deadman timer interrupt below.
static volatile uint32_t last_command_ms;

// ADDED for Xiaohui Chen's car (2026-10-17; AI-assisted: Claude Opus 5.5 via Claude Code), Build A change S3: a
// deadman timer. The 500 ms command timeout in drive_control_update() runs in the main loop, so when the loop hung
// (a supply dip under motor load, evidence/precheck-notes.md) the motors kept running. This 10 ms repeating timer runs
// in the timer interrupt (priority 0x80, above the cyw43/lwIP background work at 0xff) and drops STBY with one atomic
// SIO write when no command has arrived for DEADMAN_TIMEOUT_MS. STBY low puts the TB6612 in standby (outputs off);
// the next command's tb6612_set() raises it again. The watchdog (safety.c) covers a stalled CPU, which this cannot.
#define DEADMAN_TIMEOUT_MS (DRIVE_TIMEOUT_MS + 100)
static repeating_timer_t deadman_timer;
// Build F.2: planned end of the running assist phase (0 = none); written by the main loop, read by the timer IRQ.
static volatile uint32_t assist_deadline_ms;

static bool deadman_tick(repeating_timer_t *timer) {
    (void) timer;
    uint32_t now = to_ms_since_boot(get_absolute_time());
    uint32_t deadline = assist_deadline_ms;
    bool assist_overdue = deadline != 0 && (int32_t) (now - deadline) > ASSIST_OVERDUE_MS;
    if ((sio_hw->gpio_out & (1u << TB6612_STBY_PIN)) &&
        (now - last_command_ms > DEADMAN_TIMEOUT_MS || assist_overdue)) {
        sio_hw->gpio_clr = 1u << TB6612_STBY_PIN;
    }
    return true;   // keep repeating
}
static float target_left, target_right;      // the normal duties of the last command
static int last_sign_left, last_sign_right;  // -1, 0, +1: the direction each wheel was last driven
static uint32_t kick_left_until, kick_right_until;
static bool kick_applied;                    // outputs currently include a kick
static float ramp_left, ramp_right;          // Build E: the duties actually applied (ramping toward the targets)
static uint32_t ramp_last_ms;

// Build F: start-assist state per wheel.
enum { ASSIST_NONE, ASSIST_REVERSE, ASSIST_FORWARD };
typedef struct {
    int dir;                  // sign of the target this state belongs to (0 = idle)
    bool ramped;              // the ramp has reached the target since this start
    bool watching;
    int32_t watch_count;      // encoder count at the start of the watch window
    uint32_t watch_start_ms;
    int phase;                // ASSIST_*
    uint32_t phase_until_ms;
    int tries;
    int32_t progress_from;    // encoder count where the last assist ended (forward progress is measured from here)
    // Build I: the stall cut-off (CUTOFF_MS)
    bool cut_off;             // 0 until the next fresh start (always, once locked)
    bool locked;              // LOCKOUT_CUTOFFS in a row: 0 until the Pico restarts
    int cutoffs_in_row;
    int32_t run_progress;     // forward counts in this start
} assist_t;
static assist_t assist_left, assist_right;
static uint32_t assists_total;               // for the black box
static uint32_t cutoffs_total;               // Build I, for the black box

static int sign_of(float value) {
    return value > 0.0f ? 1 : (value < 0.0f ? -1 : 0);
}

static bool before(uint32_t now_ms, uint32_t until_ms) {
    return (int32_t) (now_ms - until_ms) < 0;
}

// Build E: one ramp step from the applied duty toward the target (see RAMP_MS_FULL).
static float ramp_toward(float applied, float target, float step) {
    if (applied != 0.0f && sign_of(target) != sign_of(applied)) {
        return 0.0f;   // stop or reverse: off at once (a reversal then ramps up from 0)
    }
    float target_mag = target < 0.0f ? -target : target;
    float applied_mag = applied < 0.0f ? -applied : applied;
    if (target_mag <= applied_mag) {
        return target; // slowing down: at once
    }
    float mag = applied_mag + step;
    if (mag > target_mag) {
        mag = target_mag;
    }
    return target < 0.0f ? -mag : mag;
}

static void advance_ramp(uint32_t now_ms) {
    uint32_t elapsed = now_ms - ramp_last_ms;
    if (elapsed > RAMP_MAX_STEP_MS) {
        elapsed = RAMP_MAX_STEP_MS;
    }
    ramp_last_ms = now_ms;
    float step = (float) elapsed / (float) RAMP_MS_FULL;
    ramp_left = ramp_toward(ramp_left, target_left, step);
    ramp_right = ramp_toward(ramp_right, target_right, step);
}

static bool ramping(void) {
    return ramp_left != target_left || ramp_right != target_right;
}

// Build F: the start-assist (see STALL_COUNTS).
static void assist_reset(assist_t *a, int dir) {
    if (a->phase != ASSIST_NONE) {
        assist_deadline_ms = 0;   // only one wheel assists at a time, so this was the running phase
    }
    a->dir = dir;
    a->ramped = false;
    a->watching = false;
    a->phase = ASSIST_NONE;
    a->tries = 0;
    a->cut_off = a->locked;   // Build I: a fresh start clears a cut-off, not a lockout
    a->run_progress = 0;
}

// One update for one wheel; returns true when its assist phase changed (the outputs need re-applying).
static bool assist_update(assist_t *a, float target, float ramp, int32_t count, bool other_busy, uint32_t now_ms) {
    int dir = sign_of(target);
    if (dir != a->dir) {
        bool was_active = a->phase != ASSIST_NONE;
        assist_reset(a, dir);   // stopped, started or reversed: a fresh start
        return was_active;
    }
    if (dir == 0) {
        return false;
    }
    if (a->cut_off) {
        return false;             // Build I: off until the next fresh start (or the restart, once locked)
    }
    if (a->phase != ASSIST_NONE) {
        if (before(now_ms, a->phase_until_ms)) {
            return false;
        }
        if (a->phase == ASSIST_REVERSE) {
            a->phase = ASSIST_FORWARD;
            a->phase_until_ms = now_ms + ASSIST_FORWARD_MS;
            assist_deadline_ms = a->phase_until_ms | 1u;   // | 1: never 0, which means "none"
        } else {
            a->phase = ASSIST_NONE;
            assist_deadline_ms = 0;
            a->watching = true;   // watch again from the end of the push
            a->watch_count = count;
            a->watch_start_ms = now_ms;
            a->progress_from = count;
        }
        return true;
    }
    if (ramp == target) {
        a->ramped = true;
    }
    if (!a->ramped) {
        return false;             // still ramping up from rest: not a stall yet
    }
    if (!a->watching) {
        a->watching = true;
        a->watch_count = count;
        a->watch_start_ms = now_ms;
        return false;
    }
    int32_t moved = (count - a->watch_count) * a->dir;   // forward progress only (dir is +1 or -1 here)
    if (moved >= STALL_COUNTS) {
        a->watch_count = count;   // turning: restart the window
        a->watch_start_ms = now_ms;
        if ((count - a->progress_from) * a->dir >= RESET_COUNTS) {
            a->tries = 0;         // really turning again since the last assist
        }
        a->run_progress += moved;                 // Build I
        if (a->run_progress >= HEALTHY_COUNTS) {
            a->cutoffs_in_row = 0;                // a full wheel turn in this start: not jammed
        }
        return false;
    }
    uint32_t stalled_ms = now_ms - a->watch_start_ms;
    if (a->tries >= ASSIST_MAX_TRIES) {
        // Build I: the assists are used up and the wheel is still stalled
        if (stalled_ms < CUTOFF_MS) {
            return false;
        }
        a->cut_off = true;
        a->watching = false;
        cutoffs_total++;
        if (++a->cutoffs_in_row >= LOCKOUT_CUTOFFS) {
            a->locked = true;
        }
        return true;
    }
    if (stalled_ms < STALL_MS || other_busy) {
        return false;
    }
    a->phase = ASSIST_REVERSE;
    a->phase_until_ms = now_ms + ASSIST_REVERSE_MS;
    assist_deadline_ms = a->phase_until_ms | 1u;
    a->tries++;
    a->watching = false;
    assists_total++;
    return true;
}

// The duty one wheel gets: 0 for a zero target (a stop always wins) or a cut-off wheel, an assist pulse, a kick, or
// the ramp.
static float wheel_output(const assist_t *a, float target, float ramp, bool kick) {
    if (target == 0.0f) {
        return 0.0f;
    }
    if (a->locked || (a->cut_off && sign_of(target) == a->dir)) {
        return 0.0f;              // Build I: stall cut-off
    }
    if (sign_of(target) != a->dir) {
        return ramp;              // a new direction: the old wheel's assist no longer applies
    }
    if (a->phase == ASSIST_REVERSE) {
        return -(float) a->dir * ASSIST_DUTY;
    }
    if (a->phase == ASSIST_FORWARD) {
        float push = target < 0.0f ? -target : target;   // Build F.2: never weaker than the command
        if (push < ASSIST_DUTY) {
            push = ASSIST_DUTY;
        }
        return (float) a->dir * push;
    }
    return kick ? sign_of(target) * KICK_DUTY : ramp;
}

// Drive the outputs from the ramped duties, with any kick still running.
static void apply_outputs(uint32_t now_ms) {
    bool kick_l = target_left != 0.0f && before(now_ms, kick_left_until);
    bool kick_r = target_right != 0.0f && before(now_ms, kick_right_until);
    float left_duty = wheel_output(&assist_left, target_left, ramp_left, kick_l);      // Build F
    float right_duty = wheel_output(&assist_right, target_right, ramp_right, kick_r);
    kick_applied = kick_l || kick_r;
    // CHANGED for Xiaohui Chen's car (2026-10-16; AI-assisted: Claude Opus 5.5 via Claude Code). The instructor's
    // line is tb6612_set(left_duty, right_duty). On this car the front is the camera / caster end, and in that frame
    // driver channel A drives the RIGHT wheel, so the instructor's "forward" drove the car drive-wheels first. Each
    // side's speed goes to the other channel with its sign flipped: the remap of the Module 6 drive firmware
    // (assignments/assignment6/module-6-gazebo-sim/sim-to-real/pico2w_led/drive_control.c), verified there with the IMU.
    tb6612_set(-right_duty, -left_duty);
}

static void forget_directions(void) {
    target_left = target_right = 0.0f;
    ramp_left = ramp_right = 0.0f;
    assist_reset(&assist_left, 0);
    assist_reset(&assist_right, 0);
    last_sign_left = last_sign_right = 0;
    kick_applied = false;
}

static float clamp(float value, float limit) {
    if (value > limit) {
        return limit;
    }
    if (value < -limit) {
        return -limit;
    }
    return value;
}

// ADDED for Build K (2026-10-25; AI-assisted: Claude Opus 5.5 via Claude Code): the open-loop map's two constants can
// be changed while the car runs (drive_control_set_map, from pico_fusion.c's /pico/imu/std handler), so the map can be
// re-measured for the motors fitted on 2026-10-22/23 without a reflash per try. On 2026-10-24 (bench log m32c) the
// slowest pivot this map allows, duty ~0.51, turned the car at 141-148 deg/s, about 6x the command, so move_test.py's
// turns overshoot. The defaults are Build J2's MIN_DUTY and MAX_WHEEL_SPEED_MPS; a live value lasts until restart.
#define MAP_MIN_DUTY_LOW 0.15f        // accepted ranges (outside them a request is ignored)
#define MAP_MIN_DUTY_HIGH 0.60f
#define MAP_MAX_SPEED_LOW 0.15f
#define MAP_MAX_SPEED_HIGH 0.60f
static float map_min_duty = MIN_DUTY;
static float map_max_wheel_speed = MAX_WHEEL_SPEED_MPS;

bool drive_control_set_map(float min_duty, float max_wheel_speed_mps) {
    bool ok = true;
    if (min_duty > 0.0f) {
        if (min_duty >= MAP_MIN_DUTY_LOW && min_duty <= MAP_MIN_DUTY_HIGH) {
            map_min_duty = min_duty;
        } else {
            ok = false;
        }
    }
    if (max_wheel_speed_mps > 0.0f) {
        if (max_wheel_speed_mps >= MAP_MAX_SPEED_LOW && max_wheel_speed_mps <= MAP_MAX_SPEED_HIGH) {
            map_max_wheel_speed = max_wheel_speed_mps;
        } else {
            ok = false;
        }
    }
    return ok;
}

void drive_control_get_map(float *min_duty, float *max_wheel_speed_mps) {
    *min_duty = map_min_duty;
    *max_wheel_speed_mps = map_max_wheel_speed;
}

// Convert a wheel speed in m/s to a motor command from -1.0 to 1.0.
// CHANGED for Build K: map_max_wheel_speed and map_min_duty instead of the two constants (same defaults).
static float wheel_duty(float wheel_speed) {
    float fraction = clamp(wheel_speed / map_max_wheel_speed, 1.0f);
    if (fraction > -0.01f && fraction < 0.01f) {
        return 0.0f;
    }
    float magnitude = fraction < 0.0f ? -fraction : fraction;
    float duty = map_min_duty + (1.0f - map_min_duty) * magnitude;
    return fraction < 0.0f ? -duty : duty;
}

void drive_control_init(void) {
    tb6612_stop();
    status = DRIVE_STATUS_STOPPED;
    last_command_ms = 0;
    forget_directions();
    add_repeating_timer_ms(-10, deadman_tick, NULL, &deadman_timer);   // -10: every 10 ms from start to start
}

int32_t drive_control_command(float linear, float angular, uint32_t now_ms) {
    linear = clamp(linear, MAX_LINEAR_MPS);
    angular = clamp(angular, MAX_ANGULAR_RPS);
    // ADDED for Build G (2026-10-20; AI-assisted: Claude Opus 5.5 via Claude Code; review finding G-BLK-1): a command
    // that arrives after the timeout window first takes the overdue timeout stop. Otherwise, when the main loop was
    // stalled (a slow Wi-Fi chip call) and drive_control_update had not yet run, the deadman had dropped STBY but the
    // ramps still held the old duty, and this command re-energised both wheels at that duty in one step, without the
    // soft start (Build E) that keeps the battery from collapsing. Now the wheels ramp up from 0 as after any stop.
    if (status == DRIVE_STATUS_DRIVING && now_ms - last_command_ms > DRIVE_TIMEOUT_MS) {
        tb6612_stop();
        forget_directions();
        status = DRIVE_STATUS_TIMEOUT_STOP;
    }
    last_command_ms = now_ms;

    // Differential drive: the right wheel goes faster for a left turn.
    float left = linear - angular * WHEEL_SEPARATION_M / 2.0f;
    float right = linear + angular * WHEEL_SEPARATION_M / 2.0f;
    float left_duty = wheel_duty(left);
    float right_duty = wheel_duty(right);

    // A wheel that starts from rest or reverses gets a kick (KICK_MS).
    int sl = sign_of(left_duty), sr = sign_of(right_duty);
    if (sl != 0 && sl != last_sign_left) {
        kick_left_until = now_ms + KICK_MS;
    }
    if (sr != 0 && sr != last_sign_right) {
        kick_right_until = now_ms + KICK_MS;
    }
    last_sign_left = sl;
    last_sign_right = sr;
    // Build F: a stop, start or reversal begins a fresh start-assist watch at once (a zero command between two
    // forward commands must not leave the old "ramped" / tries state behind).
    if (sl != assist_left.dir) {
        assist_reset(&assist_left, sl);
    }
    if (sr != assist_right.dir) {
        assist_reset(&assist_right, sr);
    }
    target_left = left_duty;
    target_right = right_duty;
    advance_ramp(now_ms);
    apply_outputs(now_ms);
    status = (left_duty == 0.0f && right_duty == 0.0f) ? DRIVE_STATUS_STOPPED
                                                        : DRIVE_STATUS_DRIVING;
    return status;
}

int32_t drive_control_update(uint32_t now_ms) {
    if (status == DRIVE_STATUS_DRIVING &&
        now_ms - last_command_ms > DRIVE_TIMEOUT_MS) {
        tb6612_stop();
        forget_directions();   // the next start kicks again
        status = DRIVE_STATUS_TIMEOUT_STOP;
    } else if (status == DRIVE_STATUS_DRIVING) {
        // Build F: stall watch on both wheels (encoder counts, forward positive per wheel).
        int32_t count_left = 0, count_right = 0;
        encoders_read(&count_left, &count_right);
        bool changed = assist_update(&assist_left, target_left, ramp_left, count_left,
                                     assist_right.phase != ASSIST_NONE, now_ms);
        changed |= assist_update(&assist_right, target_right, ramp_right, count_right,
                                 assist_left.phase != ASSIST_NONE, now_ms);
        if (kick_applied || ramping() || changed) {
            advance_ramp(now_ms);  // Build E: the next soft-start step (the main loop calls this every ~12 ms)
            apply_outputs(now_ms); // also drops a finished kick to the normal duty
        }
    }
    return status;
}

// ADDED for Build D (2026-10-18; AI-assisted: Claude Opus 5.5 via Claude Code).
void drive_control_duties(float *left, float *right) {
    *left = wheel_output(&assist_left, target_left, ramp_left, false);     // Build E/F: what the wheel gets now
    *right = wheel_output(&assist_right, target_right, ramp_right, false);
}

// ADDED for Build F (2026-10-19; AI-assisted: Claude Opus 5.5 via Claude Code).
uint32_t drive_control_assists(void) {
    return assists_total;
}

bool drive_control_assisting(void) {
    return assist_left.phase != ASSIST_NONE || assist_right.phase != ASSIST_NONE;
}

// ADDED for Build I (2026-10-22; AI-assisted: Claude Opus 5.5 via Claude Code).
uint32_t drive_control_cutoffs(void) {
    return cutoffs_total;
}

uint32_t drive_control_cut_off_wheels(void) {
    return (assist_left.cut_off ? 1u : 0u) | (assist_right.cut_off ? 2u : 0u) |
           (assist_left.locked ? 4u : 0u) | (assist_right.locked ? 8u : 0u);
}

void drive_control_stop(void) {
    tb6612_stop();
    forget_directions();
    status = DRIVE_STATUS_STOPPED;
}
