// ADDED for Xiaohui Chen's car (2026-10-17; AI-assisted: Claude Opus 5.5 via Claude Code): Build A safety and
// diagnostics, from a researched and reviewed plan (watchdog = S1, fault and exit handlers = S2, boot report = D1).
// Register facts checked against pico-sdk 2.3.1 (hardware_watchdog watchdog.c/.h, regs/powman.h, regs/watchdog.h,
// boot/bootrom_constants.h, pico_crt0 crt0.S, pico_clib_interface newlib_interface.c) and the RP2350 datasheet.
#include "safety.h"

#include "hardware/structs/powman.h"
#include "hardware/structs/sio.h"
#include "hardware/structs/watchdog.h"
#include "hardware/watchdog.h"
#include "pico/bootrom.h"

#include "tb6612.h"

// The watchdog resets the chip if the main loop stops feeding it for WATCHDOG_RUN_MS (safety.h). Two blocking 1 s cyw43
// sends in one pass would already mean a dead link, so 2 s is the shortest safe value; the SDK default PSM selection
// makes the reset include PADS / IO_BANK0 / PWM, so STBY returns to its pulled-down reset state (motors off) and the
// next cyw43_arch_init() power-cycles the radio. Build G uses WATCHDOG_CONNECT_MS while (re)connecting; Build G.1 uses
// WATCHDOG_PARKED_MS while parked (a fault then reboots within that time; the motors go off at once either way).

// Breadcrumb in watchdog scratch[0]: survives a watchdog reboot, cleared by power-on / brown-out resets.
// (The SDK and bootrom use scratch[4..7].) High half = magic, bit 15 = fault, bit 14 = exit, low 6 bits = phase.
// Build D (2026-10-18): a HardFault also leaves its stacked PC, stacked LR and the CFSR in scratch[1..3].
#define CRUMB_MAGIC 0xB0C70000u
#define CRUMB_FAULT 0x00008000u
#define CRUMB_EXIT 0x00004000u
#define CRUMB_PHASE_MASK 0x3Fu

static int boot_kind = BOOT_OTHER;
static int32_t boot_report = 1000 + 100 * BOOT_OTHER;
// Build D: the raw reset registers read at boot, and the previous HardFault's PC / LR / CFSR (0 when none).
static uint32_t boot_chip_reset, boot_watchdog_reason;
static uint32_t boot_fault[3];
// ADDED for Build G (2026-10-20; AI-assisted: Claude Opus 5.5 via Claude Code): the previous boot's report, in RAM that
// crt0 does not clear (.uninitialized_data), checked by a magic word and a complement, so after a power-up (random RAM)
// it reads as 0. A failed Wi-Fi join that rebooted used to overwrite the earlier reset's cause (2026-10-20, boot 1603).
#define HISTORY_MAGIC 0x48495354u
static uint32_t __uninitialized_ram(boot_history)[3];   // magic, this boot's report, its complement
static int32_t prev_boot_report;

int safety_boot(void) {
    uint32_t prev = watchdog_hw->scratch[0];
    uint32_t chip = powman_hw->chip_reset;
    bool valid = (prev & 0xFFFF0000u) == CRUMB_MAGIC;
    bool fault = valid && (prev & CRUMB_FAULT);
    bool exited = valid && (prev & CRUMB_EXIT);
    int boot_type = rom_get_last_boot_type();
    boot_chip_reset = chip;
    boot_watchdog_reason = watchdog_hw->reason;
    if (fault) {
        for (int i = 0; i < 3; i++) {
            boot_fault[i] = watchdog_hw->scratch[1 + i];
        }
    }
    for (int i = 0; i < 3; i++) {
        watchdog_hw->scratch[1 + i] = 0;
    }

    if (watchdog_enable_caused_reboot()) {          // the armed watchdog expired (scratch[4] still holds its marker)
        boot_kind = fault ? BOOT_FAULT : exited ? BOOT_EXIT : BOOT_HANG;
    } else if (watchdog_caused_reboot()) {          // a software watchdog reboot on a normal boot path
        boot_kind = exited ? BOOT_EXIT : fault ? BOOT_FAULT : BOOT_REBOOT;
    } else if (boot_type == BOOT_TYPE_FLASH_UPDATE || boot_type == BOOT_TYPE_BOOTSEL) {
        boot_kind = BOOT_FLASHED;
    } else if (chip & POWMAN_CHIP_RESET_HAD_BOR_BITS) {
        boot_kind = BOOT_BROWNOUT;
    } else if (chip & POWMAN_CHIP_RESET_HAD_POR_BITS) {
        boot_kind = BOOT_POWER_ON;
    } else if (chip & POWMAN_CHIP_RESET_HAD_RUN_LOW_BITS) {
        boot_kind = BOOT_RUN_PIN;
    } else {
        boot_kind = BOOT_OTHER;
    }
    boot_report = 1000 + 100 * boot_kind + (valid ? (int32_t) (prev & CRUMB_PHASE_MASK) : 0);
    // Build G: remember the previous boot's report, then store this one for the next boot.
    prev_boot_report = (boot_history[0] == HISTORY_MAGIC && boot_history[2] == ~boot_history[1])
                           ? (int32_t) boot_history[1] : 0;
    boot_history[1] = (uint32_t) boot_report;
    boot_history[2] = ~(uint32_t) boot_report;
    boot_history[0] = HISTORY_MAGIC;
    safety_phase(PH_BOOT);
    return boot_kind;
}

