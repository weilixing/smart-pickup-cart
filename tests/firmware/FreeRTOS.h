#pragma once
/* Host-only configuration for the explicitly enabled 1 ms timebase. */
#include <stdint.h>
#ifndef configTICK_RATE_HZ
#define configTICK_RATE_HZ 1000u
#endif
typedef uint32_t TickType_t;
