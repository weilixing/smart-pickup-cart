#include "app.h"
#include "app_config.h"
#include "board_hal.h"
#include "comm.h"
#include "motor.h"
#include "line_follow.h"
#include "obstacle.h"
#include "arm.h"
#include "voice.h"

#include <stdbool.h>

static uint32_t g_last_1khz;
static uint32_t g_last_line;
static uint32_t g_last_obs;
static uint32_t g_last_odom_tx;
static uint32_t g_last_line_tx;
static uint32_t g_last_obs_tx;
static uint32_t g_last_arm_tx;
static uint8_t g_pending_voice_done;
static bool g_line_active;

void app_init(void)
{
    board_init();
    motor_init();
    motor_estop();
    g_line_active = false;
    line_init();
    obstacle_init();
    arm_init();
    voice_init();
    comm_init();
    g_pending_voice_done = 0xFF;

    uint32_t now = board_millis();
    g_last_1khz = now;
    g_last_line = now;
    g_last_obs = now;
    g_last_odom_tx = now;
    g_last_line_tx = now;
    g_last_obs_tx = now;
    g_last_arm_tx = now;
}

void app_loop(void)
{
    board_host_uart_poll();
    comm_poll_rx();
    const host_cmd_t *cmd = comm_cmd();
    uint32_t now = board_millis();
    bool estop = comm_take_estop();
    if (estop) {
        motor_estop();
        arm_cancel();
        comm_clear_arm_req();
    }
    bool line_active = !estop && cmd->mode == 2u;
    if (line_active && !g_line_active) {
        line_init();
        obstacle_init();
    }
    if (line_active && (!g_line_active || (now - g_last_line) >= (1000u / LINE_CTRL_HZ))) {
        g_last_line = now;
        line_update();
    }
    if (line_active && (!g_line_active || (now - g_last_obs) >= (1000u / OBSTACLE_CTRL_HZ))) {
        g_last_obs = now;
        obstacle_update();
    }
    g_line_active = line_active;

    if (cmd->arm_seq_req != 0xFF) {
        if (cmd->mode != 3u && !arm_busy()) arm_request_seq(cmd->arm_seq_req);
        comm_clear_arm_req();
    }
    if (cmd->voice_index_req != 0xFF) {
        voice_play_index(cmd->voice_index_req);
        comm_clear_voice_req();
    }

    if ((now - g_last_1khz) >= (1000u / MOTOR_CTRL_HZ)) {
        g_last_1khz = now;

        int16_t vx = 0;
        int16_t vy = 0;
        int16_t wz = 0;
        if (!estop && cmd->mode == 1u && cmd->velocity_valid) {
            vx = cmd->cmd_vx_mm_s;
            vy = cmd->cmd_vy_mm_s;
            wz = cmd->cmd_wz_mrad_s;
        } else if (line_active && line_on_line()) {
            line_get_cmd(&vx, &wz);
            obstacle_apply(&vx, &wz);
        }

        /* 零速、停车、失联、丢线或避障停车均清空斜坡和积分。 */
        if (!vx && !vy && !wz) {
            motor_estop();
        } else {
            motor_clear_estop();
            motor_set_target(vx, vy, wz);
        }
        motor_update_1khz();
    }

    arm_update();
    voice_update();

    /* 一次性完成事件优先于可被下一周期替代的遥测；队列满时保留重试。 */
    if (g_pending_voice_done == 0xFF) {
        g_pending_voice_done = voice_last_done_index();
    }
    if (g_pending_voice_done != 0xFF && comm_send_voice_done(g_pending_voice_done)) {
        g_pending_voice_done = 0xFF;
    }

    if ((now - g_last_odom_tx) >= (1000u / TELEMETRY_ODOM_HZ)) {
        g_last_odom_tx = now;
        proto_odom_t o;
        motor_get_odom(&o);
        comm_send_odom(&o);
    }
    if ((now - g_last_line_tx) >= (1000u / TELEMETRY_LINE_HZ)) {
        g_last_line_tx = now;
        proto_line_t l;
        line_get_status(&l);
        comm_send_line(&l);
    }
    if ((now - g_last_obs_tx) >= (1000u / TELEMETRY_OBS_HZ)) {
        g_last_obs_tx = now;
        proto_obstacle_t o;
        obstacle_get_status(&o);
        comm_send_obstacle(&o);
    }
    if ((now - g_last_arm_tx) >= 50u) {
        g_last_arm_tx = now;
        proto_arm_state_t a;
        arm_get_state(&a);
        comm_send_arm_state(&a);
    }

}
