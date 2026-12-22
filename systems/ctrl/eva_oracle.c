/* Independent system-level oracle 3: Frama-C Eva abstract interpretation (no CBMC, no contracts), R1-R5. prev is enumerated so that the relational R4 is decided. */
#include "config.h"
#include "__fc_builtin.h"
int32_t control_step(const int32_t*,int32_t,int32_t*,int32_t,ring_t*);
void main(void) {
  for (int32_t prev = 0; prev <= 400; prev++) {
   for (int32_t m0 = 0; m0 <= 2; m0++) {
    int32_t s[4]; for (int k = 0; k < 4; k++) s[k] = Frama_C_interval(-1000, 1000);
    int32_t mode = m0;
    int32_t fsel = Frama_C_interval(0, 2); int32_t fault;
    if (fsel == 0) fault = 0; else if (fsel == 1) fault = Frama_C_interval(1, 2147483647); else fault = Frama_C_interval(-2147483647-1, -1);
    ring_t log; log.idx = Frama_C_unsigned_int_interval(0, 7);
    //@ split fsel;
    int32_t out = control_step(s, prev, &mode, fault, &log);
    //@ assert R1: 0 <= out && out <= 400;
    //@ assert R2: !(mode == 2 || fault != 0) || out == 0;
    //@ assert R3: m0 != 2 || mode == 2;
    //@ assert R4: mode != 1 || (out - prev <= 20 && prev - out <= 20);
    //@ assert R5: 0 <= mode && mode <= 2 && log.idx < 8;
   }
  }
}
