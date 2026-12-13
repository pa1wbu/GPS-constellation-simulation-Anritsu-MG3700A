#pragma once
typedef long long time_t;        /* 64-bit: use the explicit _time64 API */
typedef long clock_t;
#define CLOCKS_PER_SEC 1000
struct tm { int tm_sec, tm_min, tm_hour, tm_mday, tm_mon, tm_year, tm_wday, tm_yday, tm_isdst; };
__declspec(dllimport) time_t _time64(time_t *);
__declspec(dllimport) struct tm *_gmtime64(const time_t *);
__declspec(dllimport) clock_t clock(void);
#define time(t) _time64(t)
#define gmtime(t) _gmtime64(t)
