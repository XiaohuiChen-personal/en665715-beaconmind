#pragma once

#define WIFI_SSID "YOUR_2_4_GHZ_WIFI_NAME"
#define WIFI_PASSWORD "YOUR_WIFI_PASSWORD"
#define ROS_AGENT_IP "192.168.1.25"
#define ROS_AGENT_PORT 8888

// Optional (Build G.1): stay on one mesh node. WIFI_PIN_BSSID 1 scans before each join and switches the radio's own
// roaming off; WIFI_PIN_NODE is that node's BSSID, last three bytes, as /pico/wheel_ticks field 30 shows it
// (0 = the strongest node at each join). See wifi_link.h.
// #define WIFI_PIN_BSSID 1
// #define WIFI_PIN_NODE 0x123456
