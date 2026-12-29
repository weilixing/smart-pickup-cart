#pragma once
/* Test double for the FSP API; no MCU registers or device access. */
#include <stdbool.h>
#include <stdint.h>
typedef int fsp_err_t;
typedef struct { int unused; } sci_b_baud_setting_t;
typedef struct { int event; uint32_t data; } uart_callback_args_t;
enum {
    FSP_SUCCESS = 0, FSP_ERR_IN_USE = 1, FSP_ERR_NOT_OPEN = 2,
    UART_EVENT_RX_CHAR = 10, UART_EVENT_RX_COMPLETE = 11,
    UART_EVENT_TX_COMPLETE = 12, UART_EVENT_TX_DATA_EMPTY = 13
};
extern int g_uart0_ctrl, g_uart0_cfg;
fsp_err_t R_SCI_B_UART_Open(int *, const int *);
fsp_err_t R_SCI_B_UART_BaudCalculate(uint32_t, bool, uint32_t, sci_b_baud_setting_t *);
fsp_err_t R_SCI_B_UART_BaudSet(int *, const sci_b_baud_setting_t *);
fsp_err_t R_SCI_B_UART_Read(int *, uint8_t *, uint32_t);
fsp_err_t R_SCI_B_UART_Write(int *, const uint8_t *, uint32_t);
void uart0_callback(uart_callback_args_t *);
