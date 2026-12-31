#pragma once
#include <stddef.h>
#include "hal_data.h"

/* Host-only stand-ins for the standalone FreeRTOS UART examples. */
#define BSP_IO_PORT_01_PIN_10 10
#define BSP_IO_LEVEL_HIGH 1
#define BSP_IO_LEVEL_LOW 0
#define FSP_PARAMETER_NOT_USED(x) ((void)(x))
#define pdMS_TO_TICKS(ms) (ms)
static inline void R_BSP_PinAccessEnable(void) {}
static inline void R_BSP_PinWrite(unsigned pin, unsigned level)
{ (void)pin; (void)level; }
static inline void vTaskDelay(unsigned ticks) { (void)ticks; }
