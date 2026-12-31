#include <assert.h>
#include <stdio.h>
#include <string.h>
#include "app.h"
#include "board_hal.h"
#include "protocol.h"

static uint32_t now;
static uint8_t rx[64];
static uint16_t rx_len;
static int16_t duty;
static bool accept_tx;
static unsigned voice_done_attempts, voice_done_sent;
void board_init(void) { now = 0; rx_len = 0; duty = 0; accept_tx = true; voice_done_attempts = voice_done_sent = 0; }
uint32_t board_millis(void) { return now; }
void board_delay_ms(uint32_t ms) { now += ms; }
void board_motor_set_duty(int16_t l, int16_t r) { (void)r; duty = l; }
void board_motor_set_duty4(int16_t fl, int16_t fr, int16_t rl, int16_t rr)
{ (void)fr; (void)rl; (void)rr; duty = fl; }
int32_t board_encoder_left(void) { return 0; }
int32_t board_encoder_right(void) { return 0; }
void board_line_read(uint16_t out[8]) { for (unsigned i=0; i<8; ++i) out[i] = (i==3 || i==4) ? 800 : 100; }
uint16_t board_ultrasonic_front_mm(void) { return 800; }
uint16_t board_ultrasonic_left_mm(void) { return 800; }
uint16_t board_ultrasonic_right_mm(void) { return 800; }
void board_servo_set_deg(uint8_t joint, float angle) { (void)joint; (void)angle; }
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
    uint16_t n = rx_len < max_len ? rx_len : max_len;
    memcpy(data, rx, n);
    memmove(rx, rx+n, rx_len-n);
    rx_len -= n;
    return n;
}
void board_voice_uart_write(const uint8_t *data, uint16_t len) { (void)data; (void)len; }
static void frame(uint8_t cmd, const uint8_t *payload, uint8_t len)
{ rx_len = proto_pack(cmd, payload, len, rx); }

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
    now = 2501;
    app_loop();
    assert(duty == 0);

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
    puts("10 Hz heartbeat, link-loss stop and completion retry: OK");
    return 0;
}
