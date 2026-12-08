#pragma once

// ADDED for Build J (2026-10-24; AI-assisted: Claude Opus 5.5 via Claude Code): force-included into every C file of
// this target (CMakeLists.txt, C only: the target also builds .S files, which a C prototype would break). The cyw43
// driver's sources are compiled in this target with CYW43_PRINTF=car_cyw43_printf, so its prints, including the
// async-event dumps it makes with CYW43_TRACE_ASYNC_EV, reach wifi_events.c (reference/hardware/
// wifi-roaming-design-2026-10-23.md, section 4.2). The prototype keeps implicit declarations (and their warnings) away.
#ifndef __ASSEMBLER__
int car_cyw43_printf(const char *fmt, ...) __attribute__((format(printf, 1, 2)));
#endif
