#ifndef CONFIG_H
#define CONFIG_H
#include <stdint.h>
#define FRAME_LEN    6
#define SYNC_BYTE    0xA5
#define RAW_MAX      4095
#define T_NUM        10
#define T_DEN        16
#define T_OFFSET     500
#define T_MIN        (-400)
#define T_MAX        1250
#define EWMA_DEN     4
#define T_ON         900
#define T_OFF        850
#define STALE_MAX    3
typedef struct { int32_t filt; int32_t alarm; uint32_t stale; int32_t fault; } tmon_t;
#endif
