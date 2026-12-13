#pragma once
#include <stddef.h>
#include <stdarg.h>
/* msvcrt.dll x64 FILE layout (48 bytes) */
typedef struct _iobuf { char *_ptr; int _cnt; char *_base; int _flag; int _file;
                        int _charbuf; int _bufsiz; char *_tmpfname; } FILE;
__declspec(dllimport) FILE *__iob_func(void);
#define stdin  (&__iob_func()[0])
#define stdout (&__iob_func()[1])
#define stderr (&__iob_func()[2])
#define EOF (-1)
__declspec(dllimport) FILE *fopen(const char *, const char *);
__declspec(dllimport) int fclose(FILE *);
__declspec(dllimport) int fflush(FILE *);
__declspec(dllimport) char *fgets(char *, int, FILE *);
__declspec(dllimport) int fputc(int, FILE *);
__declspec(dllimport) size_t fwrite(const void *, size_t, size_t, FILE *);
__declspec(dllimport) int printf(const char *, ...);
__declspec(dllimport) int fprintf(FILE *, const char *, ...);
__declspec(dllimport) int sscanf(const char *, const char *, ...);
__declspec(dllimport) int sprintf(char *, const char *, ...);
