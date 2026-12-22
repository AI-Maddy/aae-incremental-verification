/* Independent system-level oracle 3: Frama-C Eva abstract interpretation (no CBMC, no contracts), Q1-Q5.
   Q6 (filter unchanged on a bad frame) relates the state before and after the call; Eva's non-relational domains
   cannot decide it without enumerating every filter value (about 100 s per candidate), so Q6 is left to oracles 1 and 2. */
#include "config.h"
#include "__fc_builtin.h"
void tmon_step(tmon_t*,const uint8_t*);
void main(void) {
  uint8_t f[6]; for (int k = 0; k < 6; k++) f[k] = Frama_C_interval(0, 255);
  tmon_t s; s.filt = Frama_C_interval(-400, 1250); s.alarm = Frama_C_interval(0, 1);
  s.stale = Frama_C_unsigned_int_interval(0, 3); s.fault = Frama_C_interval(-2147483647-1, 2147483647);
  //@ split s.alarm;
  //@ split s.stale;
  tmon_step(&s, f);
  //@ assert Q1: -400 <= s.filt && s.filt <= 1250;
  //@ assert Q2: s.alarm == 0 || s.alarm == 1;
  //@ assert Q3: s.stale <= 3 && ((s.fault == 1) <==> (s.stale == 3));
  //@ assert Q4: s.fault != 1 || s.alarm == 1;
  //@ assert Q5: s.filt < 900 || s.alarm == 1;
}
