/* Independent system-level oracle: whole program, no contracts, fixed requirement literals Q1-Q6. */
#include "config.h"
void tmon_step(tmon_t*,const uint8_t*);
int32_t nondet_i32(void); uint32_t nondet_u32(void); uint8_t nondet_u8(void);
int main(void) {
  uint8_t f[6]; for (int k = 0; k < 6; k++) f[k] = nondet_u8();
  tmon_t s; s.filt = nondet_i32(); __CPROVER_assume(-400 <= s.filt && s.filt <= 1250);
  s.alarm = nondet_i32(); __CPROVER_assume(s.alarm == 0 || s.alarm == 1);
  s.stale = nondet_u32(); __CPROVER_assume(s.stale <= 3); s.fault = nondet_i32();
  int32_t f0 = s.filt;
  tmon_step(&s, f);
  __CPROVER_assert(-400 <= s.filt && s.filt <= 1250, "Q1 filtered range");
  __CPROVER_assert(s.alarm == 0 || s.alarm == 1, "Q2 alarm boolean");
  __CPROVER_assert(s.stale <= 3 && (s.fault == 1) == (s.stale == 3), "Q3 fault after 3 bad frames");
  __CPROVER_assert(s.fault != 1 || s.alarm == 1, "Q4 fault => alarm");
  __CPROVER_assert(s.filt < 900 || s.alarm == 1, "Q5 hot => alarm");
  __CPROVER_assert(s.stale == 0 || s.filt == f0, "Q6 bad frame keeps filter");
  return 0;
}
