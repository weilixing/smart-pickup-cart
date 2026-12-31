#include <assert.h>
#include <stdio.h>
#include <string.h>
#include "app.h"
#include "board_hal.h"
#include "protocol.h"
#include "arm.h"
#include "comm.h"
#include "motor.h"
#include "obstacle.h"

static uint32_t now, boot_ms;
static uint8_t rx[64];
static uint16_t rx_len;
static int16_t duty;
static unsigned servo_commands;
static uint16_t front_mm = 800, left_mm = 800;
static bool lost_line, rx_error;
static int32_t encoder;
static bool accept_tx;
static unsigned voice_done_attempts, voice_done_sent;
void board_init(void) { now = boot_ms; rx_len = 0; duty = 0; accept_tx = true; voice_done_attempts = voice_done_sent = 0; }
uint32_t board_millis(void) { return now; }
void board_delay_ms(uint32_t ms) { now += ms; }
void board_motor_set_duty(int16_t l, int16_t r) { (void)r; duty = l; }
void board_motor_set_duty4(int16_t fl, int16_t fr, int16_t rl, int16_t rr)
{ (void)fr; (void)rl; (void)rr; duty = fl; }
int32_t board_encoder_left(void) { return encoder; }
int32_t board_encoder_right(void) { return encoder; }
void board_line_read(uint16_t out[8]) { for (unsigned i=0; i<8; ++i) out[i] = !lost_line && (i==3 || i==4) ? 800 : 100; }
uint16_t board_ultrasonic_front_mm(void) { return front_mm; }
uint16_t board_ultrasonic_left_mm(void) { return left_mm; }
uint16_t board_ultrasonic_right_mm(void) { return 800; }
void board_servo_set_deg(uint8_t joint, float angle) { (void)joint; (void)angle; servo_commands++; }
void board_host_uart_poll(void) {}
board_uart_tx_stats_t board_host_uart_tx_stats(void) { return (board_uart_tx_stats_t){0}; }
bool board_host_uart_write(const uint8_t *data, uint16_t len)
{
    if (len >= 6 && data[2] == PROTO_CMD_VOICE_DONE) {
        voice_done_attempts++;
        if (accept_tx) voice_done_sent++;
    }
    return accept_tx;
}
int board_host_uart_read(uint8_t *data, uint16_t max_len)
{
    if (rx_error) return -1;
    uint16_t n = rx_len < max_len ? rx_len : max_len;
    memcpy(data, rx, n);
    memmove(rx, rx+n, rx_len-n);
    rx_len -= n;
    return n;
}
void board_voice_uart_write(const uint8_t *data, uint16_t len) { (void)data; (void)len; }
static void frame(uint8_t cmd, const uint8_t *payload, uint8_t len)
{ rx_len = proto_pack(cmd, payload, len, rx); }

static void mode_frame(uint8_t mode)
{
    frame(PROTO_CMD_SET_MODE, &mode, 1);
    ++now;
    app_loop();
}

