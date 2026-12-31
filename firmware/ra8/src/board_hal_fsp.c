/*
 * board_hal_fsp.c —— RA8P1 的 FSP HAL 实现（逐飞 RA8P1K 板，FSP 6.6.0）
 *
 * 实现 board_hal.h 的全部接口。当前进度：
 *   Host UART 接 OrangePi，115200。串口示例独立验证，主程序时基须显式开启。
 *   ⬜ Voice UART（SYN6288，9600）待接独立 SCI
 *   ⬜ 电机 PWM / 编码器 / 灰度 ADC / 超声波 / 舵机 PWM 待实现
 *
 * ── FSP 资源映射 ──────────────────────────────────────────────────────────
 * Host UART ：SCI1，TXD1=P707，RXD1=P706，115200 8N1，实例 g_uart0，回调 uart0_callback
 * Voice UART：待定（建议独立 SCI，勿占用 SCI1）
 *
 * ── 关键坑（详见 examples/uart_led_ping.c 注释）──────────────────────────
 * 1. 驱动是 r_sci_b_uart（R_SCI_B_UART_*），不是 r_sci_uart。
 * 2. SCICLK 必须 HOCO；Custom User Board 下 Clocks 界面锁死，手动改 ra_gen/bsp_clock_cfg.h。
 * 3. 波特率静态配置是 100% 误差（Generate 时 SCICLK=Disabled 生成的），
 *    必须在运行时用 R_SCI_B_UART_BaudCalculate 重算（见 board_init）。
 *
 * 用法：把本文件加入工程（改名 board_hal.c 或保持 board_hal_fsp.c 皆可），
 *       同时不要编译 board_hal_stub.c。
 */

#include "board_hal.h"
#include "app_config.h"
#include "hal_data.h"
#include <string.h>

#if defined(PICKUP_FSP_FREERTOS_TICK) && PICKUP_FSP_FREERTOS_TICK
#include "FreeRTOS.h"
#include "task.h"
_Static_assert(configTICK_RATE_HZ == 1000u, "The RA8 control loop requires 1 ms ticks");
_Static_assert(sizeof(TickType_t) == sizeof(uint32_t), "Use a 32-bit FreeRTOS tick");
#define CONTROL_CLOCK_READY 1
#else
#define CONTROL_CLOCK_READY 0
#endif

/* ===================== Host UART（OrangePi ↔ RA8） ===================== */

#define HOST_RX_BUF_SIZE 256u
static volatile uint8_t  s_host_rx_buf[HOST_RX_BUF_SIZE];
static volatile uint16_t s_host_rx_wr;   /* 写索引（中断回调写） */
static volatile uint16_t s_host_rx_rd;   /* 读索引（board_host_uart_read 读） */
static uint8_t           s_host_rx_byte; /* Read() 的目标缓冲必须是静态的，不能用栈上临时变量 */

static volatile bool s_host_rx_overflow;
static bool s_host_ready;

/* ISR 只写，主循环只读。发生丢字节后整段作废，等待主循环确认。 */
static void receive_byte(uint8_t value)
{
    if (s_host_rx_overflow) return;
    if ((uint16_t)(s_host_rx_wr - s_host_rx_rd) >= HOST_RX_BUF_SIZE) {
        s_host_rx_overflow = true;
        return;
    }
    s_host_rx_buf[s_host_rx_wr % HOST_RX_BUF_SIZE] = value;
    ++s_host_rx_wr;
}

#define HOST_TX_QUEUE_SIZE 16u
#define HOST_TX_FRAME_SIZE 64u
typedef struct {
    uint8_t data[HOST_TX_FRAME_SIZE];
    uint16_t len;
} host_tx_frame_t;
static host_tx_frame_t s_host_tx[HOST_TX_QUEUE_SIZE];
/* 队列和 active 仅在主循环修改；ISR 只发布单字节完成标志。
 * 发送中的槽位也计入 count，直到 TX_COMPLETE 才能复用。 */
static uint16_t s_host_tx_rd;
static uint16_t s_host_tx_count;
static bool s_host_tx_active;
static volatile bool s_host_tx_done;
static board_uart_tx_stats_t s_host_tx_stats;

/* Host UART 接收回调（中断上下文；非 static，名字须与 Smart Configurator 里 Callback 一致） */
void uart0_callback(uart_callback_args_t *p_args)
{
    if (p_args->event == UART_EVENT_TX_COMPLETE) {
        s_host_tx_done = true;
    }
    else if (p_args->event == UART_EVENT_RX_CHAR) {
        receive_byte((uint8_t)p_args->data);
    }
    else if (p_args->event == UART_EVENT_RX_COMPLETE) {
        receive_byte(s_host_rx_byte);
        if (R_SCI_B_UART_Read(&g_uart0_ctrl, &s_host_rx_byte, 1u) != FSP_SUCCESS) {
            s_host_rx_overflow = true;
        }
    }
}

/* ===================== 初始化 ===================== */

