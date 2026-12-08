#include "picow_udp_transport.h"

#include <string.h>

#include "pico/cyw43_arch.h"
#include "pico/stdlib.h"

// ADDED for Build J (2026-10-24; AI-assisted: Claude Opus 5.5 via Claude Code): see picow_udp_transport.h.
#define QUARANTINE_AFTER_SILENCE_MS 1500
// XRCE wire format (Micro-XRCE-DDS-Client, re-implemented): a 4-byte message header (session id, stream id, 2-byte
// sequence number), 4 more bytes of client key when the session id is below 0x80; then a 4-byte submessage header
// (id, flags, 2-byte length). An INFO (id 6) payload starts with BaseObjectReply: request id (2), object id (2),
// status (1), implementation status (1).
#define XRCE_SUBMESSAGE_INFO 6
static volatile uint32_t last_rx_ms, rx_count, rx_drops, tx_errors, silence_max_ms, info_count;
static volatile int32_t last_info_status = -1;
static volatile bool have_rx, long_gap, quarantine_start;
static volatile uint32_t quarantine_gap_end_ms;

uint32_t picow_udp_last_rx_ms(void) { return last_rx_ms; }
uint32_t picow_udp_rx_count(void) { return rx_count; }
uint32_t picow_udp_rx_drops(void) { return rx_drops; }
uint32_t picow_udp_tx_errors(void) { return tx_errors; }
uint32_t picow_udp_info_count(void) { return info_count; }
int32_t picow_udp_last_info_status(void) { return last_info_status; }

uint32_t picow_udp_silence_max_take(void) {
    cyw43_arch_lwip_begin();
    uint32_t value = silence_max_ms;
    silence_max_ms = 0;
    cyw43_arch_lwip_end();
    return value;
}

static bool take_latch(volatile bool *latch) {
    cyw43_arch_lwip_begin();
    bool value = *latch;
    *latch = false;
    cyw43_arch_lwip_end();
    return value;
}

bool picow_udp_take_long_gap(void) { return take_latch(&long_gap); }

bool picow_udp_take_quarantine_start(uint32_t now_ms, uint32_t max_age_ms) {
    cyw43_arch_lwip_begin();
    bool value = quarantine_start && now_ms - quarantine_gap_end_ms <= max_age_ms;
    quarantine_start = false;
    cyw43_arch_lwip_end();
    return value;
}

void picow_udp_reset_latches(void) {
    cyw43_arch_lwip_begin();
    long_gap = false;
    quarantine_start = false;
    cyw43_arch_lwip_end();
}

// -1: not an INFO reply; otherwise its implementation status (0 = the agent does not know this client).
static int info_status(const struct pbuf *packet) {
    if (packet->tot_len < 4) {
        return -1;
    }
    uint16_t header = pbuf_get_at(packet, 0) >= 0x80 ? 4 : 8;
    if (packet->tot_len < (uint16_t) (header + 4 + 6) || pbuf_get_at(packet, header) != XRCE_SUBMESSAGE_INFO) {
        return -1;
    }
    return pbuf_get_at(packet, (uint16_t) (header + 4 + 5));
}

static void picow_udp_receive(
    void *argument,
    struct udp_pcb *pcb,
    struct pbuf *packet,
    const ip_addr_t *address,
    u16_t port) {
    (void) pcb;
    (void) address;
    (void) port;

    picow_udp_transport_context_t *context = argument;
    if (packet == NULL) {
        return;
    }

    // Build J: proof of life, silence statistics and the two latches, before the queue-full test (a full queue still
    // means the agent is talking to us). A pong from an agent that does not know this client proves nothing.
    uint32_t now = to_ms_since_boot(get_absolute_time());
    rx_count++;
    int info = info_status(packet);
    if (info >= 0) {
        info_count++;
        last_info_status = info;
    }
    if (info != 0) {
        if (have_rx) {
            uint32_t silence = now - last_rx_ms;
            if (silence > silence_max_ms) {
                silence_max_ms = silence;
            }
            if (silence >= PICOW_UDP_LONG_GAP_MS) {
                long_gap = true;
            }
            if (silence >= QUARANTINE_AFTER_SILENCE_MS) {
                quarantine_start = true;
                quarantine_gap_end_ms = now;
            }
        }
        last_rx_ms = now;
        have_rx = true;
    }

    if (context != NULL &&
        context->receive_count >= PICOW_UDP_RECEIVE_QUEUE_DEPTH) {
        rx_drops++;
    }
    if (context != NULL &&
        context->receive_count < PICOW_UDP_RECEIVE_QUEUE_DEPTH &&
        packet->tot_len <= UXR_CONFIG_CUSTOM_TRANSPORT_MTU) {
        size_t tail = context->receive_tail;
        context->receive_lengths[tail] = pbuf_copy_partial(
            packet,
            context->receive_buffers[tail],
            packet->tot_len,
            0);
        context->receive_tail = (tail + 1) % PICOW_UDP_RECEIVE_QUEUE_DEPTH;
        context->receive_count++;
    }

    pbuf_free(packet);
}

