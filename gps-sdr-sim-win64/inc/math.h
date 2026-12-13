#pragma once
__declspec(dllimport) double sin(double);
__declspec(dllimport) double cos(double);
__declspec(dllimport) double sqrt(double);
__declspec(dllimport) double atan2(double, double);
__declspec(dllimport) double floor(double);
__declspec(dllimport) double pow(double, double);
__declspec(dllimport) double fabs(double);
double round(double);            /* not in msvcrt.dll: supplied in winstub.c */
#define M_PI 3.14159265358979323846
