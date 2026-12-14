/* HS's lockstep harness for an IEC 61131-3 program compiled by matiec (iec2c).
 *
 * Compiled together with iec2c's output for one program. It gives each located variable (%IX, %QX, %IW, %MW, ...)
 * its storage, then answers on stdin/stdout, one line per exchange, so a plant model can run the PLC in simulated
 * time:
 *
 *   S <t_ns> NAME=value ...   set the named located variables, then run task ticks until the PLC clock reaches t_ns;
 *                             answers "O NAME=value ..." with every %Q and %M variable
 *   P                         power cut: the PLC restarts from cold; %M variables are kept (a latched area), all else
 *                             starts over; answers "O ..." as above
 *   Q                         quit
 *
 * NAME is the location without its leading underscores (IX0_0, QX0_1, IW0, MW10). Values travel as decimal numbers.
 */
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <math.h>
#include <stdarg.h>
#include "iec_std_lib.h"

/* matiec's standard library declares these and leaves them to the runtime (REAL_TO_INT rounds with fmod; SQRT,
   EXPT, the trigonometric functions and the string conversions call the rest) */
double iec_lib_fmod(double x, double y) { return fmod(x, y); }
double iec_lib_pow(double x, double y) { return pow(x, y); }
double iec_lib_sqrt(double x) { return sqrt(x); }
double iec_lib_exp(double x) { return exp(x); }
double iec_lib_log(double x) { return log(x); }
double iec_lib_log10(double x) { return log10(x); }
double iec_lib_sin(double x) { return sin(x); }
double iec_lib_cos(double x) { return cos(x); }
double iec_lib_tan(double x) { return tan(x); }
double iec_lib_asin(double x) { return asin(x); }
double iec_lib_acos(double x) { return acos(x); }
double iec_lib_atan(double x) { return atan(x); }
double iec_lib_strtod(const char *nptr, char **endptr) { return strtod(nptr, endptr); }
float iec_lib_strtof(const char *nptr, char **endptr) { return strtof(nptr, endptr); }
int iec_lib_snprintf(char *s, size_t n, const char *f, ...) { va_list ap; va_start(ap, f); int r = vsnprintf(s, n, f, ap); va_end(ap); return r; }

TIME __CURRENT_TIME;
extern unsigned long long common_ticktime__;
void config_init__(void);
void config_run__(unsigned long tick);

enum { K_BOOL = 1, K_SINT, K_INT, K_DINT, K_LINT, K_USINT, K_UINT, K_UDINT, K_ULINT, K_BYTE, K_WORD, K_DWORD,
       K_LWORD, K_REAL, K_LREAL };
#define KIND_BOOL K_BOOL
#define KIND_SINT K_SINT
#define KIND_INT K_INT
#define KIND_DINT K_DINT
#define KIND_LINT K_LINT
#define KIND_USINT K_USINT
#define KIND_UINT K_UINT
#define KIND_UDINT K_UDINT
#define KIND_ULINT K_ULINT
#define KIND_BYTE K_BYTE
#define KIND_WORD K_WORD
#define KIND_DWORD K_DWORD
#define KIND_LWORD K_LWORD
#define KIND_REAL K_REAL
#define KIND_LREAL K_LREAL

#define __LOCATED_VAR(type, name, ...) type name##_store; type *name = &name##_store;
#include "LOCATED_VARIABLES.h"
#undef __LOCATED_VAR

typedef struct { const char *name; int kind; void *p; } loc_t;
#define __LOCATED_VAR(type, name, ...) {#name, KIND_##type, &name##_store},
static loc_t LOCS[] = {
#include "LOCATED_VARIABLES.h"
    {NULL, 0, NULL}};
#undef __LOCATED_VAR

static const char *bare(const char *n) { while (*n == '_') n++; return n; }