int32_t safety_boot_report(void) {
    return boot_report;
}

int32_t safety_prev_boot_report(void) {
    return prev_boot_report;
}

void safety_boot_details(uint32_t *chip_reset, uint32_t *watchdog_reason, uint32_t fault[3]) {
    *chip_reset = boot_chip_reset;
    *watchdog_reason = boot_watchdog_reason;
    for (int i = 0; i < 3; i++) {
        fault[i] = boot_fault[i];
    }
}

bool safety_boot_was_abnormal(void) {
    return !(boot_kind == BOOT_POWER_ON || boot_kind == BOOT_FLASHED);
}

void safety_phase(uint32_t phase) {
    watchdog_hw->scratch[0] = CRUMB_MAGIC | (phase & CRUMB_PHASE_MASK);
}

static uint32_t armed_timeout_ms;   // Build J: the timeout last armed (safety_watchdog_timeout_ms)

void safety_watchdog_arm(uint32_t timeout_ms) {
    armed_timeout_ms = timeout_ms;
    watchdog_enable(timeout_ms, false);
}

uint32_t safety_watchdog_timeout_ms(void) {
    return armed_timeout_ms;
}

void safety_watchdog_feed(void) {
    watchdog_update();
}

// Mark the crumb and switch both motors off with one atomic SIO write (STBY low = TB6612 standby). RAM-resident and
// register-only, so it works even when flash reads are failing.
static void __not_in_flash_func(motors_off_and_mark)(uint32_t flag) {
    sio_hw->gpio_clr = 1u << TB6612_STBY_PIN;
    uint32_t c = watchdog_hw->scratch[0];
    if ((c & 0xFFFF0000u) != CRUMB_MAGIC) {
        c = CRUMB_MAGIC;
    }
    watchdog_hw->scratch[0] = c | flag;
}

// Overrides the SDK's weak HardFault handler (crt0.S: a breakpoint that stops the CPU with the PWM still running).
// Motors off at once; then wait: the armed watchdog reboots the chip within WATCHDOG_RUN_MS (a fault before the
// watchdog is armed, during setup, stays parked with the motors off). Nothing here touches flash.
// CHANGED for Build D (2026-10-18; AI-assisted: Claude Opus 5.5 via Claude Code): a naked entry passes the exception
// frame (on the stack that was in use: EXC_RETURN bit 2 picks MSP or PSP) to hardfault_record, which switches the
// motors off FIRST and only then reads the frame (a fault from a broken stack can fault again here; the motors are
// already off and the watchdog still resets the chip). Frame words: r0 r1 r2 r3 r12 lr pc xpsr, so pc = frame[6].
// The PC is the faulting instruction (map it to a function with arm-none-eabi-addr2line on build/pico_odometry.elf).
// CFSR (0xE000ED28) says what kind of fault: bus, memory-management or usage, and why.
void __attribute__((used, noreturn)) __not_in_flash_func(hardfault_record)(const uint32_t *frame) {
    motors_off_and_mark(CRUMB_FAULT);
    watchdog_hw->scratch[1] = frame[6];
    watchdog_hw->scratch[2] = frame[5];
    watchdog_hw->scratch[3] = *(volatile uint32_t *) 0xE000ED28u;
    for (;;) {
    }
}

void __attribute__((naked)) __not_in_flash_func(isr_hardfault)(void) {
    __asm volatile(
        "mrs r0, msp\n"
        "tst lr, #4\n"
        "beq 1f\n"
        "mrs r0, psp\n"
        "1: b hardfault_record\n");
}

// Overrides the SDK's weak _exit (newlib_interface.c: a breakpoint loop), reached when main() returns (Wi-Fi or
// micro-ROS setup failure) or on panic(): motors off, then a clean reboot, so a failed Wi-Fi join retries by itself.
// (Build G retries joins in the main loop and returns from main() only after WIFI_REBOOT_AFTER_MS without a link.)
void __attribute__((noreturn)) _exit(int status) {
    (void) status;
    motors_off_and_mark(CRUMB_EXIT);
    watchdog_reboot(0, 0, 100);
    for (;;) {
    }
}
