#include "motor.h"
#include "app_config.h"
#include "board_hal.h"
#include <math.h>
#include <stdbool.h>

#ifndef M_PI
#define M_PI 3.14159265358979323846
#endif

typedef struct {
    float target[4]; /* FL FR RL RR，mm/s */
    float cmd[4];
    float integ[4];
    int32_t last_enc_l;
    int32_t last_enc_r;
    float x_mm;
    float y_mm;
    float theta_rad;
    float vx_mm_s;
    float vy_mm_s;
    float w_rad_s;
    bool estop;
} motor_t;

static motor_t g;

void motor_init(void)
{
    g = (motor_t){0};
    g.last_enc_l = board_encoder_left();
    g.last_enc_r = board_encoder_right();
}

void motor_estop(void)
{
    g.estop = true;
    for (int i = 0; i < 4; i++) {
        g.target[i] = g.cmd[i] = g.integ[i] = 0;
    }
    board_motor_set_duty4(0, 0, 0, 0);
}

void motor_clear_estop(void)
{
    g.estop = false;
}

void motor_set_target(int16_t vx_mm_s, int16_t vy_mm_s, int16_t wz_mrad_s)
{
    if (g.estop) {
        return;
    }
    if (vx_mm_s > MAX_LINEAR_MM_S) vx_mm_s = MAX_LINEAR_MM_S;
    if (vx_mm_s < -MAX_LINEAR_MM_S) vx_mm_s = (int16_t)-MAX_LINEAR_MM_S;
    if (vy_mm_s > MAX_LINEAR_MM_S) vy_mm_s = MAX_LINEAR_MM_S;
    if (vy_mm_s < -MAX_LINEAR_MM_S) vy_mm_s = (int16_t)-MAX_LINEAR_MM_S;
    if (wz_mrad_s > MAX_ANGULAR_MRAD_S) wz_mrad_s = MAX_ANGULAR_MRAD_S;
    if (wz_mrad_s < -MAX_ANGULAR_MRAD_S) wz_mrad_s = (int16_t)-MAX_ANGULAR_MRAD_S;

    /* 麦轮逆解（辊子：FL/RR 一组，FR/RL 一组）。单位 mm/s。 */
    float vx = (float)vx_mm_s;
    float vy = (float)vy_mm_s;
    float w = (float)wz_mrad_s / 1000.0f;
    float r = 0.5f * (WHEELBASE_MM + WHEEL_TRACK_MM);
    g.target[0] = vx - vy - w * r; /* FL */
    g.target[1] = vx + vy + w * r; /* FR */
    g.target[2] = vx + vy - w * r; /* RL */
    g.target[3] = vx - vy + w * r; /* RR */
}

static float clampf(float x, float lo, float hi)
{
    if (x < lo) return lo;
    if (x > hi) return hi;
    return x;
}

static float ramp_toward(float cur, float tgt, float max_delta)
{
    float d = tgt - cur;
    if (d > max_delta) d = max_delta;
    if (d < -max_delta) d = -max_delta;
    return cur + d;
}

void motor_update_1khz(void)
{
    const float dt = 1.0f / (float)MOTOR_CTRL_HZ;
    int32_t el = board_encoder_left();
    int32_t er = board_encoder_right();
    /* 计数器跨过 INT32_MAX 时使用模 2^32 的最短增量。 */
    int32_t dl = (int32_t)((uint32_t)el - (uint32_t)g.last_enc_l);
    int32_t dr = (int32_t)((uint32_t)er - (uint32_t)g.last_enc_r);
    g.last_enc_l = el;
    g.last_enc_r = er;

    float dist_l = ((float)dl / TICKS_PER_METER) * 1000.0f; /* mm */
    float dist_r = ((float)dr / TICKS_PER_METER) * 1000.0f;
    float dist = 0.5f * (dist_l + dist_r);
    float dtheta = (dist_r - dist_l) / WHEEL_TRACK_MM;

    g.theta_rad += dtheta;
    g.x_mm += dist * cosf(g.theta_rad);
    g.y_mm += dist * sinf(g.theta_rad);
    g.vx_mm_s = dist / dt;
    g.vy_mm_s = 0.0f; /* 四编码器到位后再用麦轮正解填横移 */
    g.w_rad_s = dtheta / dt;

    if (g.estop) {
        return; /* motor_estop 已直接写入零占空比 */
    }

    float max_dv = ACCEL_MM_S2 * dt;
    int16_t duty[4];
    const float kp = 0.8f;
    const float ki = 0.15f;
    float meas[4] = {dist_l / dt, dist_r / dt, dist_l / dt, dist_r / dt};

    for (int i = 0; i < 4; i++) {
        g.cmd[i] = ramp_toward(g.cmd[i], g.target[i], max_dv);
        float err = g.cmd[i] - meas[i];
        g.integ[i] = clampf(g.integ[i] + err * dt, -500.0f, 500.0f);
        float d = kp * err + ki * g.integ[i] + g.cmd[i] * 1.5f;
        duty[i] = (int16_t)clampf(d, -1000.0f, 1000.0f);
    }

    board_motor_set_duty4(duty[0], duty[1], duty[2], duty[3]);
}

static int32_t odom_i32(float value)
{
    if (value >= (float)INT32_MAX) return INT32_MAX;
    if (value <= (float)INT32_MIN) return INT32_MIN;
    return (int32_t)value;
}

void motor_get_odom(proto_odom_t *out)
{
    out->x_mm = odom_i32(g.x_mm);
    out->y_mm = odom_i32(g.y_mm);
    out->theta_mrad = odom_i32(g.theta_rad * 1000.0f);
    out->vx_mm_s = (int16_t)clampf(g.vx_mm_s, INT16_MIN, INT16_MAX);
    out->vy_mm_s = (int16_t)clampf(g.vy_mm_s, INT16_MIN, INT16_MAX);
    out->w_mrad_s = (int16_t)clampf(g.w_rad_s * 1000.0f, INT16_MIN, INT16_MAX);
}