void board_init(void)
{
    s_host_rx_wr = s_host_rx_rd = 0;
    s_host_rx_overflow = false;
    s_host_ready = false;
    s_host_tx_rd = s_host_tx_count = 0;
    s_host_tx_active = false;
    s_host_tx_done = false;
    s_host_tx_stats = (board_uart_tx_stats_t){0};
    /* ---- Host UART ---- */
    if (R_SCI_B_UART_Open(&g_uart0_ctrl, &g_uart0_cfg) != FSP_SUCCESS) return;

    /* 波特率重算并应用：静态配置是 SCICLK=Disabled 时生成的（100% 误差），必须重算 */
    {
        sci_b_baud_setting_t baud;
        if (R_SCI_B_UART_BaudCalculate(HOST_UART_BAUD, false, 1500, &baud) != FSP_SUCCESS ||
            R_SCI_B_UART_BaudSet(&g_uart0_ctrl, &baud) != FSP_SUCCESS) return;
    }

    s_host_ready = R_SCI_B_UART_Read(&g_uart0_ctrl, &s_host_rx_byte, 1u) == FSP_SUCCESS;   /* 启动第一次单字节接收 */

    /* TODO: 电机 PWM / 编码器 / 灰度 ADC / 超声波 / 舵机 PWM / Voice UART 的初始化 */
}

/* ===================== Host UART ===================== */

void board_host_uart_poll(void)
{
    if (s_host_tx_active && s_host_tx_done) {
        s_host_tx_done = false;
        s_host_tx_active = false;
        s_host_tx_rd = (uint16_t)((s_host_tx_rd + 1u) % HOST_TX_QUEUE_SIZE);
        s_host_tx_count--;
    }
    if (s_host_tx_active || s_host_tx_count == 0u) {
        return;
    }
    host_tx_frame_t *frame = &s_host_tx[s_host_tx_rd];
    s_host_tx_done = false;
    s_host_tx_active = true;
    fsp_err_t err = R_SCI_B_UART_Write(&g_uart0_ctrl, frame->data, frame->len);
    if (err != FSP_SUCCESS) {
        /* 不丢队首，也不循环等待；下次主循环再尝试，计数供诊断。 */
        s_host_tx_active = false;
        s_host_tx_stats.write_errors++;
    }
}

bool board_host_uart_write(const uint8_t *data, uint16_t len)
{
    board_host_uart_poll();
    if (!s_host_ready || data == NULL || len == 0u || len > HOST_TX_FRAME_SIZE ||
        s_host_tx_count == HOST_TX_QUEUE_SIZE) {
        s_host_tx_stats.rejected_frames++;
        return false;
    }
    uint16_t wr = (uint16_t)((s_host_tx_rd + s_host_tx_count) % HOST_TX_QUEUE_SIZE);
    memcpy(s_host_tx[wr].data, data, len);
    s_host_tx[wr].len = len;
    s_host_tx_count++;
    board_host_uart_poll();
    return true;
}

board_uart_tx_stats_t board_host_uart_tx_stats(void)
{
    return s_host_tx_stats;
}

int board_host_uart_read(uint8_t *data, uint16_t max_len)
{
    /* 无时基时不能依靠通信超时，拒收全部动作，包括立即执行的舵机动作。 */
    if (!CONTROL_CLOCK_READY || !s_host_ready || data == NULL) return -1;
    uint16_t n = 0;
    while ((s_host_rx_rd != s_host_rx_wr) && (n < max_len)) {
        data[n++] = s_host_rx_buf[s_host_rx_rd % HOST_RX_BUF_SIZE];
        s_host_rx_rd++;
    }
    if (s_host_rx_overflow) {
        s_host_rx_rd = s_host_rx_wr;
        s_host_rx_overflow = false;
        return -1;
    }
    return (int)n;
}

/* ===================== Voice UART（SYN6288） ===================== */

void board_voice_uart_write(const uint8_t *data, uint16_t len)
{
    /* TODO: SYN6288 建议独立 SCI（9600 8N1），配好后改成对应的 g_uartX_ctrl。
     * 例如：R_SCI_B_UART_Write(&g_uart1_ctrl, data, len); */
    (void)data;
    (void)len;
}

/* ===================== 其余 HAL（待实现） ===================== */

uint32_t board_millis(void)
{
#if CONTROL_CLOCK_READY
    return (uint32_t)xTaskGetTickCount();
#else
    return 0; /* 未适配，board_host_uart_read 同时禁止命令进入 app。 */
#endif
}

void board_delay_ms(uint32_t ms)
{
#if CONTROL_CLOCK_READY
    if (ms != 0u) vTaskDelay((TickType_t)ms);
#else
    (void)ms;
#endif
}

void board_motor_set_duty(int16_t left_duty, int16_t right_duty)
{
    /* TODO: duty ∈ [-1000,1000]，映射到电机 PWM 占空比与 DIR 引脚 */
    (void)left_duty;
    (void)right_duty;
}

void board_motor_set_duty4(int16_t fl, int16_t fr, int16_t rl, int16_t rr)
{
    /* TODO: 麦轮四路 PWM；未接齐时先折成左右两路 */
    board_motor_set_duty((int16_t)((fl + rl) / 2), (int16_t)((fr + rr) / 2));
}

int32_t board_encoder_left(void)
{
    /* TODO: 左编码器累计脉冲 */
    return 0;
}

int32_t board_encoder_right(void)
{
    /* TODO: 右编码器累计脉冲 */
    return 0;
}

void board_line_read(uint16_t out[8])
{
    /* TODO: 8 路灰度 ADC，返回 0~1000 */
    for (uint8_t i = 0; i < 8u; i++) {
        out[i] = 0;
    }
}

uint16_t board_ultrasonic_front_mm(void) { return 0xFFFF; } /* TODO */
uint16_t board_ultrasonic_left_mm(void)  { return 0xFFFF; } /* TODO */
uint16_t board_ultrasonic_right_mm(void) { return 0xFFFF; } /* TODO */

void board_servo_set_deg(uint8_t joint, float angle_deg)
{
    /* TODO: 4 路舵机，0~180° 映射到 PWM 脉宽 */
    (void)joint;
    (void)angle_deg;
}
