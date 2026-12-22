#include "config.h"

uint8_t checksum(const uint8_t *b, int32_t n)
__CPROVER_requires(0 < n && n <= FRAME_LEN && __CPROVER_is_fresh(b, n))
__CPROVER_assigns()
__CPROVER_ensures(__CPROVER_return_value <= 255)
{
  uint8_t x = 0;
  for (int32_t i = 0; i < n; i++)
  __CPROVER_assigns(i, x)
  __CPROVER_loop_invariant(0 <= i && i <= n)
  __CPROVER_decreases(n - i)
  {
    x = (uint8_t)(x ^ b[i]);
  }
  return x;
}

int32_t frame_ok(const uint8_t *f)
__CPROVER_requires(__CPROVER_is_fresh(f, FRAME_LEN))
__CPROVER_assigns()
__CPROVER_ensures(__CPROVER_return_value == 0 || __CPROVER_return_value == 1)
{
  if (f[0] != SYNC_BYTE) return 0;
  return checksum(f, FRAME_LEN - 1) == f[FRAME_LEN - 1];
}

int32_t raw_temp(const uint8_t *f)
__CPROVER_requires(__CPROVER_is_fresh(f, FRAME_LEN))
__CPROVER_assigns()
__CPROVER_ensures(0 <= __CPROVER_return_value && __CPROVER_return_value <= RAW_MAX)
{
  return ((int32_t)(f[1] & 0x0F) << 8) | (int32_t)f[2];
}

int32_t to_decic(int32_t raw)
__CPROVER_requires(0 <= raw && raw <= RAW_MAX)
__CPROVER_assigns()
__CPROVER_ensures(-T_OFFSET <= __CPROVER_return_value && __CPROVER_return_value <= (RAW_MAX * T_NUM) / T_DEN - T_OFFSET)
{
  return (raw * T_NUM) / T_DEN - T_OFFSET;
}

int32_t sat_temp(int32_t t)
__CPROVER_assigns()
__CPROVER_ensures(T_MIN <= __CPROVER_return_value && __CPROVER_return_value <= T_MAX)
__CPROVER_ensures((T_MIN <= t && t <= T_MAX) ==> __CPROVER_return_value == t)
{
  if (t < T_MIN) return T_MIN;
  if (t > T_MAX) return T_MAX;
  return t;
}

int32_t decode(const uint8_t *f, int32_t *out)
__CPROVER_requires(__CPROVER_is_fresh(f, FRAME_LEN) && __CPROVER_is_fresh(out, sizeof(int32_t)))
__CPROVER_assigns(*out)
__CPROVER_ensures(__CPROVER_return_value == 0 || __CPROVER_return_value == 1)
__CPROVER_ensures(__CPROVER_return_value == 1 ==> (T_MIN <= *out && *out <= T_MAX))
{
  if (!frame_ok(f)) return 0;
  *out = sat_temp(to_decic(raw_temp(f)));
  return 1;
}

int32_t ewma(int32_t prev, int32_t x)
__CPROVER_requires(T_MIN <= prev && prev <= T_MAX && T_MIN <= x && x <= T_MAX)
__CPROVER_assigns()
__CPROVER_ensures(T_MIN <= __CPROVER_return_value && __CPROVER_return_value <= T_MAX)
__CPROVER_ensures((prev <= x ==> (prev <= __CPROVER_return_value && __CPROVER_return_value <= x)) && (x <= prev ==> (x <= __CPROVER_return_value && __CPROVER_return_value <= prev)))
{
  return prev + (x - prev) / EWMA_DEN;
}

int32_t alarm_next(int32_t alarm, int32_t t)
__CPROVER_requires((alarm == 0 || alarm == 1) && T_MIN <= t && t <= T_MAX)
__CPROVER_assigns()
__CPROVER_ensures(__CPROVER_return_value == 0 || __CPROVER_return_value == 1)
__CPROVER_ensures(t >= T_ON ==> __CPROVER_return_value == 1)
__CPROVER_ensures(t < T_OFF ==> __CPROVER_return_value == 0)
__CPROVER_ensures((T_OFF <= t && t < T_ON) ==> __CPROVER_return_value == alarm)
{
  if (t >= T_ON) return 1;
  if (t < T_OFF) return 0;
  return alarm;
}

uint32_t stale_next(uint32_t cnt, int32_t ok)
__CPROVER_requires(cnt <= STALE_MAX)
__CPROVER_assigns()
__CPROVER_ensures(__CPROVER_return_value <= STALE_MAX)
__CPROVER_ensures(ok != 0 ==> __CPROVER_return_value == 0)
__CPROVER_ensures((ok == 0 && cnt < STALE_MAX) ==> __CPROVER_return_value == cnt + 1)
__CPROVER_ensures((ok == 0 && cnt == STALE_MAX) ==> __CPROVER_return_value == STALE_MAX)
{
  if (ok) return 0;
  if (cnt < STALE_MAX) return cnt + 1;
  return STALE_MAX;
}

void tmon_step(tmon_t *s, const uint8_t *f)
__CPROVER_requires(__CPROVER_is_fresh(s, sizeof(tmon_t)) && __CPROVER_is_fresh(f, 6))
__CPROVER_requires(-400 <= s->filt && s->filt <= 1250 && (s->alarm == 0 || s->alarm == 1) && s->stale <= 3)
__CPROVER_assigns(s->filt, s->alarm, s->stale, s->fault)
__CPROVER_ensures(-400 <= s->filt && s->filt <= 1250)
__CPROVER_ensures(s->alarm == 0 || s->alarm == 1)
__CPROVER_ensures(s->stale <= 3 && (s->fault == 1) == (s->stale == 3))
__CPROVER_ensures(s->fault == 1 ==> s->alarm == 1)
__CPROVER_ensures(s->filt >= 900 ==> s->alarm == 1)
__CPROVER_ensures(s->stale != 0 ==> s->filt == __CPROVER_old(s->filt))
{
  int32_t t = 0;
  int32_t ok = decode(f, &t);
  s->stale = stale_next(s->stale, ok);
  if (ok) s->filt = ewma(s->filt, t);
  s->fault = (s->stale == STALE_MAX);
  s->alarm = s->fault ? 1 : alarm_next(s->alarm, s->filt);
}