static void test_motion_timeout(void)
{
    uint8_t velocity[] = {180, 0, 0, 0, 0, 0};
    app_init();
    mode_frame(1);
    frame(PROTO_CMD_SET_VEL, velocity, 4); /* legacy */
    ++now;
    app_loop();
    assert(duty > 0 && comm_cmd()->cmd_vy_mm_s == 0);
    now += 399;
    frame(PROTO_CMD_HEARTBEAT, NULL, 0);
    app_loop();
    assert(duty > 0 && comm_cmd()->velocity_valid);
    ++now;
    frame(PROTO_CMD_HEARTBEAT, NULL, 0);
    app_loop();
    assert(duty == 0 && !comm_cmd()->velocity_valid && comm_cmd()->mode == 1);
    frame(PROTO_CMD_SET_VEL, velocity, 6);
    ++now;
    app_loop();
    assert(duty > 0);
    mode_frame(0);
    assert(duty == 0);
    mode_frame(1);
    assert(duty == 0);
    mode_frame(2);
    assert(duty > 0);
    uint32_t last = comm_cmd()->last_rx_ms;
    now += 200;
    frame(PROTO_CMD_HEARTBEAT, velocity, 1); /* Bad length, good XOR */
    app_loop();
    frame(0x7F, velocity, 1);
    app_loop();
    frame(PROTO_CMD_SET_MODE, velocity, 1); /* mode > 3 */
    app_loop();
    frame(PROTO_CMD_VOICE, velocity, 1);
    app_loop();
    uint8_t nested[5];
    proto_pack(PROTO_CMD_HEARTBEAT, NULL, 0, nested);
    frame(0x7F, nested, 5);
    app_loop();
    assert(comm_cmd()->last_rx_ms == last && comm_cmd()->mode == 2);
    now = last + 401;
    frame(PROTO_CMD_HEARTBEAT, NULL, 0); /* delayed beyond link timeout */
    app_loop();
    assert(duty == 0 && comm_cmd()->mode == 3);
    mode_frame(1);
    frame(PROTO_CMD_SET_VEL, velocity, 5);
    ++now;
    app_loop();
    assert(duty == 0);
    frame(PROTO_CMD_SET_VEL, velocity, 6);
    ++now;
    app_loop();
    assert(duty > 0);
    rx_error = true;
    app_loop();
    assert(duty == 0 && comm_cmd()->mode == 3);
    rx_error = false;
}

static void test_deadlines(uint32_t start)
{
    uint8_t velocity[] = {180, 0, 0, 0, 0, 0};
    boot_ms = start;
    app_init();
    mode_frame(2);
    uint32_t last = now;
    now = last + 399u;
    app_loop();
    assert(comm_cmd()->mode == 2 && duty > 0);
    now = last + 400u;
    frame(PROTO_CMD_HEARTBEAT, NULL, 0); /* exactly at expiry */
    app_loop();
    assert(comm_cmd()->mode == 3 && duty == 0);
    ++now;
    frame(PROTO_CMD_SET_VEL, velocity, 6);
    app_loop();
    assert(comm_cmd()->mode == 3 && duty == 0 && !comm_cmd()->velocity_valid);

    /* A mode change split by 400 ms must not release a stop. */
    uint8_t remote = 1;
    frame(PROTO_CMD_SET_MODE, &remote, 1);
    uint8_t trailer = rx[--rx_len];
    app_loop();
    now += 400u;
    rx[0] = trailer;
    rx_len = 1;
    app_loop();
    assert(comm_cmd()->mode == 3 && duty == 0);

    app_init();
    mode_frame(1);
    ++now;
    frame(PROTO_CMD_SET_VEL, velocity, 6);
    app_loop();
    last = now;
    now = last + 399u;
    frame(PROTO_CMD_HEARTBEAT, NULL, 0);
    app_loop();
    assert(comm_cmd()->velocity_valid && duty > 0);
    now = last + 400u;
    app_loop();
    assert(comm_cmd()->mode == 1 && !comm_cmd()->velocity_valid && duty == 0);
    ++now;
    frame(PROTO_CMD_SET_VEL, velocity, 6);
    app_loop();
    assert(comm_cmd()->velocity_valid && duty > 0);
    now += 400u;
    frame(PROTO_CMD_SET_VEL, velocity, 6); /* link also timed out */
    app_loop();
    assert(comm_cmd()->mode == 3 && !comm_cmd()->velocity_valid && duty == 0);
    boot_ms = 0;
}

