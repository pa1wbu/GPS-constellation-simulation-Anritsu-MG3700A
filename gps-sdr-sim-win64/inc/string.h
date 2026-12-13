#pragma once
#include <stddef.h>
__declspec(dllimport) char *strchr(const char *, int);
__declspec(dllimport) char *strcpy(char *, const char *);
__declspec(dllimport) int strcmp(const char *, const char *);
__declspec(dllimport) int strncmp(const char *, const char *, size_t);
__declspec(dllimport) char *strncpy(char *, const char *, size_t);
__declspec(dllimport) char *strtok(char *, const char *);
__declspec(dllimport) size_t strlen(const char *);
__declspec(dllimport) void *memset(void *, int, size_t);
__declspec(dllimport) void *memcpy(void *, const void *, size_t);
