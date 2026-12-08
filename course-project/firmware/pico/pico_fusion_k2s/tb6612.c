#include "tb6612.h"

#include <stdbool.h>
#include <stddef.h>

#include "hardware/gpio.h"
#include "hardware/pwm.h"

#define MOTOR_PWMA_PIN 2
#define MOTOR_AIN1_PIN 4
#define MOTOR_AIN2_PIN 3
#define MOTOR_PWMB_PIN 12
#define MOTOR_BIN1_PIN 10
#define MOTOR_BIN2_PIN 11
#define MOTOR_STBY_PIN TB6612_STBY_PIN

#define MOTOR_PWM_TOP 999

void tb6612_init(void) {
    const uint pins[] = {
        MOTOR_AIN1_PIN,
        MOTOR_AIN2_PIN,
        MOTOR_BIN1_PIN,
        MOTOR_BIN2_PIN,
        MOTOR_STBY_PIN,
    };
    for (size_t i = 0; i < sizeof(pins) / sizeof(pins[0]); i++) {
        gpio_init(pins[i]);
        gpio_set_dir(pins[i], GPIO_OUT);
        gpio_put(pins[i], false);
    }

    gpio_set_function(MOTOR_PWMA_PIN, GPIO_FUNC_PWM);
    gpio_set_function(MOTOR_PWMB_PIN, GPIO_FUNC_PWM);

    pwm_config config = pwm_get_default_config();
    // Instructor's divider kept: 150 MHz / (125 x 1000) = 1.2 kHz PWM. TRIED and reverted for Xiaohui Chen's car
    // (2026-10-17; AI-assisted: Claude Opus 5.5 via Claude Code): divider 7.5 (20 kHz) to cut the Wi-Fi losses seen
    // during pivots. It did cut them, but with the smooth 20 kHz current one wheel stayed stuck in pivots; and the
    // pack itself sagged under motor load (5.46 V at rest -> 3.74 V with both motors driven, below the ~4.6 V the
    // AMS1117 feeding the Pico needs), the likely common cause (evidence/precheck-notes.md). The final runs use the
    // instructor's 1.2 kHz, the setting the before-calibration runs used, on fresh cells.
    pwm_config_set_clkdiv(&config, 125.0f);
    pwm_config_set_wrap(&config, MOTOR_PWM_TOP);
    // CHANGED for Xiaohui Chen's car (2026-10-17; AI-assisted: Claude Opus 5.5 via Claude Code), Build A change R1:
    // the instructor's code starts both slices at count 0, so the two motors' on-pulses start together and their
    // currents stack on the AA pack. Here slice B starts half a period later and both are enabled in one write, so
    // the slices run in lockstep (RP2350 datasheet 12.5) with the pulses offset by half a period. Same 1.2 kHz, same
    // duties, so the drive is unchanged; only the pack's peak current drops while the pulses overlap less (no
    // overlap at all while both duties are <= 0.5).
    uint slice_a = pwm_gpio_to_slice_num(MOTOR_PWMA_PIN);   // GPIO2  = slice 1, channel A
    uint slice_b = pwm_gpio_to_slice_num(MOTOR_PWMB_PIN);   // GPIO12 = slice 6, channel A
    pwm_init(slice_a, &config, false);                      // pwm_init resets each counter to 0
    pwm_init(slice_b, &config, false);
    pwm_set_gpio_level(MOTOR_PWMA_PIN, 0);
    pwm_set_gpio_level(MOTOR_PWMB_PIN, 0);
    pwm_set_counter(slice_b, (MOTOR_PWM_TOP + 1) / 2);
    // pwm_set_mask_enabled writes the whole EN register; nothing else in this firmware uses PWM (cyw43 uses PIO).
    pwm_set_mask_enabled(pwm_hw->en | (1u << slice_a) | (1u << slice_b));
}

void tb6612_stop(void) {
    pwm_set_gpio_level(MOTOR_PWMA_PIN, 0);
    pwm_set_gpio_level(MOTOR_PWMB_PIN, 0);
    gpio_put(MOTOR_STBY_PIN, false);
}

static uint16_t pwm_level(float speed) {
    float magnitude = speed < 0.0f ? -speed : speed;
    if (magnitude > 1.0f) {
        magnitude = 1.0f;
    }
    return (uint16_t) (magnitude * MOTOR_PWM_TOP + 0.5f);
}

void tb6612_set(float left, float right) {
    if (left == 0.0f && right == 0.0f) {
        tb6612_stop();
        return;
    }

    // The motors are mirror-mounted, so the left motor (A) is reversed to make
    // both wheels roll the same way when wired M+ to AO1/BO1 and M- to AO2/BO2.
    bool left_forward = left >= 0.0f;
    bool right_forward = right >= 0.0f;
    gpio_put(MOTOR_AIN1_PIN, !left_forward);
    gpio_put(MOTOR_AIN2_PIN, left_forward);
    gpio_put(MOTOR_BIN1_PIN, right_forward);
    gpio_put(MOTOR_BIN2_PIN, !right_forward);
    pwm_set_gpio_level(MOTOR_PWMA_PIN, pwm_level(left));
    pwm_set_gpio_level(MOTOR_PWMB_PIN, pwm_level(right));
    gpio_put(MOTOR_STBY_PIN, true);
}