static picow_udp_transport_context_t *open_context;   // Build J: for picow_udp_queue_count

size_t picow_udp_queue_count(void) {
    cyw43_arch_lwip_begin();
    size_t n = open_context != NULL ? open_context->receive_count : 0;
    cyw43_arch_lwip_end();
    return n;
}

bool picow_udp_transport_open(struct uxrCustomTransport *transport) {
    if (transport == NULL || transport->args == NULL) {
        return false;
    }

    picow_udp_transport_context_t *context = transport->args;
    if (!ipaddr_aton(context->agent_ip, &context->agent_address)) {
        return false;
    }

    context->receive_head = 0;
    context->receive_tail = 0;
    context->receive_count = 0;
    cyw43_arch_lwip_begin();
    context->pcb = udp_new_ip_type(IPADDR_TYPE_V4);
    if (context->pcb == NULL) {
        cyw43_arch_lwip_end();
        return false;
    }
    // ADDED for Build G (2026-10-20; AI-assisted: Claude Opus 5.5 via Claude Code): a fixed local port, so the micro-ROS
    // Agent sees the same source address and port after every reconnect (it maps clients by address and port;
    // reports/Seamless WiFi mesh roaming for Pico.md, item 6). If the port is still taken, udp_connect falls back to an
    // ephemeral one as before.
    (void) udp_bind(context->pcb, IP_ANY_TYPE, PICOW_UDP_LOCAL_PORT);

    err_t result = udp_connect(
        context->pcb,
        &context->agent_address,
        context->agent_port);
    if (result == ERR_OK) {
        udp_recv(context->pcb, picow_udp_receive, context);
        open_context = context;   // Build J
    } else {
        udp_remove(context->pcb);
        context->pcb = NULL;
    }
    cyw43_arch_lwip_end();

    return result == ERR_OK;
}

bool picow_udp_transport_close(struct uxrCustomTransport *transport) {
    if (transport == NULL || transport->args == NULL) {
        return false;
    }

    picow_udp_transport_context_t *context = transport->args;
    cyw43_arch_lwip_begin();
    open_context = NULL;   // Build J
    if (context->pcb != NULL) {
        udp_recv(context->pcb, NULL, NULL);
        udp_remove(context->pcb);
        context->pcb = NULL;
    }
    context->receive_head = 0;
    context->receive_tail = 0;
    context->receive_count = 0;
    cyw43_arch_lwip_end();

    return true;
}

size_t picow_udp_transport_write(
    struct uxrCustomTransport *transport,
    const uint8_t *buffer,
    size_t length,
    uint8_t *error_code) {
    if (error_code != NULL) {
        *error_code = 0;
    }
    if (transport == NULL || transport->args == NULL || buffer == NULL) {
        if (error_code != NULL) {
            *error_code = 1;
        }
        return 0;
    }

    picow_udp_transport_context_t *context = transport->args;
    if (context->pcb == NULL || length > UINT16_MAX) {
        if (error_code != NULL) {
            *error_code = 1;
        }
        return 0;
    }

    cyw43_arch_lwip_begin();
    struct pbuf *packet = pbuf_alloc(PBUF_TRANSPORT, (u16_t) length, PBUF_RAM);
    err_t result = packet == NULL ? ERR_MEM : pbuf_take(packet, buffer, length);
    if (result == ERR_OK) {
        result = udp_send(context->pcb, packet);
    }
    if (packet != NULL) {
        pbuf_free(packet);
    }
    cyw43_arch_lwip_end();

    if (result != ERR_OK) {
        tx_errors++;   // Build J
        if (error_code != NULL) {
            *error_code = 1;
        }
        return 0;
    }
    return length;
}

size_t picow_udp_transport_read(
    struct uxrCustomTransport *transport,
    uint8_t *buffer,
    size_t length,
    int timeout,
    uint8_t *error_code) {
    if (error_code != NULL) {
        *error_code = 0;
    }
    if (transport == NULL || transport->args == NULL || buffer == NULL) {
        if (error_code != NULL) {
            *error_code = 1;
        }
        return 0;
    }

    picow_udp_transport_context_t *context = transport->args;
    absolute_time_t deadline = make_timeout_time_ms(timeout > 0 ? timeout : 0);

    while (true) {
        size_t received = 0;
        bool oversized = false;

        cyw43_arch_lwip_begin();
        if (context->receive_count > 0) {
            size_t head = context->receive_head;
            received = context->receive_lengths[head];
            if (received <= length) {
                memcpy(buffer, context->receive_buffers[head], received);
            } else {
                oversized = true;
                received = 0;
            }
            context->receive_head =
                (head + 1) % PICOW_UDP_RECEIVE_QUEUE_DEPTH;
            context->receive_count--;
        }
        cyw43_arch_lwip_end();

        if (oversized) {
            if (error_code != NULL) {
                *error_code = 1;
            }
            return 0;
        }
        if (received > 0) {
            return received;
        }
        if (timeout <= 0 || time_reached(deadline)) {
            return 0;
        }
        sleep_ms(1);
    }
}
