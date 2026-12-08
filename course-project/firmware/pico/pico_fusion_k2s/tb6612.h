#ifndef TB6612_H
#define TB6612_H

// ADDED for Xiaohui Chen's car (2026-10-17; AI-assisted: Claude Opus 5.5 via Claude Code): shared with the safety code
// (safety.c, drive_control.c), which drops STBY with one atomic SIO write to switch both motors off.
#define TB6612_STBY_PIN 5

void tb6612_init(void);
void tb6612_stop(void);

// Set each wheel's speed from -1.0 (full reverse) to 1.0 (full forward).
// 0.0 stops that wheel.
void tb6612_set(float left, float right);

#endif
