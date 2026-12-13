/* Minimal process startup for linking straight against msvcrt.dll */
/* SPDX-License-Identifier: BSD-2-Clause - written for this repository, not part of gps-sdr-sim */
#include <stdlib.h>
#include <math.h>
int _fltused = 0;
double round(double x) { return x < 0 ? -floor(-x + 0.5) : floor(x + 0.5); }
typedef struct { int newmode; } _startupinfo;
__declspec(dllimport) int __getmainargs(int *, char ***, char ***, int, _startupinfo *);
__declspec(dllimport) int _setmode(int, int);
int main(int, char **);
void mainCRTStartup(void)
{
    int argc; char **argv, **envp; _startupinfo si = {0};
    __getmainargs(&argc, &argv, &envp, 0, &si);
    exit(main(argc, argv));
}
