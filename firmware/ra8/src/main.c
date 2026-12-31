#include "app.h"

/*
 * e2 studio 工程里：
 * 1) 用 FSP 配置时钟、GPT/PWM、ADC、UART、ICU 等
 * 2) 只选一种 HAL。逐飞板用 board_hal_fsp.c，按 README 适配时钟及执行器。
 * 3) 添加 include/ 及业务源文件，不要同时编译 stub 和 FSP 实现。
 * 4) FreeRTOS 工程排除此文件。调度器启动后由同一任务调用 app_init 和 app_loop。
 *
 * 此入口用于无板构建或已适配独立时基的裸机工程。
 * FreeRTOS 的任务循环应有界让出 CPU，不可直接复用下方忙循环。
 */

int main(void)
{
    app_init();
    for (;;) {
        app_loop();
    }
    return 0;
}
