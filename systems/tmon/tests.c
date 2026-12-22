/* Project test suite used by the Tests-only policy: 100 seeded random requirement checks (different seed, 0.05% of the oracle budget). */
#include <stdio.h>
#include <stdlib.h>
#include "config.h"
void tmon_step(tmon_t*,const uint8_t*);
static int32_t pick(int32_t lo, int32_t hi) {
  int r = rand() % 8;
  if (r == 0) return lo; if (r == 1) return hi; if (r == 2) return lo + 1; if (r == 3) return hi - 1;
  return lo + (int32_t)(((int64_t)rand() * 7919 + rand()) % ((int64_t)hi - lo + 1));
}
int main(void) {
  srand(777);
  for (long n = 0; n < 100; n++) {
    uint8_t *f = malloc(6);
    for (int k = 0; k < 6; k++) f[k] = (uint8_t)pick(0, 255);
    int kind = rand() % 4;
    if (kind != 0) {               /* 3 of 4 frames are well formed */
      f[0] = 0xA5;
      int32_t raw = pick(0, 4095);
      if (kind == 2) raw = pick(2160, 2240);   /* around the 85-90 degree alarm band */
      f[1] = (uint8_t)((f[1] & 0xF0) | (raw >> 8)); f[2] = (uint8_t)(raw & 0xFF);
      uint8_t x = 0; for (int k = 0; k < 5; k++) x ^= f[k];
      f[5] = x;
    }
    tmon_t s; s.filt = pick(-400, 1250); s.alarm = pick(0, 1); s.stale = (uint32_t)pick(0, 3); s.fault = pick(-2, 2);
    int32_t f0 = s.filt;
    tmon_step(&s, f);
    int ok = -400 <= s.filt && s.filt <= 1250 && (s.alarm == 0 || s.alarm == 1) && s.stale <= 3
      && ((s.fault == 1) == (s.stale == 3)) && (s.fault != 1 || s.alarm == 1) && (s.filt < 900 || s.alarm == 1)
      && (s.stale == 0 || s.filt == f0);
    free(f);
    if (!ok) { printf("VIOLATION n=%ld filt=%d alarm=%d stale=%u fault=%d f0=%d\n", n, s.filt, s.alarm, s.stale, s.fault, f0); return 1; }
  }
  printf("PASS\n"); return 0;
}
