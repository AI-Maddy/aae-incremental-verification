#include "config.h"
uint8_t checksum(const uint8_t*,int32_t); int32_t frame_ok(const uint8_t*); int32_t raw_temp(const uint8_t*);
int32_t to_decic(int32_t); int32_t sat_temp(int32_t); int32_t decode(const uint8_t*,int32_t*);
int32_t ewma(int32_t,int32_t); int32_t alarm_next(int32_t,int32_t); uint32_t stale_next(uint32_t,int32_t); void tmon_step(tmon_t*,const uint8_t*);
void h_checksum(void){ const uint8_t *b; int32_t n; checksum(b,n); }
void h_frame_ok(void){ const uint8_t *f; frame_ok(f); }
void h_raw_temp(void){ const uint8_t *f; raw_temp(f); }
void h_to_decic(void){ int32_t a; to_decic(a); }
void h_sat_temp(void){ int32_t a; sat_temp(a); }
void h_decode(void){ const uint8_t *f; int32_t *o; decode(f,o); }
void h_ewma(void){ int32_t a,b; ewma(a,b); }
void h_alarm_next(void){ int32_t a,b; alarm_next(a,b); }
void h_stale_next(void){ uint32_t a; int32_t b; stale_next(a,b); }
void h_tmon_step(void){ tmon_t *s; const uint8_t *f; tmon_step(s,f); }
