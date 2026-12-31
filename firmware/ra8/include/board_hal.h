#pragma once

#include <stdint.h>
#include <stdbool.h>

#ifdef __cplusplus
extern "C" {
#endif

/* 在 e2 studio 生成工程后，用 FSP API 实现本文件中的函数（见 src/board_hal_fsp.c 及 README） */

void     board_init(void);
uint32_t board_millis(void);
void     board_delay_ms(uint32_t ms);

/* 电机：duty ∈ [-1000, 1000]，负值为反转 */
void board_motor_set_duty(int16_t left_duty, int16_t right_duty);
/* 麦轮四驱：前左 / 前右 / 后左 / 后右。未接 4 路 PWM 时 stub 会折成左右两路。 */
void board_motor_set_duty4(int16_t fl, int16_t fr, int16_t rl, int16_t rr);

/* 编码器累计脉冲（可正可负） */
int32_t board_encoder_left(void);
int32_t board_encoder_right(void);

/* 灰度：返回 0~1000，越大越“黑”（可按传感器极性在实现里翻转） */
void board_line_read(uint16_t out[8]);

/* 超声波：毫米；失败返回 0xFFFF */
uint16_t board_ultrasonic_front_mm(void);
uint16_t board_ultrasonic_left_mm(void);
uint16_t board_ultrasonic_right_mm(void);

/* 舵机：angle_deg 0~180（或按舵机手册映射到脉宽） */
void board_servo_set_deg(uint8_t joint, float angle_deg);

/* 与 OrangePi 通信的 UART。write/poll 只由同一个主循环调用，不能从 ISR 调用。
 * write 在返回前复制整帧；true=已入队，false=无效长度或队列已满。
 * poll 非阻塞地回收已完成的发送并重试驱动暂时忙的帧。 */
bool board_host_uart_write(const uint8_t *data, uint16_t len);
void board_host_uart_poll(void);
typedef struct {
    uint32_t rejected_frames;
    uint32_t write_errors;
} board_uart_tx_stats_t;
board_uart_tx_stats_t board_host_uart_tx_stats(void);
int  board_host_uart_read(uint8_t *data, uint16_t max_len); /* 返回读到的字节数，负值表示接收丢失，需重新同步 */

/* SYN6288 所在 UART（可与 host 分开） */
void board_voice_uart_write(const uint8_t *data, uint16_t len);

#ifdef __cplusplus
}
#endif
