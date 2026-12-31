#include <assert.h>
#include <stdio.h>
#include <string.h>
#include "new_thread0.h"

#ifdef TEST_CMDVEL
#include "../../firmware/ra8/examples/uart_cmdvel.c"
#else
#include "../../firmware/ra8/examples/uart_led_ping.c"
#endif

int g_uart0_ctrl, g_uart0_cfg;
static const uint8_t *pending;
static uint32_t pending_len;
static unsigned writes;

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
    ++writes;
    pending = buf;
    pending_len = len;
    return FSP_SUCCESS;
}

int main(void)
{
    uart_callback_args_t event = {.event = UART_EVENT_RX_CHAR};
    for (unsigned i = 0; i < RX_BUF_SIZE + 1; ++i) {
        event.data = i;
        uart0_callback(&event);
    }
    assert(s_rx_lost && s_rx_wr == RX_BUF_SIZE && s_rx_buf[0] == 0);

#ifdef TEST_CMDVEL
    uint8_t vel[6] = {1, 2, 3, 4, 5, 6};
    handle(CMD_SET_VEL, vel, 5);
    handle(CMD_SET_MODE, vel, 2);
    handle(CMD_HB, vel, 1);
    assert(writes == 0);
    handle(CMD_SET_VEL, vel, 6);
    assert(writes == 1 && pending_len == 12 && !memcmp(pending + 5, vel, 6));
    handle(CMD_SET_MODE, vel, 1);
    assert(writes == 1 && pending[4] == CMD_SET_VEL && !memcmp(pending + 5, vel, 6));
#else
    uint8_t bad[] = {0xAA, 0x55, CMD_HB, 1, 0, CMD_HB ^ 1};
    uint8_t cmd = 0;
    for (unsigned i = 0; i < sizeof(bad); ++i) assert(!parse_frame(bad[i], &cmd));
    send_ack(CMD_HB);
    send_ack(0x01);
    assert(writes == 1 && pending_len == 6 && pending[4] == CMD_HB);
#endif
    event.event = UART_EVENT_TX_DATA_EMPTY;
    uart0_callback(&event);
    assert(s_tx_busy);
    event.event = UART_EVENT_TX_COMPLETE;
    uart0_callback(&event);
    assert(!s_tx_busy);
    puts("Standalone ACK buffer ownership, command length and RX capacity: OK");
    return 0;
}