static void test_arm_estop(void)
{
    servo_commands = 0;
    app_init();
    assert(servo_commands == 0);
    uint8_t pick = 1, stop = 3;
    frame(PROTO_CMD_ARM_SEQ, &pick, 1);
    app_loop();
    assert(arm_busy() && servo_commands == 4);
    mode_frame(stop);
    proto_arm_state_t arm;
    arm_get_state(&arm);
    assert(!arm.busy && !arm.ok && arm.last_seq == 1);
    now += 401;
    frame(PROTO_CMD_ARM_SEQ, &pick, 1);
    app_loop();
    assert(!arm_busy() && servo_commands == 4);
    mode_frame(0);
    frame(PROTO_CMD_ARM_SEQ, &pick, 1);
    rx_len += proto_pack(PROTO_CMD_SET_MODE, &stop, 1, rx + rx_len);
    app_loop();
    assert(!arm_busy() && servo_commands == 4);
    mode_frame(0);
    frame(PROTO_CMD_ARM_SEQ, &pick, 1);
    app_loop();
    now += 400; /* timeout must win over the next 400 ms pose */
    app_loop();
    assert(!arm_busy() && servo_commands == 8);
}

static void test_sensors_and_resync(void)
{
    app_init();
    mode_frame(2);
    assert(duty > 0);
    front_mm = UINT16_MAX;
    now += 20;
    app_loop();
    assert(duty == 0 && obstacle_action() == OBS_STOP);
    front_mm = 200;
    left_mm = UINT16_MAX;
    now += 20;
    app_loop();
    assert(duty == 0);
    front_mm = left_mm = 800;
    lost_line = true;
    now += 20;
    app_loop();
    assert(duty == 0);
    lost_line = false;
    now += 20;
    app_loop();
    assert(duty > 0);
    uint8_t stop = 3;
    uint8_t prefix[] = {0xAA, 0x55, PROTO_CMD_SET_VEL, 255,
                        0xAA, 0xAA, 0x55, PROTO_CMD_SET_MODE, 1};
    memcpy(rx, prefix, sizeof(prefix));
    rx_len = sizeof(prefix) + proto_pack(PROTO_CMD_SET_MODE, &stop, 1, rx + sizeof(prefix));
    app_loop();
    assert(duty == 0 && comm_cmd()->mode == 3);
}

static void test_encoder_wrap(void)
{
    encoder = INT32_MAX;
    app_init();
    encoder = INT32_MIN;
    ++now;
    app_loop();
    proto_odom_t odom;
    motor_get_odom(&odom);
    assert(odom.vx_mm_s >= 249 && odom.vx_mm_s <= 250);
    encoder += 1000;
    ++now;
    app_loop();
    motor_get_odom(&odom);
    assert(odom.vx_mm_s == INT16_MAX);
    encoder = 0;
}

int main(void)
{
    app_init();
    uint8_t mode = 2;
    frame(PROTO_CMD_SET_MODE, &mode, 1);
    app_loop();
    for (now = 1; now <= 2000; ++now) {
        if (now % 100 == 0) frame(PROTO_CMD_HEARTBEAT, NULL, 0);
        app_loop();
        if (now > 100) assert(duty > 0);
    }
    /* The faster heartbeat must not remove the existing link-loss stop. */
    now = 2399;
    app_loop();
    assert(duty > 0);
    now = 2400;
    app_loop();
    assert(duty == 0 && comm_cmd()->mode == 3);

    app_init();
    uint8_t voice = 1;
    frame(PROTO_CMD_VOICE, &voice, 1);
    app_loop();
    accept_tx = false;
    now = 1501;
    app_loop();
    assert(voice_done_attempts == 1 && voice_done_sent == 0);
    now++;
    accept_tx = true;
    app_loop();
    assert(voice_done_attempts == 2 && voice_done_sent == 1);
    now++;
    app_loop();
    assert(voice_done_sent == 1); /* Exactly one accepted completion event. */
    test_motion_timeout();
    test_deadlines(0);
    test_deadlines(UINT32_MAX - 200u);
    test_arm_estop();
    test_sensors_and_resync();
    test_encoder_wrap();
    puts("10 Hz heartbeat, link-loss stop and completion retry: OK");
    return 0;
}
