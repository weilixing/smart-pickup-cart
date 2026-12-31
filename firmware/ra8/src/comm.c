#include "comm.h"
#include "board_hal.h"
#include "app_config.h"
#include <string.h>

static host_cmd_t g_cmd;
/* 最长下行负载为 6 字节。只缓存一个可能的帧，错误后保留重叠帧头。 */
#define MAX_DOWNLINK_PAYLOAD 6u
static uint8_t g_rx[5 + MAX_DOWNLINK_PAYLOAD];
static uint32_t g_last_byte_ms;
static bool g_estop;
static uint16_t g_rx_len;

void comm_init(void)
{
    memset(&g_cmd, 0, sizeof(g_cmd));
    g_cmd.mode = 0;
    g_cmd.arm_seq_req = 0xFF;
    g_cmd.voice_index_req = 0xFF;
    g_cmd.last_rx_ms = board_millis();
    g_rx_len = 0;
    g_estop = false;
}

const host_cmd_t *comm_cmd(void)
{
    return &g_cmd;
}

void comm_clear_arm_req(void)
{
    g_cmd.arm_seq_req = 0xFF;
}

void comm_clear_voice_req(void)
{
    g_cmd.voice_index_req = 0xFF;
}

static void clear_velocity(void)
{
    g_cmd.cmd_vx_mm_s = 0;
    g_cmd.cmd_vy_mm_s = 0;
    g_cmd.cmd_wz_mrad_s = 0;
    g_cmd.velocity_valid = false;
}

static void emergency_stop(void)
{
    clear_velocity();
    g_cmd.mode = 3u;
    comm_clear_arm_req();
    g_estop = true;
}

bool comm_take_estop(void)
{
    bool pending = g_estop;
    g_estop = false;
    return pending;
}

static bool valid_header(uint8_t cmd, uint8_t len)
{
    switch (cmd) {
    case PROTO_CMD_SET_MODE:
    case PROTO_CMD_ARM_SEQ:
    case PROTO_CMD_VOICE:
        return len == 1u;
    case PROTO_CMD_SET_VEL:
        return len == 4u || len == 6u;
    case PROTO_CMD_HEARTBEAT:
        return len == 0u;
    default:
        return false;
    }
}

static int16_t read_i16(const uint8_t *p)
{
    return (int16_t)(p[0] | (p[1] << 8));
}

static void handle_frame(uint8_t cmd, const uint8_t *payload, uint8_t len)
{
    switch (cmd) {
    case PROTO_CMD_SET_MODE:
        if (payload[0] > 3u) return;
        if (payload[0] != g_cmd.mode) clear_velocity();
        g_cmd.mode = payload[0];
        if (g_cmd.mode == 3u) emergency_stop();
        break;
    case PROTO_CMD_SET_VEL:
        if (g_cmd.mode != 1u) return;
        g_cmd.cmd_vx_mm_s = read_i16(payload);
        g_cmd.cmd_vy_mm_s = (len == 6u) ? read_i16(payload + 2) : 0;
        g_cmd.cmd_wz_mrad_s = read_i16(payload + len - 2u);
        g_cmd.last_velocity_ms = board_millis();
        g_cmd.velocity_valid = true;
        break;
    case PROTO_CMD_HEARTBEAT:
        break;
    case PROTO_CMD_ARM_SEQ:
        if (g_cmd.mode != 3u && payload[0] <= 2u)
            g_cmd.arm_seq_req = payload[0];
        return; /* 非底盘指令不能给运动续期 */
    case PROTO_CMD_VOICE:
        if (payload[0] != 0xFFu) g_cmd.voice_index_req = payload[0];
        return;
    default:
        return;
    }
    g_cmd.last_rx_ms = board_millis();
}

static void parse_byte(uint8_t byte)
{
    g_rx[g_rx_len++] = byte;
    while (g_rx_len) {
        if (g_rx[0] == PROTO_HEADER0 &&
            (g_rx_len == 1u || g_rx[1] == PROTO_HEADER1)) {
            if (g_rx_len < 4u) return;
            uint8_t len = g_rx[3];
            if (len <= MAX_DOWNLINK_PAYLOAD) {
                uint16_t total = 5u + len;
                if (g_rx_len < total) return;
                if (proto_crc8(g_rx + 2, 2u + len) == g_rx[total - 1u]) {
                    /* 即使不支持命令也消费完整合法帧，避免把载荷当成新帧。 */
                    if (valid_header(g_rx[2], len)) handle_frame(g_rx[2], g_rx + 4, len);
                    g_rx_len -= total;
                    memmove(g_rx, g_rx + total, g_rx_len);
                    continue;
                }
            }
        }
        --g_rx_len;
        memmove(g_rx, g_rx + 1, g_rx_len);
    }
}

void comm_poll_rx(void)
{
    /* 先判超时再处理本轮新帧，迟到心跳不能让旧命令复活。 */
    uint32_t now = board_millis();
    if (g_rx_len && (now - g_last_byte_ms) >= APP_HEARTBEAT_TIMEOUT_MS) {
        g_rx_len = 0;
    }
    if ((now - g_cmd.last_rx_ms) >= APP_HEARTBEAT_TIMEOUT_MS && g_cmd.mode != 3u) {
        emergency_stop();
        g_rx_len = 0;
    }
    if (g_cmd.velocity_valid &&
        (now - g_cmd.last_velocity_ms) >= APP_HEARTBEAT_TIMEOUT_MS) {
        clear_velocity();
    }
    uint8_t tmp[64];
    int n = board_host_uart_read(tmp, sizeof(tmp));
    if (n < 0) {  /* HAL 检出丢字节，丢弃不完整帧并等待重新选模式 */
        g_rx_len = 0;
        emergency_stop();
        return;
    }
    if (n > 0) g_last_byte_ms = now;
    for (int i = 0; i < n; ++i) parse_byte(tmp[i]);
}

static bool send_raw(uint8_t cmd, const uint8_t *payload, uint8_t len)
{
    uint8_t frame[64];
    if ((uint16_t)len + 5u > sizeof(frame)) {
        return false;
    }
    uint16_t n = proto_pack(cmd, payload, len, frame);
    return board_host_uart_write(frame, n);
}

void comm_send_odom(const proto_odom_t *o)
{
    send_raw(PROTO_CMD_ODOM, (const uint8_t *)o, (uint8_t)sizeof(*o));
}

void comm_send_line(const proto_line_t *l)
{
    send_raw(PROTO_CMD_LINE, (const uint8_t *)l, (uint8_t)sizeof(*l));
}

void comm_send_obstacle(const proto_obstacle_t *o)
{
    send_raw(PROTO_CMD_OBSTACLE, (const uint8_t *)o, (uint8_t)sizeof(*o));
}

void comm_send_arm_state(const proto_arm_state_t *a)
{
    send_raw(PROTO_CMD_ARM_STATE, (const uint8_t *)a, (uint8_t)sizeof(*a));
}

bool comm_send_voice_done(uint8_t index)
{
    return send_raw(PROTO_CMD_VOICE_DONE, &index, 1);
}
