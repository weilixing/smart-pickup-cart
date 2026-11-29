/*
 * 遥控协议（在已打通的 UART ping 上加 SET_VEL / 麦轮横移）
 *
 * 替换 call_flat 的 new_thread0_entry.c。FSP 配置与 uart_led_ping.c 相同：
 *   r_sci_b_uart SCI1，P706/P707，SCICLK=HOCO，回调 uart0_callback，
 *   Open 后 BaudCalculate(115200)+BaudSet。
 *
 * 香橙派：Pin7→P706，Pin29←P707，GND；/dev/ttyAMA2
 *
 * 行为：
 *   心跳 0x03     → ACK(0x90) 1 字节 CMD，LED 短闪
 *   SET_VEL 0x02  → ACK 回显 vx,vy,wz；速度非零则 LED 常亮
 *   SET_MODE 0x01 → ACK
 * 无电机时也能从 ACK 看出指令是否到达。
 */

#include "new_thread0.h"

#define PROTO_H0    0xAAu
#define PROTO_H1    0x55u
#define CMD_SET_MODE 0x01u
#define CMD_SET_VEL  0x02u
#define CMD_HB       0x03u
#define CMD_ACK      0x90u

#define LED3  BSP_IO_PORT_01_PIN_10

#define RX_BUF_SIZE  128u
static uint8_t           s_rx_buf[RX_BUF_SIZE];
static volatile uint16_t s_rx_wr;
static uint16_t          s_rx_rd;
static uint8_t           s_rx_byte;

static int16_t s_vx;
static int16_t s_vy;
static int16_t s_wz;
static uint8_t s_mode = 1;

void uart0_callback(uart_callback_args_t *p_args)
{
    if (p_args->event == UART_EVENT_RX_CHAR) {
        s_rx_buf[s_rx_wr % RX_BUF_SIZE] = (uint8_t)p_args->data;
        s_rx_wr++;
    }
    else if (p_args->event == UART_EVENT_RX_COMPLETE) {
        s_rx_buf[s_rx_wr % RX_BUF_SIZE] = s_rx_byte;
        s_rx_wr++;
        (void)R_SCI_B_UART_Read(&g_uart0_ctrl, &s_rx_byte, 1u);
    }
}

static uint8_t crc8(const uint8_t *d, uint16_t len)
{
    uint8_t c = 0;
    while (len--) {
        c ^= *d++;
    }
    return c;
}

static int16_t rd_i16(const uint8_t *p)
{
    return (int16_t)(p[0] | (p[1] << 8));
}

static void uart_send(const uint8_t *data, uint16_t len)
{
    (void)R_SCI_B_UART_Write(&g_uart0_ctrl, (uint8_t *)data, len);
}

static void send_ack(uint8_t got_cmd, const uint8_t *extra, uint8_t extra_len)
{
    static uint8_t f[16];
    uint8_t len = (uint8_t)(1u + extra_len);
    f[0] = PROTO_H0;
    f[1] = PROTO_H1;
    f[2] = CMD_ACK;
    f[3] = len;
    f[4] = got_cmd;
    for (uint8_t i = 0; i < extra_len; i++) {
        f[5 + i] = extra[i];
    }
    f[4 + len] = crc8(&f[2], (uint16_t)(2u + len));
    uart_send(f, (uint16_t)(5u + len));
}

static void led_on(bool on)
{
    R_BSP_PinWrite(LED3, on ? BSP_IO_LEVEL_HIGH : BSP_IO_LEVEL_LOW);
}

static void led_pulse(void)
{
    led_on(true);
    vTaskDelay(pdMS_TO_TICKS(60));
    led_on(false);
}

/* 解析完整帧：payload 最长 8 字节 */
static int parse_byte(uint8_t b, uint8_t *cmd, uint8_t *payload, uint8_t *plen)
{
    static uint8_t st, c, len, idx, crc, buf[8];

    switch (st) {
    case 0:
        if (b == PROTO_H0) {
            st = 1;
        }
        break;
    case 1:
        st = (b == PROTO_H1) ? 2u : ((b == PROTO_H0) ? 1u : 0u);
        break;
    case 2:
        c = b;
        crc = b;
        st = 3;
        break;
    case 3:
        len = b;
        crc ^= b;
        idx = 0;
        st = (len == 0u) ? 5u : 4u;
        break;
    case 4:
        if (idx < sizeof(buf)) {
            buf[idx] = b;
        }
        crc ^= b;
        idx++;
        if (idx >= len) {
            st = 5;
        }
        break;
    case 5:
        st = 0;
        if (b == crc) {
            *cmd = c;
            *plen = (len > sizeof(buf)) ? (uint8_t)sizeof(buf) : len;
            for (uint8_t i = 0; i < *plen; i++) {
                payload[i] = buf[i];
            }
            return 1;
        }
        break;
    }
    return 0;
}

static void handle(uint8_t cmd, const uint8_t *payload, uint8_t len)
{
    if (cmd == CMD_HB) {
        send_ack(CMD_HB, NULL, 0);
        if (s_vx == 0 && s_vy == 0 && s_wz == 0) {
            led_pulse();
        }
        return;
    }
    if (cmd == CMD_SET_MODE && len >= 1) {
        s_mode = payload[0];
        send_ack(CMD_SET_MODE, payload, 1);
        return;
    }
    if (cmd == CMD_SET_VEL) {
        if (len >= 6) {
            s_vx = rd_i16(&payload[0]);
            s_vy = rd_i16(&payload[2]);
            s_wz = rd_i16(&payload[4]);
        } else if (len >= 4) {
            s_vx = rd_i16(&payload[0]);
            s_vy = 0;
            s_wz = rd_i16(&payload[2]);
        }
        if (s_mode == 0u || s_mode == 3u) {
            s_vx = s_vy = s_wz = 0;
        }
        led_on(s_vx || s_vy || s_wz);
        send_ack(CMD_SET_VEL, payload, (len >= 6u) ? 6u : len);
    }
}

void new_thread0_entry(void *pvParameters)
{
    FSP_PARAMETER_NOT_USED(pvParameters);

    R_BSP_PinAccessEnable();
    led_on(false);

    (void)R_SCI_B_UART_Open(&g_uart0_ctrl, &g_uart0_cfg);
    {
        sci_b_baud_setting_t baud;
        (void)R_SCI_B_UART_BaudCalculate(115200, false, 1500, &baud);
        (void)R_SCI_B_UART_BaudSet(&g_uart0_ctrl, &baud);
    }
    (void)R_SCI_B_UART_Read(&g_uart0_ctrl, &s_rx_byte, 1u);

    for (int i = 0; i < 3; i++) {
        led_pulse();
        vTaskDelay(pdMS_TO_TICKS(120));
    }

    while (1) {
        uint8_t cmd = 0, plen = 0, payload[8];
        while (s_rx_rd != s_rx_wr) {
            uint8_t b = s_rx_buf[s_rx_rd % RX_BUF_SIZE];
            s_rx_rd++;
            if (parse_byte(b, &cmd, payload, &plen)) {
                handle(cmd, payload, plen);
            }
        }
        vTaskDelay(pdMS_TO_TICKS(1));
    }
}