static void put(loc_t *l, double v) {
    switch (l->kind) {
    case K_BOOL: *(BOOL *)l->p = v != 0; break;
    case K_SINT: *(SINT *)l->p = (SINT)v; break;
    case K_INT: *(INT *)l->p = (INT)v; break;
    case K_DINT: *(DINT *)l->p = (DINT)v; break;
    case K_LINT: *(LINT *)l->p = (LINT)v; break;
    case K_USINT: *(USINT *)l->p = (USINT)v; break;
    case K_UINT: *(UINT *)l->p = (UINT)v; break;
    case K_UDINT: *(UDINT *)l->p = (UDINT)v; break;
    case K_ULINT: *(ULINT *)l->p = (ULINT)v; break;
    case K_BYTE: *(BYTE *)l->p = (BYTE)v; break;
    case K_WORD: *(WORD *)l->p = (WORD)v; break;
    case K_DWORD: *(DWORD *)l->p = (DWORD)v; break;
    case K_LWORD: *(LWORD *)l->p = (LWORD)v; break;
    case K_REAL: *(REAL *)l->p = (REAL)v; break;
    case K_LREAL: *(LREAL *)l->p = (LREAL)v; break;
    }
}

static double get(loc_t *l) {
    switch (l->kind) {
    case K_BOOL: return *(BOOL *)l->p ? 1 : 0;
    case K_SINT: return *(SINT *)l->p;
    case K_INT: return *(INT *)l->p;
    case K_DINT: return *(DINT *)l->p;
    case K_LINT: return (double)*(LINT *)l->p;
    case K_USINT: return *(USINT *)l->p;
    case K_UINT: return *(UINT *)l->p;
    case K_UDINT: return *(UDINT *)l->p;
    case K_ULINT: return (double)*(ULINT *)l->p;
    case K_BYTE: return *(BYTE *)l->p;
    case K_WORD: return *(WORD *)l->p;
    case K_DWORD: return *(DWORD *)l->p;
    case K_LWORD: return (double)*(LWORD *)l->p;
    case K_REAL: return *(REAL *)l->p;
    case K_LREAL: return *(LREAL *)l->p;
    }
    return 0;
}

static void answer(void) {
    fputc('O', stdout);
    for (loc_t *l = LOCS; l->name; l++) {
        const char *n = bare(l->name);
        if (n[0] == 'Q' || n[0] == 'M') printf(" %s=%.9g", n, get(l));
    }
    fputc('\n', stdout);
    fflush(stdout);
}

static unsigned long long plc_ns = 0;
static unsigned long tick = 0;

static void cold_start(void) {
    double kept[sizeof(LOCS) / sizeof(LOCS[0])];
    for (int i = 0; LOCS[i].name; i++) kept[i] = get(&LOCS[i]);
    config_init__();   /* sets every variable, located ones included, to its declared initial value */
    for (int i = 0; LOCS[i].name; i++) {
        const char *n = bare(LOCS[i].name);
        if (n[0] == 'M') put(&LOCS[i], kept[i]);              /* the latched area survives */
        else if (n[0] == 'I') put(&LOCS[i], kept[i]);         /* inputs are the plant's, not the PLC's */
        else if (n[0] == 'Q') put(&LOCS[i], 0);               /* outputs drop with the supply */
    }
    tick = 0;
}

int main(void) {
    static char line[1 << 16];
    for (int i = 0; LOCS[i].name; i++) put(&LOCS[i], 0);
    cold_start();
    while (fgets(line, sizeof line, stdin)) {
        if (line[0] == 'Q') break;
        if (line[0] == 'P') { cold_start(); answer(); continue; }
        if (line[0] != 'S') continue;
        char *save = NULL;
        char *tok = strtok_r(line + 1, " \n", &save);
        if (!tok) continue;
        unsigned long long until = strtoull(tok, NULL, 10);
        while ((tok = strtok_r(NULL, " \n", &save))) {
            char *eq = strchr(tok, '=');
            if (!eq) continue;
            *eq = 0;
            for (loc_t *l = LOCS; l->name; l++)
                if (!strcmp(bare(l->name), tok)) { put(l, strtod(eq + 1, NULL)); break; }
        }
        while (plc_ns + common_ticktime__ <= until) {
            plc_ns += common_ticktime__;
            __CURRENT_TIME.tv_sec = (long)(plc_ns / 1000000000ULL);
            __CURRENT_TIME.tv_nsec = (long)(plc_ns % 1000000000ULL);
            config_run__(tick++);
        }
        answer();
    }
    return 0;
}
