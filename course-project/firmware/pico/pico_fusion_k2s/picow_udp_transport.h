#pragma once

#include <stdbool.h>
#include <stddef.h>
#include <stdint.h>

#include "lwip/ip_addr.h"
#include "lwip/udp.h"
#include "uxr/client/profile/transport/custom/custom_transport.h"

#define PICOW_UDP_RECEIVE_QUEUE_DEPTH 4
// Build G (2026-10-20): the Pico's own UDP port for the micro-ROS transport (picow_udp_transport_open)
#define PICOW_UDP_LOCAL_PORT 8889

typedef struct {
    const char *agent_ip;
    uint16_t agent_port;
    struct udp_pcb *pcb;
    ip_addr_t agent_address;
    uint8_t receive_buffers[PICOW_UDP_RECEIVE_QUEUE_DEPTH]
                           [UXR_CONFIG_CUSTOM_TRANSPORT_MTU];
    size_t receive_lengths[PICOW_UDP_RECEIVE_QUEUE_DEPTH];
    size_t receive_head;
    size_t receive_tail;
    size_t receive_count;
} picow_udp_transport_context_t;

bool picow_udp_transport_open(struct uxrCustomTransport *transport);
bool picow_udp_transport_close(struct uxrCustomTransport *transport);
size_t picow_udp_transport_write(
    struct uxrCustomTransport *transport,
    const uint8_t *buffer,
    size_t length,
    uint8_t *error_code);
size_t picow_udp_transport_read(
    struct uxrCustomTransport *transport,
    uint8_t *buffer,
    size_t length,
    int timeout,
    uint8_t *error_code);

// ADDED for Build J (2026-10-24; AI-assisted: Claude Opus 5.5 via Claude Code): proof of life and link statistics from
// the transport itself (reference/hardware/wifi-roaming-design-2026-10-23.md, sections 4.2-4.3). The pcb is connected
// to the agent, so every datagram it receives comes from the agent's address and port. Every datagram is proof that
// the agent still has this session, except an INFO reply (a pong) whose implementation status is 0: the agent sends that
// to a client it does not know (Micro-XRCE-DDS-Agent Processor.cpp, process_get_info_packet; review J-TAP-1/2). Those
// are counted apart and never stamp the proof of life. Stamped in the receive callback, before the queue-full test.
uint32_t picow_udp_last_rx_ms(void);          // when the last proof-of-life datagram arrived (0 = none yet)
uint32_t picow_udp_rx_count(void);            // agent datagrams since boot (all kinds)
uint32_t picow_udp_rx_drops(void);            // datagrams dropped because the receive queue was full
uint32_t picow_udp_tx_errors(void);           // udp_send failures
uint32_t picow_udp_silence_max_take(void);    // longest completed silence (ms) since the previous call, then reset
uint32_t picow_udp_info_count(void);          // INFO replies (pongs) received since boot
int32_t picow_udp_last_info_status(void);     // the last one's implementation status: 1 known session, 0 unknown client
// Review J1-1: true once (then cleared) after a proof-of-life datagram ended a silence of LONG_GAP_MS or more. The main
// loop's polled silence test can miss a gap that ends inside a blocking call; this latch cannot.
#define PICOW_UDP_LONG_GAP_MS 3000
bool picow_udp_take_long_gap(void);
// Review J1-2: true once (then cleared) after a datagram ended a silence of 1.5 s or more, if that was at most max_age_ms
// ago (verify NEW-4: an old gap must not quarantine a fresh command stream); the command quarantine starts when the first
// command after it is processed (pico_odometry.c), not when the datagram arrived.
bool picow_udp_take_quarantine_start(uint32_t now_ms, uint32_t max_age_ms);
size_t picow_udp_queue_count(void);           // datagrams waiting in the receive queue
// Clears both latches (a new session starts without an old gap).
void picow_udp_reset_latches(void);
