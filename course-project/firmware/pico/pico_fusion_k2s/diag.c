// ADDED for Xiaohui Chen's car (2026-10-18; AI-assisted: Claude Opus 5.5 via Claude Code): Build D diagnostics
// (diag.h). SDK facts checked in pico-sdk 2.3.1: boards/pico2_w.h (PICO_VSYS_PIN 29, CYW43_USES_VSYS_PIN 1),
// pico_cyw43_driver/cyw43_bus_pio_spi.c (start_spi_comms) and hardware_regs platform_defs.h (ADC_BASE_PIN 26).
#include "diag.h"

#include <stdbool.h>

#include "hardware/adc.h"
#include "pico/cyw43_arch.h"

typedef struct {
    int32_t vsys_min, vsys_max;
    bool have_vsys;
    uint32_t step_max[DIAG_STEPS];
} window_t;

static window_t windows[DIAG_WINS];
static int32_t last_vsys_mv;

void diag_init(void) {
    adc_init();
    for (int w = 0; w < DIAG_WINS; w++) {
        diag_reset(w);
    }
}

// On the Pico 2 W, GPIO29 carries both the VSYS/3 divider and the Wi-Fi chip's SPI clock, so the read holds the cyw43
// lock (pico2_w.h: wrap the use of the VSYS GPIO in cyw43_thread_enter / cyw43_thread_exit). The driver hands the pin
// back to its PIO at the start of every SPI transfer (start_spi_comms). About 20 us per call.
static int32_t read_vsys_mv(void) {
    cyw43_thread_enter();
    adc_gpio_init(PICO_VSYS_PIN);
    adc_select_input(PICO_VSYS_PIN - ADC_BASE_PIN);
    (void) adc_read();   // the first conversions after switching the pin read low (pico-examples read_vsys)
    (void) adc_read();
    uint32_t sum = 0;
    for (int i = 0; i < 8; i++) {
        sum += adc_read();
    }
    cyw43_thread_exit();
    // 3:1 divider, 3.3 V reference, 12 bits; 8 samples
    return (int32_t) ((sum * 3u * 3300u) / (8u * 4096u));
}

void diag_sample_vsys(void) {
    int32_t mv = read_vsys_mv();
    last_vsys_mv = mv;
    for (int w = 0; w < DIAG_WINS; w++) {
        window_t *win = &windows[w];
        if (!win->have_vsys || mv < win->vsys_min) {
            win->vsys_min = mv;
        }
        if (!win->have_vsys || mv > win->vsys_max) {
            win->vsys_max = mv;
        }
        win->have_vsys = true;
    }
}

void diag_step(int step, uint32_t us) {
    for (int w = 0; w < DIAG_WINS; w++) {
        if (us > windows[w].step_max[step]) {
            windows[w].step_max[step] = us;
        }
    }
}

int32_t diag_vsys_min_mv(int win) {
    return windows[win].have_vsys ? windows[win].vsys_min : last_vsys_mv;
}

int32_t diag_vsys_max_mv(int win) {
    return windows[win].have_vsys ? windows[win].vsys_max : last_vsys_mv;
}

uint32_t diag_step_max_us(int win, int step) {
    return windows[win].step_max[step];
}

void diag_reset(int win) {
    windows[win].have_vsys = false;
    for (int s = 0; s < DIAG_STEPS; s++) {
        windows[win].step_max[s] = 0;
    }
}
