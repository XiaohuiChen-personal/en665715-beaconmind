# == DO NOT EDIT THE FOLLOWING LINES for the Raspberry Pi Pico VS Code Extension to work ==
if(WIN32)
    set(USERHOME $ENV{USERPROFILE})
else()
    set(USERHOME $ENV{HOME})
endif()
set(sdkVersion 2.3.1)
set(toolchainVersion 15_2_Rel1)
set(picotoolVersion 2.3.1)
set(picoVscode ${USERHOME}/.pico-sdk/cmake/pico-vscode.cmake)
if (EXISTS ${picoVscode})
    include(${picoVscode})
endif()
# ====================================================================================
cmake_minimum_required(VERSION 3.13)

set(CMAKE_C_STANDARD 11)
set(CMAKE_CXX_STANDARD 17)
set(CMAKE_EXPORT_COMPILE_COMMANDS ON)

set(PICO_BOARD pico2_w CACHE STRING "Board type")

include(pico_sdk_import.cmake)

project(pico_fusion C CXX ASM)
# CHANGED for Build K (2026-10-25; AI-assisted: Claude Opus 5.5 via Claude Code): the car's Build J2 CMakeLists
# (assignments/assignment7/.../pico_odometry) with the instructor's Module 8 renames (project, program and main file
# pico_fusion, sensor-fusion-source-files.html). Everything else, the Build J hook lines included, is J2's.

pico_sdk_init()

add_executable(pico_fusion
  bno055.c
  diag.c
  drive_control.c
  encoders.c
  microros_time.c
  pico_fusion.c
  picow_udp_transport.c
  safety.c
  tb6612.c
  wifi_events.c
  wifi_link.c
  wifi_roam.c
)

# ADDED for Build J (2026-10-24; AI-assisted: Claude Opus 5.5 via Claude Code): the cyw43 driver's prints go to
# car_cyw43_printf (wifi_events.c), which reads its async-event dumps (reference/hardware/wifi-roaming-design-
# 2026-10-23.md, 4.2). The driver's .c files are compiled in this target (pico_cyw43_driver INTERFACE sources), so the
# definition reaches them; C only, because this target also builds .S files, which a C prototype would break.
target_compile_definitions(pico_fusion PRIVATE $<$<COMPILE_LANGUAGE:C>:CYW43_PRINTF=car_cyw43_printf>)
target_compile_options(pico_fusion PRIVATE "$<$<COMPILE_LANGUAGE:C>:SHELL:-include ${CMAKE_CURRENT_LIST_DIR}/cyw43_hook.h>")
# Build J1 (1, default) or J0 (0): wifi_link.h WIFI_SESSION_TOLERANCE.
set(WIFI_SESSION_TOLERANCE 1 CACHE STRING "Build J1 session tolerance (1) or Build J0 observe-only (0)")
if(NOT WIFI_SESSION_TOLERANCE MATCHES "^[01]$")
  message(FATAL_ERROR "WIFI_SESSION_TOLERANCE must be 0 (Build J0) or 1 (Build J1), not '${WIFI_SESSION_TOLERANCE}'")
endif()
target_compile_definitions(pico_fusion PRIVATE WIFI_SESSION_TOLERANCE=${WIFI_SESSION_TOLERANCE})
# Build J2 (2026-10-24): roaming mode 1 (wifi_link.h WIFI_ROAM_MODE; needs WIFI_SESSION_TOLERANCE 1).
set(WIFI_ROAM_MODE 0 CACHE STRING "Build J2 roaming (1) or the home pin settings (0)")
if(NOT WIFI_ROAM_MODE MATCHES "^[01]$")
  message(FATAL_ERROR "WIFI_ROAM_MODE must be 0 or 1, not '${WIFI_ROAM_MODE}'")
endif()
if(WIFI_ROAM_MODE EQUAL 1 AND NOT WIFI_SESSION_TOLERANCE EQUAL 1)
  message(FATAL_ERROR "WIFI_ROAM_MODE 1 (Build J2) needs WIFI_SESSION_TOLERANCE 1")
endif()
target_compile_definitions(pico_fusion PRIVATE WIFI_ROAM_MODE=${WIFI_ROAM_MODE})

# Added: import the Cortex-M33 micro-ROS archive and headers.
add_library(micro_ros STATIC IMPORTED)
set_target_properties(micro_ros PROPERTIES
  IMPORTED_LOCATION
    "${CMAKE_CURRENT_LIST_DIR}/libmicroros/libmicroros.a"
  INTERFACE_INCLUDE_DIRECTORIES
    "${CMAKE_CURRENT_LIST_DIR}/libmicroros/include"
)

pico_set_program_name(pico_fusion "pico_fusion")
if(WIFI_ROAM_MODE EQUAL 1)
  pico_set_program_version(pico_fusion "K2")   # Build K (Module 8 on J2): the variant (picotool info)
else()
  pico_set_program_version(pico_fusion "K${WIFI_SESSION_TOLERANCE}")
endif()

pico_enable_stdio_uart(pico_fusion 0)
pico_enable_stdio_usb(pico_fusion 1)

target_include_directories(pico_fusion PRIVATE
  ${CMAKE_CURRENT_LIST_DIR}
)

# Updated: one link block contains the Pico SDK, Wi-Fi, and micro-ROS.
target_link_libraries(pico_fusion
  pico_stdlib
  pico_cyw43_arch_lwip_threadsafe_background
  hardware_adc
  hardware_gpio
  hardware_i2c
  hardware_pwm
  hardware_watchdog
  pico_bootrom
  pico_unique_id
  micro_ros
)
# hardware_watchdog / pico_bootrom / safety.c ADDED 2026-10-17 (Build A safety; AI-assisted: Claude Opus 5.5 via Claude Code)
# hardware_adc / diag.c ADDED 2026-10-18 (Build D diagnostics; AI-assisted: Claude Opus 5.5 via Claude Code)
# wifi_link.c / pico_unique_id ADDED 2026-10-20 (Build G Wi-Fi and session supervision; AI-assisted: Claude Opus 5.5 via Claude Code)

pico_add_extra_outputs(pico_fusion)
