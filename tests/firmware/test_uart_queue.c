#include <assert.h>
#include <stdio.h>
#include <string.h>
#include "hal_data.h"
#include "board_hal.h"
#include "comm.h"

int g_uart0_ctrl, g_uart0_cfg;
#if defined(PICKUP_FSP_FREERTOS_TICK) && PICKUP_FSP_FREERTOS_TICK
#include "FreeRTOS.h"
#include "task.h"
static TickType_t ticks;
TickType_t xTaskGetTickCount(void) { return ticks; }
void vTaskDelay(TickType_t delay) { ticks += delay; }
#endif
static const uint8_t *pending;
static uint32_t pending_len;
static uint8_t sent[128][64];
static uint32_t sent_len[128];
static unsigned sent_count, attempts;
static fsp_err_t next_error;

fsp_err_t R_SCI_B_UART_Open(int *ctrl, const int *cfg)
{ (void)ctrl; (void)cfg; return FSP_SUCCESS; }
fsp_err_t R_SCI_B_UART_BaudCalculate(uint32_t baud, bool mod, uint32_t err, sci_b_baud_setting_t *out)
{ (void)baud; (void)mod; (void)err; out->unused = 0; return FSP_SUCCESS; }
fsp_err_t R_SCI_B_UART_BaudSet(int *ctrl, const sci_b_baud_setting_t *baud)
{ (void)ctrl; (void)baud; return FSP_SUCCESS; }
fsp_err_t R_SCI_B_UART_Read(int *ctrl, uint8_t *buf, uint32_t len)
{ (void)ctrl; (void)buf; (void)len; return FSP_SUCCESS; }
fsp_err_t R_SCI_B_UART_Write(int *ctrl, const uint8_t *buf, uint32_t len)
{
    (void)ctrl;
    attempts++;
    if (next_error != FSP_SUCCESS) {
        fsp_err_t err = next_error;
        next_error = FSP_SUCCESS;
        return err;
    }
    if (pending != NULL) return FSP_ERR_IN_USE;
    pending = buf;
    pending_len = len;
    return FSP_SUCCESS;
}

static void reset(void)
{
    pending = NULL;
    sent_count = attempts = 0;
    next_error = FSP_SUCCESS;
    board_init();
}

static void complete(void)
{
    assert(pending != NULL && sent_count < 128 && pending_len <= 64);
    memcpy(sent[sent_count], pending, pending_len);
    sent_len[sent_count++] = pending_len;
    pending = NULL;
    uart_callback_args_t event = {.event = UART_EVENT_TX_COMPLETE};
    uart0_callback(&event);
    board_host_uart_poll();
}

int main(void)
{
    reset();
    uint8_t caller_frame[] = {1, 2, 3, 4};
    assert(board_host_uart_write(caller_frame, sizeof(caller_frame)));
    memset(caller_frame, 99, sizeof(caller_frame));
    assert(pending != caller_frame && pending[0] == 1 && pending[3] == 4);
    uart_callback_args_t early = {.event = UART_EVENT_TX_DATA_EMPTY};
    uart0_callback(&early);
    board_host_uart_poll();
    assert(attempts == 1); /* Empty hardware FIFO is not frame completion. */
    complete();
    assert(sent_count == 1 && sent[0][0] == 1);

    reset();
    proto_odom_t odom = {.x_mm = 123};
    proto_line_t line = {.station = 2};
    proto_arm_state_t arm = {.busy = 1, .last_seq = 1, .ok = 1};
    comm_send_odom(&odom);
    comm_send_line(&line);
    comm_send_arm_state(&arm);
    assert(attempts == 1);
    complete(); complete(); complete();
    assert(sent_count == 3 && pending == NULL);
    assert(sent[0][2] == PROTO_CMD_ODOM);
    assert(sent[1][2] == PROTO_CMD_LINE);
    assert(sent[2][2] == PROTO_CMD_ARM_STATE);
    for (unsigned i = 0; i < sent_count; ++i) {
        assert(sent[i][0] == 0xAA && sent[i][1] == 0x55);
        assert(sent_len[i] == sent[i][3] + 5u);
        assert(proto_crc8(sent[i] + 2, sent_len[i] - 3) == sent[i][sent_len[i] - 1]);
    }

    reset();
    next_error = FSP_ERR_IN_USE;
    assert(board_host_uart_write(caller_frame, sizeof(caller_frame)));
    assert(pending == NULL && board_host_uart_tx_stats().write_errors == 1);
    board_host_uart_poll();
    assert(pending != NULL);
    complete();
    next_error = FSP_ERR_NOT_OPEN;
    assert(board_host_uart_write(caller_frame, sizeof(caller_frame)));
    assert(pending == NULL && board_host_uart_tx_stats().write_errors == 2);
    board_host_uart_poll();
    complete();
    assert(sent_count == 2);

    reset();
    for (unsigned round = 0; round < 3; ++round) {
        for (uint8_t i = 0; i < 16; ++i) {
            uint8_t frame[] = {i, (uint8_t)round};
            assert(board_host_uart_write(frame, sizeof(frame)));
        }
        assert(!board_host_uart_write(caller_frame, sizeof(caller_frame)));
        for (unsigned i = 0; i < 16; ++i) complete();
        for (unsigned i = 0; i < 16; ++i) {
            assert(sent[round * 16 + i][0] == i);
            assert(sent[round * 16 + i][1] == round);
        }
    }
    assert(pending == NULL && board_host_uart_tx_stats().rejected_frames == 3);
    assert(!board_host_uart_write(NULL, 1));
    assert(!board_host_uart_write(caller_frame, 0));
    uint8_t too_large[65] = {0};
    assert(!board_host_uart_write(too_large, sizeof(too_large)));
    assert(board_host_uart_tx_stats().rejected_frames == 6);
    reset();
    uint8_t chunk[64];
    uart_callback_args_t received = {.event = UART_EVENT_RX_CHAR};
#if defined(PICKUP_FSP_FREERTOS_TICK) && PICKUP_FSP_FREERTOS_TICK
    ticks = UINT32_MAX - 10u;
    uint32_t before = board_millis();
    board_delay_ms(20);
    assert(board_millis() == 9u && board_millis() - before == 20u);
    for (unsigned i = 0; i < 257; ++i) {
        received.data = i;
        uart0_callback(&received);
    }
    assert(board_host_uart_read(chunk, sizeof(chunk)) < 0);
    assert(board_host_uart_read(chunk, sizeof(chunk)) == 0);
    for (unsigned round = 0; round < 1025; ++round) {
        for (unsigned i = 0; i < sizeof(chunk); ++i) {
            received.data = i;
            uart0_callback(&received);
        }
        assert(board_host_uart_read(chunk, sizeof(chunk)) == (int)sizeof(chunk));
        for (unsigned i = 0; i < sizeof(chunk); ++i) assert(chunk[i] == i);
    }
#else
    uart0_callback(&received);
    assert(board_millis() == 0);
    assert(board_host_uart_read(chunk, sizeof(chunk)) < 0);
#endif
    puts("UART copy, ordering, completion, retry, capacity and wraparound: OK");
    return 0;
}
