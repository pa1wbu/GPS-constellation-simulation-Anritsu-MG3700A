#pragma once
#include <stddef.h>
__declspec(dllimport) void *calloc(size_t, size_t);
__declspec(dllimport) void *malloc(size_t);
__declspec(dllimport) void free(void *);
__declspec(dllimport) __attribute__((noreturn)) void exit(int);
__declspec(dllimport) double strtod(const char *, char **);
__declspec(dllimport) long strtol(const char *, char **, int);
__declspec(dllimport) double atof(const char *);
__declspec(dllimport) int atoi(const char *);
