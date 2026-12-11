/*
 * Study Tracker, console edition, in C: an offline study chronometer that lives in your terminal.
 *
 * This is the same program as study_tracker_console.py, line for line where it matters: the same screens, keys,
 * options and data file (study_data.json, shared with the web editions), only much faster. A screen is drawn in
 * microseconds, and the program sleeps until the chronometer's next second instead of looking at the clock ten
 * times a second.
 *
 * Build (one file, no libraries, no flags needed):
 *     cc -O2 study_tracker_console.c -o study_tracker_console              Linux, macOS, BSD
 *     gcc -O2 study_tracker_console.c -o study_tracker_console.exe         Windows with MinGW-w64 / MSYS2
 *     cl /O2 /utf-8 study_tracker_console.c                                Windows with Visual Studio
 * Run:
 *     ./study_tracker_console          (add --help for the options)
 *
 * The data lives next to the program, like the Python editions' data lives next to their script:
 *     study_data.json   subjects (hours, exam dates), sessions and settings
 *     study_backups/    one automatic backup per day (the last 14 are kept)
 *
 * The file is organised like the Python edition (p1 to p6):
 *     1  basics: memory, text, numbers and dates
 *     2  JSON: reading, writing, and the data file itself
 *     3  what the data says: the chronometer, the planner and the statistics
 *     4  the terminal: colours, the screen buffer, the keyboard
 *     5  the look: digits, the stopwatch and the charts
 *     6  the five tabs
 *     7  dialogs: forms, questions, notices and help
 *     8  the program: keys, drawing and the main loop
 */

#if !defined(_WIN32) && !defined(__APPLE__) && !defined(__FreeBSD__) && !defined(__OpenBSD__) && !defined(__NetBSD__)
#ifndef _XOPEN_SOURCE
#define _XOPEN_SOURCE 700 /* the POSIX 2008 functions: realpath, clock_gettime, sigaction, poll ... */
#endif
#endif
#if defined(__clang__)
#pragma STDC FP_CONTRACT OFF /* every computation rounds the way the Python edition's does */
#endif

#if defined(_MSC_VER)
#define _CRT_SECURE_NO_WARNINGS /* strcpy, fopen ... are only used with their sizes checked */
#define _CRT_NONSTDC_NO_WARNINGS
#endif

#include <stdio.h>
#include <stdlib.h>
#include <math.h> /* only for the constants NAN and INFINITY: no function of the maths library is used */
#include <string.h>
#include <stdint.h>
#include <stdarg.h>
#include <stddef.h>
#include <time.h>
#include <errno.h>
#include <signal.h>
#ifndef SIGHUP
#define SIGHUP 1 /* Windows has no hang-up signal; the number is only compared with */
#endif

#ifdef _WIN32
#ifndef _WIN32_WINNT
#define _WIN32_WINNT 0x0601 /* Windows 7 and newer: older MinGW headers would not know GetTickCount64 */
#endif
#define WIN32_LEAN_AND_MEAN
#define NOMINMAX
#include <winsock2.h> /* only for its types: the sockets library itself is loaded when it is needed */
#include <windows.h>
#include <wchar.h>
#include <io.h>
#include <fcntl.h>
#include <direct.h>
#include <sys/types.h>
#include <sys/stat.h>
#else
#include <unistd.h>
#include <fcntl.h>
#include <dirent.h>
#include <poll.h>
#include <termios.h>
#include <sys/types.h>
#include <sys/time.h>
#include <sys/select.h>
#include <sys/stat.h>
#include <sys/ioctl.h>
#include <sys/socket.h>
#include <netinet/in.h>
#include <arpa/inet.h>
#include <pwd.h>
#ifdef __APPLE__
#include <mach-o/dyld.h>
#endif
#endif

typedef long long ll;
typedef unsigned int u32;
typedef unsigned char u8;
#define NC 0xFFFFFFFFu /* "no colour": keep what is already there */
#define BOLD 1
#define DIM 2
#define UNDER 4
#define REV 8
#define PATHMAX 1024
#define VERSION 6
#define KEEP_BACKUPS 14
#define LONG_SESSION (3 * 3600)
#define MAX_FILE (20 * 1024 * 1024)
#define COUNT(a) ((int)(sizeof(a) / sizeof((a)[0])))

static int imin(int a, int b) { return a < b ? a : b; }
static int imax(int a, int b) { return a > b ? a : b; }

/* ------------------------------------------------------------------------------------------------------------- *
 * growable output buffers and memory
 * ------------------------------------------------------------------------------------------------------------- */

static void term_emergency_restore(void); /* defined with the terminal */

static void die(const char *message) {
    term_emergency_restore();
    fprintf(stderr, "Study Tracker: %s\n", message);
    exit(1);
}

static void *xmalloc(size_t n) {
    void *p = malloc(n ? n : 1);
    if (!p) die("out of memory");
    return p;
}

static void *xrealloc(void *p, size_t n) {
    p = realloc(p, n ? n : 1);
    if (!p) die("out of memory");
    return p;
}

typedef struct {
    char *p;
    size_t n, cap;
} Buf;

static void bgrow(Buf *b, size_t extra) {
    if (b->n + extra + 1 > b->cap) {
        size_t cap = b->cap ? b->cap : 256;
        while (cap < b->n + extra + 1) cap *= 2;
        b->p = (char *)xrealloc(b->p, cap);
        b->cap = cap;
    }
}

static void bput(Buf *b, const char *s, size_t n) {
    bgrow(b, n);
    memcpy(b->p + b->n, s, n);
    b->n += n;
    b->p[b->n] = 0;
}

static void bputs(Buf *b, const char *s) { bput(b, s, strlen(s)); }

static void bputc(Buf *b, char c) { bput(b, &c, 1); }

static void bprintf(Buf *b, const char *fmt, ...) {
    char tmp[512];
    va_list ap;
    va_start(ap, fmt);
    int n = vsnprintf(tmp, sizeof tmp, fmt, ap);
    va_end(ap);
    if (n < 0) return;
    if ((size_t)n < sizeof tmp) {
        bput(b, tmp, (size_t)n);
        return;
    }
    bgrow(b, (size_t)n);
    va_start(ap, fmt);
    vsnprintf(b->p + b->n, (size_t)n + 1, fmt, ap);
    va_end(ap);
    b->n += (size_t)n;
}

/* An arena: memory that is handed out in order and given back all at once. The data tree, the planner and the
 * statistics each have one, and so does every screen that is drawn, so nothing needs freeing one piece at a time. */
typedef struct Block {
    struct Block *next;
    size_t cap, used;
} Block;
typedef struct {
    Block *head;
} Arena;
#define BLOCK_HEADER ((sizeof(Block) + 15) & ~(size_t)15)

static void *aalloc(Arena *a, size_t n) {
    n = (n + 15) & ~(size_t)15;
    Block *b = a->head;
    if (!b || b->cap - b->used < n) {
        size_t cap = n > 65536 ? n : 65536;
        b = (Block *)xmalloc(BLOCK_HEADER + cap);
        b->next = a->head;
        b->cap = cap;
        b->used = 0;
        a->head = b;
    }
    void *p = (char *)b + BLOCK_HEADER + b->used;
    b->used += n;
    return p;
}

static void *acalloc(Arena *a, size_t n) {
    void *p = aalloc(a, n);
    memset(p, 0, n);
    return p;
}

/* Give everything back but keep the biggest block, so the next round needs no new memory. */
static void areset(Arena *a) {
    Block *keep = NULL, *b = a->head, *next;
    for (; b; b = next) {
        next = b->next;
        if (!keep || b->cap > keep->cap) {
            if (keep) free(keep);
            keep = b;
        } else {
            free(b);
        }
    }
    if (keep) {
        keep->next = NULL;
        keep->used = 0;
    }
    a->head = keep;
}

static void afree(Arena *a) {
    areset(a);
    free(a->head);
    a->head = NULL;
}

static char *astrn(Arena *a, const char *s, size_t n) {
    char *p = (char *)aalloc(a, n + 1);
    memcpy(p, s, n);
    p[n] = 0;
    return p;
}

static char *astr(Arena *a, const char *s) { return astrn(a, s, strlen(s)); }

static char *afmt(Arena *a, const char *fmt, ...) {
    char tmp[512];
    va_list ap;
    va_start(ap, fmt);
    int n = vsnprintf(tmp, sizeof tmp, fmt, ap);
    va_end(ap);
    if (n < 0) return astr(a, "");
    if ((size_t)n < sizeof tmp) return astrn(a, tmp, (size_t)n);
    char *p = (char *)aalloc(a, (size_t)n + 1);
    va_start(ap, fmt);
    vsnprintf(p, (size_t)n + 1, fmt, ap);
    va_end(ap);
    return p;
}

/* strings that outlive a frame: a copy on the heap, replacing the previous one */
static void set_str(char **dst, const char *src) {
    size_t n = strlen(src);
    char *copy = (char *)xmalloc(n + 1);
    memcpy(copy, src, n + 1);
    free(*dst);
    *dst = copy;
}

/* ------------------------------------------------------------------------------------------------------------- *
 * numbers: rounding the way Python and JavaScript do it, without needing the maths library
 * ------------------------------------------------------------------------------------------------------------- */

static double ffloor(double x) {
    if (!(x > -9.0e18 && x < 9.0e18)) return x;
    ll i = (ll)x;
    double d = (double)i;
    return d > x ? d - 1.0 : d;
}

static double fceil(double x) {
    double f = ffloor(x);
    return f < x ? f + 1.0 : f;
}

static double fabs_(double x) { return x < 0 ? -x : x; }

/* Rounding like JavaScript's Math.round (halves go up), not like C's round or Python's round. */
static ll half_up(double x) {
    double f = ffloor(x + 0.5);
    if (f >= 9.0e18) return (ll)9000000000000000000LL;
    if (f <= -9.0e18) return (ll)-9000000000000000000LL;
    return (ll)f;
}

/* Python's round(): the nearest whole number, halves to the even one (it is used for the microseconds of a time). */
static ll round_even(double x) {
    double f = ffloor(x), d = x - f;
    if (d > 0.5 || (d == 0.5 && ((ll)f & 1))) f += 1.0;
    return (ll)f;
}

static ll floordiv(ll a, ll b) {
    ll q = a / b;
    return (a % b != 0 && ((a < 0) != (b < 0))) ? q - 1 : q;
}

static ll floormod(ll a, ll b) { return a - floordiv(a, b) * b; }

static double sin_cos_taylor(double x, int cosine) {
    /* x is between 0 and a quarter turn: a few terms of the series are exact to the last digit */
    double term = cosine ? 1.0 : x, sum = term, x2 = x * x;
    for (int k = 1; k < 14; k++) {
        term = -term * x2 / (double)((cosine ? 2 * k - 1 : 2 * k) * (cosine ? 2 * k : 2 * k + 1));
        sum += term;
    }
    return sum;
}

/* sine and cosine of an angle given in tenths of a degree (the hand of the stopwatch needs no other angle) */
static void sincos_tenths(int tenths, double *s, double *c) {
    const double pi = 3.14159265358979323846;
    int quarter = (tenths / 900) & 3, r = tenths % 900;
    double x = (double)r * 0.1 * (pi / 180.0), sn = sin_cos_taylor(x, 0), cs = sin_cos_taylor(x, 1);
    switch (quarter) {
    case 0: *s = sn; *c = cs; break;
    case 1: *s = cs; *c = -sn; break;
    case 2: *s = -sn; *c = -cs; break;
    default: *s = -cs; *c = sn; break;
    }
}

/* Python's to_fixed(x, 1): one decimal, halves rounded up on the exact value of the number (0.25 -> 0.3). */
static void fixed1(double x, char *out, size_t cap) {
    snprintf(out, cap, "%.1f", x);
    double q = x * 4.0; /* exact: a multiple of 0.25 that is not a multiple of 0.5 is a tie that C rounds to even */
    if (x > 0 && x < 9.0e15 && q == ffloor(q) && ((ll)q & 1) && ((ll)q % 4 == 1)) snprintf(out, cap, "%.1f", x + 0.05);
}

/* "5" for 5.0 and "12.5" for 12.5: one decimal, and no ".0" at the end */
static void trim_fixed1(double x, char *out, size_t cap) {
    fixed1(x, out, cap);
    size_t n = strlen(out);
    if (n > 2 && out[n - 1] == '0' && out[n - 2] == '.') out[n - 2] = 0;
}

/* ------------------------------------------------------------------------------------------------------------- *
 * text: UTF-8, character widths and clipping
 * ------------------------------------------------------------------------------------------------------------- */

typedef struct {
    unsigned lo, hi;
} Range;

/* ---- character widths: generated from Python's unicodedata (Unicode 15.1) so that both editions agree ------------ */
/* zero width: combining marks (canonical combining class other than 0) and the zero-width format characters */
static const Range zero_ranges[] = {
    {0x300,0x34e},{0x350,0x36f},{0x483,0x487},{0x591,0x5bd},{0x5bf,0x5bf},{0x5c1,0x5c2},{0x5c4,0x5c5},
    {0x5c7,0x5c7},{0x610,0x61a},{0x64b,0x65f},{0x670,0x670},{0x6d6,0x6dc},{0x6df,0x6e4},{0x6e7,0x6e8},
    {0x6ea,0x6ed},{0x711,0x711},{0x730,0x74a},{0x7eb,0x7f3},{0x7fd,0x7fd},{0x816,0x819},{0x81b,0x823},
    {0x825,0x827},{0x829,0x82d},{0x859,0x85b},{0x898,0x89f},{0x8ca,0x8e1},{0x8e3,0x8ff},{0x93c,0x93c},
    {0x94d,0x94d},{0x951,0x954},{0x9bc,0x9bc},{0x9cd,0x9cd},{0x9fe,0x9fe},{0xa3c,0xa3c},{0xa4d,0xa4d},
    {0xabc,0xabc},{0xacd,0xacd},{0xb3c,0xb3c},{0xb4d,0xb4d},{0xbcd,0xbcd},{0xc3c,0xc3c},{0xc4d,0xc4d},
    {0xc55,0xc56},{0xcbc,0xcbc},{0xccd,0xccd},{0xd3b,0xd3c},{0xd4d,0xd4d},{0xdca,0xdca},{0xe38,0xe3a},
    {0xe48,0xe4b},{0xeb8,0xeba},{0xec8,0xecb},{0xf18,0xf19},{0xf35,0xf35},{0xf37,0xf37},{0xf39,0xf39},
    {0xf71,0xf72},{0xf74,0xf74},{0xf7a,0xf7d},{0xf80,0xf80},{0xf82,0xf84},{0xf86,0xf87},{0xfc6,0xfc6},
    {0x1037,0x1037},{0x1039,0x103a},{0x108d,0x108d},{0x135d,0x135f},{0x1714,0x1715},{0x1734,0x1734},
    {0x17d2,0x17d2},{0x17dd,0x17dd},{0x18a9,0x18a9},{0x1939,0x193b},{0x1a17,0x1a18},{0x1a60,0x1a60},
    {0x1a75,0x1a7c},{0x1a7f,0x1a7f},{0x1ab0,0x1abd},{0x1abf,0x1ace},{0x1b34,0x1b34},{0x1b44,0x1b44},
    {0x1b6b,0x1b73},{0x1baa,0x1bab},{0x1be6,0x1be6},{0x1bf2,0x1bf3},{0x1c37,0x1c37},{0x1cd0,0x1cd2},
    {0x1cd4,0x1ce0},{0x1ce2,0x1ce8},{0x1ced,0x1ced},{0x1cf4,0x1cf4},{0x1cf8,0x1cf9},{0x1dc0,0x1dff},
    {0x200b,0x200f},{0x2060,0x2060},{0x20d0,0x20dc},{0x20e1,0x20e1},{0x20e5,0x20f0},{0x2cef,0x2cf1},
    {0x2d7f,0x2d7f},{0x2de0,0x2dff},{0x302a,0x302f},{0x3099,0x309a},{0xa66f,0xa66f},{0xa674,0xa67d},
    {0xa69e,0xa69f},{0xa6f0,0xa6f1},{0xa806,0xa806},{0xa82c,0xa82c},{0xa8c4,0xa8c4},{0xa8e0,0xa8f1},
    {0xa92b,0xa92d},{0xa953,0xa953},{0xa9b3,0xa9b3},{0xa9c0,0xa9c0},{0xaab0,0xaab0},{0xaab2,0xaab4},
    {0xaab7,0xaab8},{0xaabe,0xaabf},{0xaac1,0xaac1},{0xaaf6,0xaaf6},{0xabed,0xabed},{0xfb1e,0xfb1e},
    {0xfe0e,0xfe0f},{0xfe20,0xfe2f},{0x101fd,0x101fd},{0x102e0,0x102e0},{0x10376,0x1037a},{0x10a0d,0x10a0d},
    {0x10a0f,0x10a0f},{0x10a38,0x10a3a},{0x10a3f,0x10a3f},{0x10ae5,0x10ae6},{0x10d24,0x10d27},
    {0x10eab,0x10eac},{0x10efd,0x10eff},{0x10f46,0x10f50},{0x10f82,0x10f85},{0x11046,0x11046},
    {0x11070,0x11070},{0x1107f,0x1107f},{0x110b9,0x110ba},{0x11100,0x11102},{0x11133,0x11134},
    {0x11173,0x11173},{0x111c0,0x111c0},{0x111ca,0x111ca},{0x11235,0x11236},{0x112e9,0x112ea},
    {0x1133b,0x1133c},{0x1134d,0x1134d},{0x11366,0x1136c},{0x11370,0x11374},{0x11442,0x11442},
    {0x11446,0x11446},{0x1145e,0x1145e},{0x114c2,0x114c3},{0x115bf,0x115c0},{0x1163f,0x1163f},
    {0x116b6,0x116b7},{0x1172b,0x1172b},{0x11839,0x1183a},{0x1193d,0x1193e},{0x11943,0x11943},
    {0x119e0,0x119e0},{0x11a34,0x11a34},{0x11a47,0x11a47},{0x11a99,0x11a99},{0x11c3f,0x11c3f},
    {0x11d42,0x11d42},{0x11d44,0x11d45},{0x11d97,0x11d97},{0x11f41,0x11f42},{0x16af0,0x16af4},
    {0x16b30,0x16b36},{0x16ff0,0x16ff1},{0x1bc9e,0x1bc9e},{0x1d165,0x1d169},{0x1d16d,0x1d172},
    {0x1d17b,0x1d182},{0x1d185,0x1d18b},{0x1d1aa,0x1d1ad},{0x1d242,0x1d244},{0x1e000,0x1e006},
    {0x1e008,0x1e018},{0x1e01b,0x1e021},{0x1e023,0x1e024},{0x1e026,0x1e02a},{0x1e08f,0x1e08f},
    {0x1e130,0x1e136},{0x1e2ae,0x1e2ae},{0x1e2ec,0x1e2ef},{0x1e4ec,0x1e4ef},{0x1e8d0,0x1e8d6},
    {0x1e944,0x1e94a},
};

/* two columns wide: East Asian Wide and Fullwidth */
static const Range wide_ranges[] = {
    {0x1100,0x115f},{0x231a,0x231b},{0x2329,0x232a},{0x23e9,0x23ec},{0x23f0,0x23f0},{0x23f3,0x23f3},
    {0x25fd,0x25fe},{0x2614,0x2615},{0x2648,0x2653},{0x267f,0x267f},{0x2693,0x2693},{0x26a1,0x26a1},
    {0x26aa,0x26ab},{0x26bd,0x26be},{0x26c4,0x26c5},{0x26ce,0x26ce},{0x26d4,0x26d4},{0x26ea,0x26ea},
    {0x26f2,0x26f3},{0x26f5,0x26f5},{0x26fa,0x26fa},{0x26fd,0x26fd},{0x2705,0x2705},{0x270a,0x270b},
    {0x2728,0x2728},{0x274c,0x274c},{0x274e,0x274e},{0x2753,0x2755},{0x2757,0x2757},{0x2795,0x2797},
    {0x27b0,0x27b0},{0x27bf,0x27bf},{0x2b1b,0x2b1c},{0x2b50,0x2b50},{0x2b55,0x2b55},{0x2e80,0x2e99},
    {0x2e9b,0x2ef3},{0x2f00,0x2fd5},{0x2ff0,0x3029},{0x3030,0x303e},{0x3041,0x3096},{0x309b,0x30ff},
    {0x3105,0x312f},{0x3131,0x318e},{0x3190,0x31e3},{0x31ef,0x321e},{0x3220,0x3247},{0x3250,0x4dbf},
    {0x4e00,0xa48c},{0xa490,0xa4c6},{0xa960,0xa97c},{0xac00,0xd7a3},{0xf900,0xfaff},{0xfe10,0xfe19},
    {0xfe30,0xfe52},{0xfe54,0xfe66},{0xfe68,0xfe6b},{0xff01,0xff60},{0xffe0,0xffe6},{0x16fe0,0x16fe4},
    {0x17000,0x187f7},{0x18800,0x18cd5},{0x18d00,0x18d08},{0x1aff0,0x1aff3},{0x1aff5,0x1affb},
    {0x1affd,0x1affe},{0x1b000,0x1b122},{0x1b132,0x1b132},{0x1b150,0x1b152},{0x1b155,0x1b155},
    {0x1b164,0x1b167},{0x1b170,0x1b2fb},{0x1f004,0x1f004},{0x1f0cf,0x1f0cf},{0x1f18e,0x1f18e},
    {0x1f191,0x1f19a},{0x1f200,0x1f202},{0x1f210,0x1f23b},{0x1f240,0x1f248},{0x1f250,0x1f251},
    {0x1f260,0x1f265},{0x1f300,0x1f320},{0x1f32d,0x1f335},{0x1f337,0x1f37c},{0x1f37e,0x1f393},
    {0x1f3a0,0x1f3ca},{0x1f3cf,0x1f3d3},{0x1f3e0,0x1f3f0},{0x1f3f4,0x1f3f4},{0x1f3f8,0x1f43e},
    {0x1f440,0x1f440},{0x1f442,0x1f4fc},{0x1f4ff,0x1f53d},{0x1f54b,0x1f54e},{0x1f550,0x1f567},
    {0x1f57a,0x1f57a},{0x1f595,0x1f596},{0x1f5a4,0x1f5a4},{0x1f5fb,0x1f64f},{0x1f680,0x1f6c5},
    {0x1f6cc,0x1f6cc},{0x1f6d0,0x1f6d2},{0x1f6d5,0x1f6d7},{0x1f6dc,0x1f6df},{0x1f6eb,0x1f6ec},
    {0x1f6f4,0x1f6fc},{0x1f7e0,0x1f7eb},{0x1f7f0,0x1f7f0},{0x1f90c,0x1f93a},{0x1f93c,0x1f945},
    {0x1f947,0x1f9ff},{0x1fa70,0x1fa7c},{0x1fa80,0x1fa88},{0x1fa90,0x1fabd},{0x1fabf,0x1fac5},
    {0x1face,0x1fadb},{0x1fae0,0x1fae8},{0x1faf0,0x1faf8},{0x20000,0x2fffd},{0x30000,0x3fffd},
};

/* sRGB brightness of 0..255 as 0..65535 (what luminance() works from) */
static const unsigned short LIN16[256] = {
    0, 20, 40, 60, 80, 99, 119, 139, 159, 179, 199, 219, 241, 264, 288, 313,
    340, 367, 396, 427, 458, 491, 526, 562, 599, 637, 677, 718, 761, 805, 851, 898,
    947, 997, 1048, 1101, 1156, 1212, 1270, 1330, 1391, 1453, 1517, 1583, 1651, 1720, 1790, 1863,
    1937, 2013, 2090, 2170, 2250, 2333, 2418, 2504, 2592, 2681, 2773, 2866, 2961, 3058, 3157, 3258,
    3360, 3464, 3570, 3678, 3788, 3900, 4014, 4129, 4247, 4366, 4488, 4611, 4736, 4864, 4993, 5124,
    5257, 5392, 5530, 5669, 5810, 5953, 6099, 6246, 6395, 6547, 6700, 6856, 7014, 7174, 7335, 7500,
    7666, 7834, 8004, 8177, 8352, 8528, 8708, 8889, 9072, 9258, 9445, 9635, 9828, 10022, 10219, 10417,
    10619, 10822, 11028, 11235, 11446, 11658, 11873, 12090, 12309, 12530, 12754, 12980, 13209, 13440, 13673, 13909,
    14146, 14387, 14629, 14874, 15122, 15371, 15623, 15878, 16135, 16394, 16656, 16920, 17187, 17456, 17727, 18001,
    18277, 18556, 18837, 19121, 19407, 19696, 19987, 20281, 20577, 20876, 21177, 21481, 21787, 22096, 22407, 22721,
    23038, 23357, 23678, 24002, 24329, 24658, 24990, 25325, 25662, 26001, 26344, 26688, 27036, 27386, 27739, 28094,
    28452, 28813, 29176, 29542, 29911, 30282, 30656, 31033, 31412, 31794, 32179, 32567, 32957, 33350, 33745, 34143,
    34544, 34948, 35355, 35764, 36176, 36591, 37008, 37429, 37852, 38278, 38706, 39138, 39572, 40009, 40449, 40891,
    41337, 41785, 42236, 42690, 43147, 43606, 44069, 44534, 45002, 45473, 45947, 46423, 46903, 47385, 47871, 48359,
    48850, 49344, 49841, 50341, 50844, 51349, 51858, 52369, 52884, 53401, 53921, 54445, 54971, 55500, 56032, 56567,
    57105, 57646, 58190, 58737, 59287, 59840, 60396, 60955, 61517, 62082, 62650, 63221, 63795, 64372, 64952, 65535,
};

static u32 u8next(const char **pp) {
    const u8 *s = (const u8 *)*pp;
    u32 c = s[0];
    int more;
    u32 min;
    if (c < 0x80) {
        *pp += 1;
        return c;
    } else if (c >= 0xc2 && c < 0xe0) {
        more = 1; c &= 0x1f; min = 0x80;
    } else if (c >= 0xe0 && c < 0xf0) {
        more = 2; c &= 0x0f; min = 0x800;
    } else if (c >= 0xf0 && c < 0xf5) {
        more = 3; c &= 0x07; min = 0x10000;
    } else {
        *pp += 1;
        return 0xfffd;
    }
    for (int i = 1; i <= more; i++) {
        if ((s[i] & 0xc0) != 0x80) {
            *pp += 1;
            return 0xfffd;
        }
        c = (c << 6) | (s[i] & 0x3f);
    }
    if (c < min || c > 0x10ffff || (c >= 0xd800 && c < 0xe000)) {
        *pp += 1;
        return 0xfffd;
    }
    *pp += more + 1;
    return c;
}

static int u8put(char *out, u32 c) {
    if (c < 0x80) {
        out[0] = (char)c;
        return 1;
    }
    if (c < 0x800) {
        out[0] = (char)(0xc0 | (c >> 6));
        out[1] = (char)(0x80 | (c & 0x3f));
        return 2;
    }
    if (c < 0x10000) {
        out[0] = (char)(0xe0 | (c >> 12));
        out[1] = (char)(0x80 | ((c >> 6) & 0x3f));
        out[2] = (char)(0x80 | (c & 0x3f));
        return 3;
    }
    out[0] = (char)(0xf0 | (c >> 18));
    out[1] = (char)(0x80 | ((c >> 12) & 0x3f));
    out[2] = (char)(0x80 | ((c >> 6) & 0x3f));
    out[3] = (char)(0x80 | (c & 0x3f));
    return 4;
}

/* Is every byte of s well-formed UTF-8? (the data file is only accepted when it is, like Python's open()) */
static int u8valid(const char *s, size_t n) {
    const char *p = s, *end = s + n;
    while (p < end) {
        if ((u8)*p < 0x80) {
            p++;
            continue;
        }
        const char *q = p;
        if (u8next(&q) == 0xfffd && !((u8)p[0] == 0xef && (u8)p[1] == 0xbf && (u8)p[2] == 0xbd)) return 0;
        if (q > end) return 0;
        p = q;
    }
    return 1;
}

static int in_ranges(const Range *r, int n, u32 c) {
    int lo = 0, hi = n - 1;
    while (lo <= hi) {
        int mid = (lo + hi) / 2;
        if (c < r[mid].lo) hi = mid - 1;
        else if (c > r[mid].hi) lo = mid + 1;
        else return 1;
    }
    return 0;
}

/* Columns a character takes on screen: 0 for combining marks, 2 for wide ones (the same rules as the Python edition). */
static int cpw(u32 c) {
    if (c < 0x300) return (c >= 32 && c != 127) ? 1 : 0;
    if (c >= 0x2500 && c <= 0x259f) return 1; /* box drawing and blocks: the glyphs the screens are made of */
    if (c == 0x200b || c == 0x200c || c == 0x200d || c == 0x200e || c == 0x200f || c == 0x2060 || c == 0xfe0e ||
        c == 0xfe0f)
        return 0;
    if (in_ranges(zero_ranges, COUNT(zero_ranges), c)) return 0;
    return in_ranges(wide_ranges, COUNT(wide_ranges), c) ? 2 : 1;
}

static int tw(const char *s) {
    int w = 0;
    while (*s) w += cpw(u8next(&s));
    return w;
}

/* Text from the data file with anything that could upset the terminal taken out. */
static char *clean(Arena *a, const char *s) {
    char *out = (char *)aalloc(a, strlen(s) + 1), *o = out;
    while (*s) {
        const char *at = s;
        u32 c = u8next(&s);
        if (c < 0x20 || c == 0x7f || (c >= 0x80 && c < 0xa0)) continue;
        memcpy(o, at, (size_t)(s - at));
        o += s - at;
    }
    *o = 0;
    return out;
}

/* text cut to fit width columns, with ... when something was cut off */
static char *clip(Arena *a, const char *s, int width) {
    if (width <= 0) return astr(a, "");
    if (tw(s) <= width) return astr(a, s);
    int keep = width > 3 ? width - 3 : 0, used = 0;
    char *out = (char *)aalloc(a, strlen(s) + 4), *o = out;
    while (*s) {
        const char *at = s;
        int w = cpw(u8next(&s));
        if (used + w > keep) break;
        memcpy(o, at, (size_t)(s - at));
        o += s - at;
        used += w;
    }
    if (width > 3) {
        memcpy(o, "...", 3);
        o += 3;
    }
    *o = 0;
    return out;
}

/* Python's str.strip(): white space of any kind off both ends */
static int is_space_cp(u32 c) {
    return (c >= 9 && c <= 13) || (c >= 0x1c && c <= 0x20) || c == 0x85 || c == 0xa0 || c == 0x1680 ||
           (c >= 0x2000 && c <= 0x200a) || c == 0x2028 || c == 0x2029 || c == 0x202f || c == 0x205f || c == 0x3000;
}

static char *strip_text(Arena *a, const char *s) {
    const char *p = s;
    while (*p) {
        const char *q = p;
        if (!is_space_cp(u8next(&q))) break;
        p = q;
    }
    const char *start = p, *last = start; /* last: the end of the last character that is not white space */
    while (*p) {
        u32 c = u8next(&p);
        if (!is_space_cp(c)) last = p;
    }
    return astrn(a, start, (size_t)(last - start));
}

/* ------------------------------------------------------------------------------------------------------------- *
 * dates and times: a day is a whole number counted from 1970-01-01, so no library is needed to calculate with them
 * ------------------------------------------------------------------------------------------------------------- */

typedef int Day;
static const char *const MONTHS[12] = {"January", "February", "March", "April", "May", "June", "July", "August",
                                       "September", "October", "November", "December"};
static const char *const WEEKDAYS[7] = {"Monday", "Tuesday", "Wednesday", "Thursday", "Friday", "Saturday", "Sunday"};

static Day days_from_civil(int y, int m, int d) {
    y -= m <= 2;
    int era = (y >= 0 ? y : y - 399) / 400;
    int yoe = y - era * 400;
    int doy = (153 * (m + (m > 2 ? -3 : 9)) + 2) / 5 + d - 1;
    int doe = yoe * 365 + yoe / 4 - yoe / 100 + doy;
    return era * 146097 + doe - 719468;
}

static void civil_from_days(Day z, int *y, int *m, int *d) {
    z += 719468;
    int era = (z >= 0 ? z : z - 146096) / 146097;
    int doe = z - era * 146097;
    int yoe = (doe - doe / 1460 + doe / 36524 - doe / 146096) / 365;
    int doy = doe - (365 * yoe + yoe / 4 - yoe / 100);
    int mp = (5 * doy + 2) / 153;
    *d = doy - (153 * mp + 2) / 5 + 1;
    *m = mp + (mp < 10 ? 3 : -9);
    *y = yoe + era * 400 + (*m <= 2);
}

static int weekday_of(Day z) { return (int)floormod((ll)z + 3, 7); } /* Monday is 0 (1970-01-01 was a Thursday) */

static int days_in_month(int y, int m) {
    static const int n[12] = {31, 28, 31, 30, 31, 30, 31, 31, 30, 31, 30, 31};
    return m == 2 && ((y % 4 == 0 && y % 100 != 0) || y % 400 == 0) ? 29 : n[m - 1];
}

static int valid_ymd(int y, int m, int d) { return y >= 1 && y <= 9999 && m >= 1 && m <= 12 && d >= 1 && d <= days_in_month(y, m); }

static Day monday_of(Day d) { return d - weekday_of(d); }

/* The first day of the month n months after the month of d. */
static Day add_months(Day d, int n) {
    int y, m, dd;
    civil_from_days(d, &y, &m, &dd);
    int index = y * 12 + m - 1 + n;
    return days_from_civil((int)floordiv(index, 12), (int)floormod(index, 12) + 1, 1);
}

/* "2027-01-14" -> a day. Exactly that shape, and a date that exists. */
static int parse_day(const char *s, Day *out) {
    if (!s) return 0;
    for (int i = 0; i < 10; i++) {
        if (i == 4 || i == 7) {
            if (s[i] != '-') return 0;
        } else if (s[i] < '0' || s[i] > '9') {
            return 0;
        }
    }
    if (s[10]) return 0;
    int y = atoi(s), m = atoi(s + 5), d = atoi(s + 8);
    if (!valid_ymd(y, m, d)) return 0;
    if (out) *out = days_from_civil(y, m, d);
    return 1;
}

static void format_day(Day d, char *out) {
    int y, m, dd;
    civil_from_days(d, &y, &m, &dd);
    snprintf(out, 16, "%04d-%02d-%02d", y, m, dd);
}

/* "5 Dec 2026" */
static char *short_day(Arena *a, Day d) {
    int y, m, dd;
    civil_from_days(d, &y, &m, &dd);
    return afmt(a, "%d %.3s %d", dd, MONTHS[m - 1], y);
}

static char *day_name(Arena *a, Day day, Day today) {
    if (day == today) return astr(a, "Today");
    if (day == today - 1) return astr(a, "Yesterday");
    int y, m, d, ty, tm, td;
    civil_from_days(day, &y, &m, &d);
    civil_from_days(today, &ty, &tm, &td);
    if (y == ty) return afmt(a, "%s %d %s", WEEKDAYS[weekday_of(day)], d, MONTHS[m - 1]);
    return afmt(a, "%s %d %s %d", WEEKDAYS[weekday_of(day)], d, MONTHS[m - 1], y);
}

static char *days_text(Arena *a, int days) {
    if (days < 0) return astr(a, "Exam passed");
    if (days == 0) return astr(a, "Exam today");
    return afmt(a, "%d day%s left", days, days == 1 ? "" : "s");
}

/* A moment, as the calendar and the clock of this computer see it. */
typedef struct {
    Day day;
    int hour, minute, second, wday;
    ll micro;
} Local;

static Local local_of_seconds(ll secs, ll micro) {
    Local l;
    memset(&l, 0, sizeof l);
    time_t t = (time_t)secs;
    struct tm *tm = localtime(&t);
    if (!tm) {
        t = 0;
        tm = gmtime(&t);
    }
    l.day = days_from_civil(tm->tm_year + 1900, tm->tm_mon + 1, tm->tm_mday);
    l.hour = tm->tm_hour;
    l.minute = tm->tm_min;
    l.second = tm->tm_sec > 59 ? 59 : tm->tm_sec;
    l.wday = weekday_of(l.day);
    l.micro = micro;
    return l;
}

/* datetime.fromtimestamp(ms / 1000), microseconds and all */
static Local local_dt(double ms) {
    double t = ms / 1000.0, whole, frac;
    /* The calendar runs from the year 1 to the year 9999, like Python's datetime. A start time outside it (only a
     * hand-edited file has one) is shown at the nearest end, and the file keeps what it holds. */
    if (!(t >= -62135596800.0)) t = -62135596800.0; /* (also when t is not a number) */
    if (t > 253402300799.0) t = 253402300799.0;
    whole = (double)(ll)t;
    frac = t - whole;
    ll secs = (ll)whole, micro = round_even(frac * 1e6);
    if (micro >= 1000000) {
        secs += 1;
        micro -= 1000000;
    } else if (micro < 0) {
        secs -= 1;
        micro += 1000000;
    }
    return local_of_seconds(secs, micro);
}

static Day today_of(double now) {
    double f = ffloor(now);
    return local_of_seconds((ll)f, 0).day;
}

/* The moment (in milliseconds since 1970) that a date and a time on the clock of this computer mean. */
static ll local_ms(Day day, int hour, int minute) {
    struct tm t;
    int y, m, d;
    civil_from_days(day, &y, &m, &d);
    memset(&t, 0, sizeof t);
    t.tm_year = y - 1900;
    t.tm_mon = m - 1;
    t.tm_mday = d;
    t.tm_hour = hour;
    t.tm_min = minute;
    t.tm_isdst = -1;
    time_t s = mktime(&t);
    return (ll)((double)s * 1000.0);
}

/* the clock of this computer, as seconds since 1970 with a fraction */
#ifdef _WIN32
static double wall_clock(void) {
    typedef VOID(WINAPI * Precise)(LPFILETIME);
    static Precise precise;
    static int looked;
    FILETIME ft;
    if (!looked) {
        looked = 1;
        HMODULE k = GetModuleHandleA("kernel32.dll");
        if (k) {
            FARPROC f = GetProcAddress(k, "GetSystemTimePreciseAsFileTime");
            if (f) memcpy(&precise, &f, sizeof precise); /* (a cast between function pointer types would also do) */
        }
    }
    if (precise) precise(&ft);
    else GetSystemTimeAsFileTime(&ft);
    unsigned long long t = ((unsigned long long)ft.dwHighDateTime << 32) | ft.dwLowDateTime;
    return (double)(t - 116444736000000000ULL) / 1e7;
}
#else
static double wall_clock(void) {
    struct timespec ts;
    clock_gettime(CLOCK_REALTIME, &ts);
    return (double)ts.tv_sec + (double)ts.tv_nsec / 1e9;
}
#endif

#ifdef STUDY_LOG_TEST
static double test_now = -1.0; /* the tests set the clock */
#endif
static double now_sec(void) {
#ifdef STUDY_LOG_TEST
    if (test_now >= 0) return test_now;
#endif
    return wall_clock();
}

/* ------------------------------------------------------------------------------------------------------------- *
 * small helpers (the same wording and rounding as the web editions)
 * ------------------------------------------------------------------------------------------------------------- */

/* A length of time in words: 0 min, 40 s, 25 min, 1h 05m. */
static char *dur(Arena *a, double sec) {
    if (sec < 1) return astr(a, "0 min");
    if (sec < 60) return afmt(a, "%d s", (int)sec);
    ll m = half_up(sec / 60);
    if (m < 60) return afmt(a, "%lld min", m);
    return afmt(a, "%lldh %02lldm", m / 60, m % 60);
}

static char *plural(Arena *a, ll n, const char *word) { return afmt(a, "%lld %s%s", n, word, n == 1 ? "" : "s"); }

static char *hours_text(Arena *a, double hours) {
    char t[64];
    trim_fixed1(hours, t, sizeof t);
    return afmt(a, "%s h", t);
}

/* int(seconds), kept to what fits (a timer of more than 285 million years is not a real timer) */
static ll whole_seconds(double seconds) {
    if (!(seconds == seconds)) return 0;
    if (seconds > 9.0e15) return 9000000000000000LL;
    if (seconds < -9.0e15) return -9000000000000000LL;
    return (ll)seconds;
}

static void clock_text(double seconds, char *out) {
    ll whole = whole_seconds(seconds);
    snprintf(out, 40, "%02lld:%02lld:%02lld", whole / 3600, whole / 60 % 60, whole % 60);
}

/* random numbers, for the ids of new subjects and sessions */
static unsigned long long rng_state;

static u32 rng_next(void) {
    if (!rng_state) {
        char probe;
        rng_state = (unsigned long long)(wall_clock() * 1e6) ^ ((unsigned long long)(size_t)&probe << 7) ^ 0x9e3779b97f4a7c15ULL;
#ifndef _WIN32
        rng_state ^= (unsigned long long)getpid() << 32;
#endif
    }
    rng_state ^= rng_state >> 12;
    rng_state ^= rng_state << 25;
    rng_state ^= rng_state >> 27;
    return (u32)((rng_state * 2685821657736338717ULL) >> 32);
}

static const char BASE36[] = "0123456789abcdefghijklmnopqrstuvwxyz";

/* an id like the web editions make: the time in base 36 and six random characters */
static char *new_id(Arena *a) {
    char digits[32], *d = digits + sizeof digits - 1;
    ll n = (ll)(now_sec() * 1000.0);
    *d = 0;
    while (n > 0) {
        *--d = BASE36[n % 36];
        n /= 36;
    }
    char *out = (char *)aalloc(a, strlen(d) + 8);
    strcpy(out, d);
    size_t len = strlen(out);
    for (int i = 0; i < 6; i++) out[len + (size_t)i] = BASE36[rng_next() % 36];
    out[len + 6] = 0;
    return out;
}

/* ------------------------------------------------------------------------------------------------------------- *
 * JSON: a tree in an arena. It reads what Python's json module reads and writes what json.dump(indent=1,
 * ensure_ascii=False) writes, so every edition can open the file of every other one, and keys this version does
 * not use are carried along untouched, in their places.
 * ------------------------------------------------------------------------------------------------------------- */

/* J_BIG is a whole number too big for 64 bits (it can only come from a hand-made file): it is kept as the digits it was
 * written with, so that a key this version does not use goes back into the file exactly as it was. */
enum { J_NULL, J_BOOL, J_INT, J_FLT, J_STR, J_ARR, J_OBJ, J_BIG };
typedef struct J J;
typedef struct {
    const char *k;
    J *v;
} JKV;
struct J {
    u8 t;
    int n, cap; /* items in an array or object */
    union {
        ll i;
        double d;
        const char *s;
        J **a;
        JKV *o;
    } u;
};

static J j_null = {J_NULL, 0, 0, {0}}, j_true = {J_BOOL, 0, 0, {1}}, j_false = {J_BOOL, 0, 0, {0}};

static J *jnew(Arena *a, int t) {
    J *j = (J *)acalloc(a, sizeof(J));
    j->t = (u8)t;
    return j;
}
static J *jstr(Arena *a, const char *s) {
    J *j = jnew(a, J_STR);
    j->u.s = astr(a, s);
    return j;
}
static J *jint(Arena *a, ll i) {
    J *j = jnew(a, J_INT);
    j->u.i = i;
    return j;
}
static J *jflt(Arena *a, double d) {
    J *j = jnew(a, J_FLT);
    j->u.d = d;
    return j;
}
static J *jbig(Arena *a, const char *digits) {
    J *j = jnew(a, J_BIG);
    j->u.s = astr(a, digits);
    return j;
}
static J *jarr(Arena *a) { return jnew(a, J_ARR); }
static J *jobj(Arena *a) { return jnew(a, J_OBJ); }
static J *jbool(int b) { return b ? &j_true : &j_false; }

static int finite_(double x) { return x == x && x - x == 0; }

/* is_number(): an int or a float that is a real number (not a bool, not NaN, not infinite) */
static int jis_num(const J *v) { return v && (v->t == J_INT || v->t == J_BIG || (v->t == J_FLT && finite_(v->u.d))); }
static double jnum(const J *v) {
    if (!v) return 0.0;
    if (v->t == J_INT) return (double)v->u.i;
    if (v->t == J_FLT) return v->u.d;
    return v->t == J_BIG ? strtod(v->u.s, NULL) : 0.0;
}
static int jis_str(const J *v) { return v && v->t == J_STR; }
static const char *jtext(const J *v) { return jis_str(v) ? v->u.s : ""; }

static void jpush(Arena *a, J *arr, J *v) {
    if (arr->n == arr->cap) {
        int cap = arr->cap ? arr->cap * 2 : 8;
        J **bigger = (J **)aalloc(a, sizeof(J *) * (size_t)cap);
        if (arr->n) memcpy(bigger, arr->u.a, sizeof(J *) * (size_t)arr->n);
        arr->u.a = bigger;
        arr->cap = cap;
    }
    arr->u.a[arr->n++] = v;
}

static J *jfind(const J *o, const char *key) {
    if (!o || o->t != J_OBJ) return NULL;
    for (int i = 0; i < o->n; i++)
        if (strcmp(o->u.o[i].k, key) == 0) return o->u.o[i].v;
    return NULL;
}

/* d[key] = v: an existing key keeps its place, a new one goes to the end (like a Python dict) */
static void jset(Arena *a, J *o, const char *key, J *v) {
    for (int i = 0; i < o->n; i++)
        if (strcmp(o->u.o[i].k, key) == 0) {
            o->u.o[i].v = v;
            return;
        }
    if (o->n == o->cap) {
        int cap = o->cap ? o->cap * 2 : 8;
        JKV *bigger = (JKV *)aalloc(a, sizeof(JKV) * (size_t)cap);
        if (o->n) memcpy(bigger, o->u.o, sizeof(JKV) * (size_t)o->n);
        o->u.o = bigger;
        o->cap = cap;
    }
    o->u.o[o->n].k = astr(a, key);
    o->u.o[o->n].v = v;
    o->n++;
}

static void jdel(J *o, const char *key) {
    for (int i = 0; i < o->n; i++)
        if (strcmp(o->u.o[i].k, key) == 0) {
            memmove(o->u.o + i, o->u.o + i + 1, sizeof(JKV) * (size_t)(o->n - i - 1));
            o->n--;
            return;
        }
}

/* a copy of a whole tree (used when a backup is imported) */
static J *jcopy(Arena *a, const J *v) {
    J *c;
    switch (v->t) {
    case J_NULL: return &j_null;
    case J_BOOL: return jbool((int)v->u.i);
    case J_INT: return jint(a, v->u.i);
    case J_FLT: return jflt(a, v->u.d);
    case J_BIG: return jbig(a, v->u.s);
    case J_STR: return jstr(a, v->u.s);
    case J_ARR:
        c = jarr(a);
        for (int i = 0; i < v->n; i++) jpush(a, c, jcopy(a, v->u.a[i]));
        return c;
    default:
        c = jobj(a);
        for (int i = 0; i < v->n; i++) jset(a, c, v->u.o[i].k, jcopy(a, v->u.o[i].v));
        return c;
    }
}

/* ---- reading --------------------------------------------------------------------------------------------- */

typedef struct {
    const char *p, *end, *start;
    Arena *a;
    char *err;
    size_t errsz;
    int depth;
} JP;

static J *jfail(JP *p, const char *what) {
    int line = 1, col = 1;
    for (const char *q = p->start; q < p->p && q < p->end; q++) {
        if (*q == '\n') {
            line++;
            col = 1;
        } else {
            col++;
        }
    }
    if (p->err && !p->err[0]) snprintf(p->err, p->errsz, "%s (line %d, column %d)", what, line, col);
    return NULL;
}

static void jskip(JP *p) {
    while (p->p < p->end && (*p->p == ' ' || *p->p == '\t' || *p->p == '\n' || *p->p == '\r')) p->p++;
}

static int hex4(const char *s, u32 *out) {
    u32 v = 0;
    for (int i = 0; i < 4; i++) {
        char c = s[i];
        v <<= 4;
        if (c >= '0' && c <= '9') v |= (u32)(c - '0');
        else if (c >= 'a' && c <= 'f') v |= (u32)(c - 'a' + 10);
        else if (c >= 'A' && c <= 'F') v |= (u32)(c - 'A' + 10);
        else return 0;
    }
    *out = v;
    return 1;
}

/* a string; p->p is at the opening quote. Returns the decoded text in the arena, or NULL. */
static char *jstring(JP *p) {
    const char *s = ++p->p, *q = s;
    while (q < p->end && *q != '"') {
        if ((u8)*q < 0x20) {
            p->p = q;
            jfail(p, "control character in a string");
            return NULL;
        }
        if (*q == '\\') q++;
        q++;
    }
    if (q >= p->end) {
        p->p = p->end;
        jfail(p, "unterminated string");
        return NULL;
    }
    char *out = (char *)aalloc(p->a, (size_t)(q - s) + 1), *o = out;
    while (s < q) {
        if (*s != '\\') {
            *o++ = *s++;
            continue;
        }
        s++;
        switch (*s) {
        case '"': *o++ = '"'; break;
        case '\\': *o++ = '\\'; break;
        case '/': *o++ = '/'; break;
        case 'b': *o++ = '\b'; break;
        case 'f': *o++ = '\f'; break;
        case 'n': *o++ = '\n'; break;
        case 'r': *o++ = '\r'; break;
        case 't': *o++ = '\t'; break;
        case 'u': {
            u32 c, d;
            if (q - s < 5 || !hex4(s + 1, &c)) {
                p->p = s;
                jfail(p, "bad \\u escape");
                return NULL;
            }
            s += 4;
            if (c >= 0xd800 && c < 0xdc00 && q - s >= 7 && s[1] == '\\' && s[2] == 'u' && hex4(s + 3, &d) && d >= 0xdc00 &&
                d < 0xe000) {
                c = 0x10000 + ((c - 0xd800) << 10) + (d - 0xdc00);
                s += 6;
            } else if (c >= 0xd800 && c < 0xe000) {
                c = 0xfffd; /* half of a pair: nothing a terminal could show */
            } else if (c == 0) {
                c = 0xfffd; /* a string with a zero in it cannot be kept as C text */
            }
            o += u8put(o, c);
            break;
        }
        default:
            p->p = s;
            jfail(p, "bad escape in a string");
            return NULL;
        }
        s++;
    }
    *o = 0;
    p->p = q + 1;
    return out;
}

static int jword(JP *p, const char *word) {
    size_t n = strlen(word);
    if ((size_t)(p->end - p->p) >= n && memcmp(p->p, word, n) == 0) {
        p->p += n;
        return 1;
    }
    return 0;
}

static J *jvalue(JP *p) {
    jskip(p);
    if (p->p >= p->end) return jfail(p, "expecting a value");
    char c = *p->p;
    if (c == '"') {
        char *s = jstring(p);
        if (!s) return NULL;
        J *j = jnew(p->a, J_STR);
        j->u.s = s;
        return j;
    }
    if (c == '{' || c == '[') {
        if (++p->depth > 64) return jfail(p, "nested too deeply");
        J *j = jnew(p->a, c == '{' ? J_OBJ : J_ARR);
        char close = c == '{' ? '}' : ']';
        p->p++;
        jskip(p);
        if (p->p < p->end && *p->p == close) {
            p->p++;
            p->depth--;
            return j;
        }
        for (;;) {
            if (c == '{') {
                jskip(p);
                if (p->p >= p->end || *p->p != '"') return jfail(p, "expecting a quoted name");
                char *key = jstring(p);
                if (!key) return NULL;
                jskip(p);
                if (p->p >= p->end || *p->p != ':') return jfail(p, "expecting ':'");
                p->p++;
                J *v = jvalue(p);
                if (!v) return NULL;
                jset(p->a, j, key, v);
            } else {
                J *v = jvalue(p);
                if (!v) return NULL;
                jpush(p->a, j, v);
            }
            jskip(p);
            if (p->p < p->end && *p->p == ',') {
                p->p++;
                continue;
            }
            if (p->p < p->end && *p->p == close) {
                p->p++;
                p->depth--;
                return j;
            }
            return jfail(p, c == '{' ? "expecting ',' or '}'" : "expecting ',' or ']'");
        }
    }
    if (c == 't' && jword(p, "true")) return &j_true;
    if (c == 'f' && jword(p, "false")) return &j_false;
    if (c == 'n' && jword(p, "null")) return &j_null;
    if (c == 'N' && jword(p, "NaN")) return jflt(p->a, NAN);
    if (c == 'I' && jword(p, "Infinity")) return jflt(p->a, INFINITY);
    if (c == '-' || (c >= '0' && c <= '9')) {
        const char *s = p->p, *q = s;
        int is_float = 0;
        if (*q == '-') {
            q++;
            if (q < p->end && *q == 'I' && (p->end - q) >= 8 && memcmp(q, "Infinity", 8) == 0) {
                p->p = q + 8;
                return jflt(p->a, -INFINITY);
            }
        }
        if (q < p->end && *q == '0') q++;
        else if (q < p->end && *q >= '1' && *q <= '9')
            while (q < p->end && *q >= '0' && *q <= '9') q++;
        else {
            p->p = q;
            return jfail(p, "expecting a value");
        }
        if (q < p->end && *q == '.') {
            const char *d = q + 1;
            if (d >= p->end || *d < '0' || *d > '9') {
                p->p = d;
                return jfail(p, "expecting digits after the point");
            }
            while (d < p->end && *d >= '0' && *d <= '9') d++;
            q = d;
            is_float = 1;
        }
        if (q < p->end && (*q == 'e' || *q == 'E')) {
            const char *d = q + 1;
            if (d < p->end && (*d == '+' || *d == '-')) d++;
            if (d >= p->end || *d < '0' || *d > '9') {
                p->p = d;
                return jfail(p, "expecting digits in the exponent");
            }
            while (d < p->end && *d >= '0' && *d <= '9') d++;
            q = d;
            is_float = 1;
        }
        char *text = astrn(p->a, s, (size_t)(q - s));
        p->p = q;
        if (!is_float) {
            errno = 0;
            ll v = strtoll(text, NULL, 10);
            if (errno != ERANGE) return jint(p->a, v);
            return jbig(p->a, text);
        }
        return jflt(p->a, strtod(text, NULL));
    }
    return jfail(p, "expecting a value");
}

/* Parse a whole text. Returns the tree, or NULL with a message in err. */
static J *jparse(Arena *a, const char *text, size_t n, char *err, size_t errsz) {
    JP p;
    p.p = p.start = text;
    p.end = text + n;
    p.a = a;
    p.err = err;
    p.errsz = errsz;
    p.depth = 0;
    if (err) err[0] = 0;
    if (!u8valid(text, n)) {
        if (err) snprintf(err, errsz, "the text is not valid UTF-8");
        return NULL;
    }
    J *v = jvalue(&p);
    if (!v) return NULL;
    jskip(&p);
    if (p.p < p.end) return jfail(&p, "extra text after the data");
    return v;
}

/* ---- writing --------------------------------------------------------------------------------------------- */

/* Python's repr(float): the shortest digits that read back as the same number */
static void float_repr(double x, char *out) {
    if (x != x) {
        strcpy(out, "NaN");
        return;
    }
    if (x - x != 0) {
        strcpy(out, x < 0 ? "-Infinity" : "Infinity");
        return;
    }
    char buf[48];
    int prec;
    for (prec = 1; prec <= 17; prec++) {
        snprintf(buf, sizeof buf, "%.*e", prec - 1, x);
        if (strtod(buf, NULL) == x) break;
    }
    const char *s = buf;
    int neg = 0;
    if (*s == '-') {
        neg = 1;
        s++;
    }
    char digits[24];
    int nd = 0;
    while (*s && *s != 'e') {
        if (*s != '.') digits[nd++] = *s;
        s++;
    }
    int exp10 = atoi(s + 1);
    while (nd > 1 && digits[nd - 1] == '0') nd--;
    digits[nd] = 0;
    int decpt = exp10 + 1; /* the value is 0.DIGITS * 10^decpt */
    char *o = out;
    if (neg) *o++ = '-';
    if (digits[0] == '0') {
        strcpy(o, "0.0");
        return;
    }
    if (decpt > -4 && decpt <= 16) {
        if (decpt <= 0) {
            *o++ = '0';
            *o++ = '.';
            for (int i = 0; i < -decpt; i++) *o++ = '0';
            memcpy(o, digits, (size_t)nd);
            o += nd;
        } else if (decpt >= nd) {
            memcpy(o, digits, (size_t)nd);
            o += nd;
            for (int i = nd; i < decpt; i++) *o++ = '0';
            *o++ = '.';
            *o++ = '0';
        } else {
            memcpy(o, digits, (size_t)decpt);
            o += decpt;
            *o++ = '.';
            memcpy(o, digits + decpt, (size_t)(nd - decpt));
            o += nd - decpt;
        }
        *o = 0;
    } else {
        *o++ = digits[0];
        if (nd > 1) {
            *o++ = '.';
            memcpy(o, digits + 1, (size_t)(nd - 1));
            o += nd - 1;
        }
        {
            int e = decpt - 1, ae = e < 0 ? -e : e;
            if (ae > 999) ae = 999; /* a double never has more than three digits here */
            snprintf(o, 8, "e%c%02d", e < 0 ? '-' : '+', ae);
        }
    }
}

static void jwrite_string(Buf *b, const char *s) {
    bputc(b, '"');
    for (; *s; s++) {
        u8 c = (u8)*s;
        switch (c) {
        case '"': bputs(b, "\\\""); break;
        case '\\': bputs(b, "\\\\"); break;
        case '\n': bputs(b, "\\n"); break;
        case '\r': bputs(b, "\\r"); break;
        case '\t': bputs(b, "\\t"); break;
        case '\b': bputs(b, "\\b"); break;
        case '\f': bputs(b, "\\f"); break;
        default:
            if (c < 0x20) bprintf(b, "\\u%04x", c);
            else bputc(b, (char)c);
        }
    }
    bputc(b, '"');
}

static void jwrite_at(Buf *b, const J *v, int level) {
    switch (v->t) {
    case J_NULL: bputs(b, "null"); break;
    case J_BOOL: bputs(b, v->u.i ? "true" : "false"); break;
    case J_INT: bprintf(b, "%lld", v->u.i); break;
    case J_BIG: bputs(b, v->u.s); break;
    case J_FLT: {
        char t[48];
        float_repr(v->u.d, t);
        bputs(b, t);
        break;
    }
    case J_STR: jwrite_string(b, v->u.s); break;
    case J_ARR:
        if (!v->n) {
            bputs(b, "[]");
            break;
        }
        bputc(b, '[');
        for (int i = 0; i < v->n; i++) {
            bputs(b, i ? ",\n" : "\n");
            for (int k = 0; k <= level; k++) bputc(b, ' ');
            jwrite_at(b, v->u.a[i], level + 1);
        }
        bputc(b, '\n');
        for (int k = 0; k < level; k++) bputc(b, ' ');
        bputc(b, ']');
        break;
    default:
        if (!v->n) {
            bputs(b, "{}");
            break;
        }
        bputc(b, '{');
        for (int i = 0; i < v->n; i++) {
            bputs(b, i ? ",\n" : "\n");
            for (int k = 0; k <= level; k++) bputc(b, ' ');
            jwrite_string(b, v->u.o[i].k);
            bputs(b, ": ");
            jwrite_at(b, v->u.o[i].v, level + 1);
        }
        bputc(b, '\n');
        for (int k = 0; k < level; k++) bputc(b, ' ');
        bputc(b, '}');
    }
}

static void jwrite(Buf *b, const J *v) { jwrite_at(b, v, 0); }

/* ------------------------------------------------------------------------------------------------------------- *
 * files and folders (the only place that knows the difference between Windows and the rest)
 * ------------------------------------------------------------------------------------------------------------- */

typedef struct {
    int ok, is_dir;
    ll size, mtime_ns;
} FInfo;

typedef struct {
    char **name;
    int n;
} Names;

#ifdef _WIN32
#define PATHSEP '\\'
/* The C library's error number for a Windows error, so that strerror(errno) says something true when a file cannot be
 * written ("Permission denied", "No space left on device"). */
static void win_errno(DWORD e) {
    switch (e) {
    case ERROR_FILE_NOT_FOUND:
    case ERROR_PATH_NOT_FOUND:
    case ERROR_INVALID_NAME:
    case ERROR_BAD_PATHNAME:
        errno = ENOENT;
        break;
    case ERROR_ACCESS_DENIED:
    case ERROR_SHARING_VIOLATION:
    case ERROR_LOCK_VIOLATION:
    case ERROR_WRITE_PROTECT:
        errno = EACCES;
        break;
    case ERROR_DISK_FULL:
    case ERROR_HANDLE_DISK_FULL:
        errno = ENOSPC;
        break;
    case ERROR_ALREADY_EXISTS:
    case ERROR_FILE_EXISTS:
        errno = EEXIST;
        break;
    default:
        errno = EIO;
        break;
    }
}
static int to_wide(const char *s, wchar_t *w, int cap) { return MultiByteToWideChar(CP_UTF8, 0, s, -1, w, cap) > 0; }
static void from_wide(const wchar_t *w, char *s, int cap) {
    if (!WideCharToMultiByte(CP_UTF8, 0, w, -1, s, cap, NULL, NULL)) s[0] = 0;
}
static FILE *os_fopen(const char *path, const char *mode) {
    wchar_t wp[PATHMAX], wm[8];
    int i = 0;
    for (; mode[i] && i < 7; i++) wm[i] = (wchar_t)mode[i];
    wm[i] = 0;
    if (!to_wide(path, wp, PATHMAX)) return NULL;
    return _wfopen(wp, wm);
}
static int os_stat(const char *path, FInfo *fi) {
    wchar_t wp[PATHMAX];
    WIN32_FILE_ATTRIBUTE_DATA d;
    memset(fi, 0, sizeof *fi);
    if (!to_wide(path, wp, PATHMAX) || !GetFileAttributesExW(wp, GetFileExInfoStandard, &d)) return 0;
    unsigned long long t = ((unsigned long long)d.ftLastWriteTime.dwHighDateTime << 32) | d.ftLastWriteTime.dwLowDateTime;
    fi->ok = 1;
    fi->is_dir = (d.dwFileAttributes & FILE_ATTRIBUTE_DIRECTORY) != 0;
    fi->size = (ll)(((unsigned long long)d.nFileSizeHigh << 32) | d.nFileSizeLow);
    fi->mtime_ns = ((ll)t - 116444736000000000LL) * 100LL; /* from 1601 to 1970, like the other systems count */
    return 1;
}
static int os_mkdir1(const char *path) {
    wchar_t wp[PATHMAX];
    DWORD e;
    if (!to_wide(path, wp, PATHMAX)) {
        errno = EINVAL;
        return 0;
    }
    if (CreateDirectoryW(wp, NULL)) return 1;
    e = GetLastError();
    if (e == ERROR_ALREADY_EXISTS) return 1;
    win_errno(e);
    return 0;
}
static int os_replace(const char *from, const char *to) {
    wchar_t a[PATHMAX], b[PATHMAX];
    int tries;
    if (!to_wide(from, a, PATHMAX) || !to_wide(to, b, PATHMAX)) {
        errno = EINVAL;
        return 0;
    }
    /* A virus scanner or a file-syncing program may hold a file for a moment: try again a few times before giving up. */
    for (tries = 0;; tries++) {
        DWORD e;
        if (MoveFileExW(a, b, MOVEFILE_REPLACE_EXISTING | MOVEFILE_WRITE_THROUGH)) return 1;
        e = GetLastError();
        win_errno(e);
        if (tries >= 7 || (e != ERROR_ACCESS_DENIED && e != ERROR_SHARING_VIOLATION && e != ERROR_LOCK_VIOLATION)) return 0;
        Sleep(20u << (tries < 4 ? tries : 4)); /* 20, 40, 80, 160, 320, 320, 320 ms: at most about 1.3 s */
    }
}
static int os_remove(const char *path) {
    wchar_t wp[PATHMAX];
    if (!to_wide(path, wp, PATHMAX)) {
        errno = EINVAL;
        return 0;
    }
    if (DeleteFileW(wp)) return 1;
    win_errno(GetLastError());
    return 0;
}
static int os_sync(FILE *f) { return _commit(_fileno(f)); }
static int os_list(const char *dir, Names *out, Arena *a) {
    wchar_t pattern[PATHMAX + 4];
    WIN32_FIND_DATAW fd;
    char name[PATHMAX];
    out->n = 0;
    out->name = NULL;
    if (!to_wide(dir, pattern, PATHMAX)) return 0;
    wcscat(pattern, L"\\*");
    HANDLE h = FindFirstFileW(pattern, &fd);
    if (h == INVALID_HANDLE_VALUE) return 0;
    int cap = 64;
    out->name = (char **)aalloc(a, sizeof(char *) * (size_t)cap);
    do {
        from_wide(fd.cFileName, name, (int)sizeof name);
        if (out->n == cap) {
            char **bigger = (char **)aalloc(a, sizeof(char *) * (size_t)cap * 2);
            memcpy(bigger, out->name, sizeof(char *) * (size_t)cap);
            out->name = bigger;
            cap *= 2;
        }
        out->name[out->n++] = astr(a, name);
    } while (FindNextFileW(h, &fd));
    FindClose(h);
    return 1;
}
static int path_is_absolute(const char *p) { return (p[0] && p[1] == ':') || p[0] == '\\' || p[0] == '/'; }
static int is_sep(char c) { return c == '\\' || c == '/'; }
static int os_cwd(char *out, size_t cap) {
    wchar_t w[PATHMAX];
    DWORD n = GetCurrentDirectoryW(PATHMAX, w); /* a number of at least PATHMAX means: it did not fit */
    if (n == 0 || n >= PATHMAX) return 0;
    from_wide(w, out, (int)cap);
    return out[0] != 0;
}
static int path_equal(const char *a, const char *b) {
    for (; *a && *b; a++, b++) {
        char x = *a, y = *b;
        if (x >= 'A' && x <= 'Z') x = (char)(x + 32);
        if (y >= 'A' && y <= 'Z') y = (char)(y + 32);
        if (x == '/') x = '\\';
        if (y == '/') y = '\\';
        if (x != y) return 0;
    }
    return *a == *b;
}
#else
#define PATHSEP '/'
static FILE *os_fopen(const char *path, const char *mode) { return fopen(path, mode); }
static int os_stat(const char *path, FInfo *fi) {
    struct stat st;
    memset(fi, 0, sizeof *fi);
    if (stat(path, &st) != 0) return 0;
    fi->ok = 1;
    fi->is_dir = S_ISDIR(st.st_mode) != 0;
    fi->size = (ll)st.st_size;
#ifdef __APPLE__
    fi->mtime_ns = (ll)st.st_mtimespec.tv_sec * 1000000000LL + st.st_mtimespec.tv_nsec;
#elif defined(__linux__) || defined(_POSIX_VERSION)
    fi->mtime_ns = (ll)st.st_mtim.tv_sec * 1000000000LL + st.st_mtim.tv_nsec;
#else
    fi->mtime_ns = (ll)st.st_mtime * 1000000000LL;
#endif
    return 1;
}
static int os_mkdir1(const char *path) { return mkdir(path, 0777) == 0 || errno == EEXIST; }
static int os_replace(const char *from, const char *to) { return rename(from, to) == 0; }
static int os_remove(const char *path) { return unlink(path) == 0; }
static int os_sync(FILE *f) { return fsync(fileno(f)); }
static int os_list(const char *dir, Names *out, Arena *a) {
    DIR *d = opendir(dir);
    struct dirent *e;
    int cap = 64;
    out->n = 0;
    out->name = NULL;
    if (!d) return 0;
    out->name = (char **)aalloc(a, sizeof(char *) * (size_t)cap);
    while ((e = readdir(d)) != NULL) {
        if (out->n == cap) {
            char **bigger = (char **)aalloc(a, sizeof(char *) * (size_t)cap * 2);
            memcpy(bigger, out->name, sizeof(char *) * (size_t)cap);
            out->name = bigger;
            cap *= 2;
        }
        out->name[out->n++] = astr(a, e->d_name);
    }
    closedir(d);
    return 1;
}
static int path_is_absolute(const char *p) { return p[0] == '/'; }
static int is_sep(char c) { return c == '/'; }
static int os_cwd(char *out, size_t cap) { return getcwd(out, cap) != NULL; }
static int path_equal(const char *a, const char *b) { return strcmp(a, b) == 0; }
#endif

/* make the folder and the ones above it, like Path.mkdir(parents=True, exist_ok=True) */
static int os_mkdirs(const char *path) {
    char tmp[PATHMAX];
    size_t n = strlen(path);
    if (n >= sizeof tmp) return 0;
    memcpy(tmp, path, n + 1);
    for (size_t i = 1; i < n; i++) {
        if (is_sep(tmp[i]) && !(i == 2 && tmp[1] == ':')) {
            char keep = tmp[i];
            tmp[i] = 0;
            os_mkdir1(tmp);
            tmp[i] = keep;
        }
    }
    return os_mkdir1(tmp);
}

static int os_copy(const char *from, const char *to) {
    FILE *in = os_fopen(from, "rb"), *out;
    char buf[16384];
    size_t n;
    int ok = 1;
    if (!in) return 0;
    out = os_fopen(to, "wb");
    if (!out) {
        fclose(in);
        return 0;
    }
    while ((n = fread(buf, 1, sizeof buf, in)) > 0)
        if (fwrite(buf, 1, n, out) != n) ok = 0;
    fclose(in);
    if (fclose(out) != 0) ok = 0;
    return ok;
}

/* the whole content of a file, with a zero after it; NULL when it cannot be read */
static char *read_file(const char *path, size_t *len, size_t limit, const char **why) {
    FILE *f = os_fopen(path, "rb");
    size_t cap = 65536, n = 0, got;
    char *buf;
    if (!f) {
        *why = strerror(errno);
        return NULL;
    }
    buf = (char *)xmalloc(cap + 1);
    while ((got = fread(buf + n, 1, cap - n, f)) > 0) {
        n += got;
        if (n == cap) {
            if (cap >= limit) {
                free(buf);
                fclose(f);
                *why = "the file is too large";
                return NULL;
            }
            cap *= 2;
            buf = (char *)xrealloc(buf, cap + 1);
        }
    }
    if (ferror(f)) {
        *why = strerror(errno);
        free(buf);
        fclose(f);
        return NULL;
    }
    fclose(f);
    buf[n] = 0;
    *len = n;
    return buf;
}

/* ---- file names ------------------------------------------------------------------------------------------ */

static const char *path_name(const char *path) {
    const char *name = path;
    for (const char *p = path; *p; p++)
        if (is_sep(*p)) name = p + 1;
    return name;
}

static void path_dir(const char *path, char *out, size_t cap) {
    const char *name = path_name(path);
    size_t n = (size_t)(name - path);
    if (n > 1 && !(n == 3 && path[1] == ':')) n--; /* drop the separator, but keep "/" and "C:\" */
    if (n >= cap) n = cap - 1;
    memcpy(out, path, n);
    out[n] = 0;
    if (n == 0) strcpy(out, ".");
}

static void path_join(const char *dir, const char *name, char *out, size_t cap) {
    size_t n = strlen(dir);
    int sep = n > 0 && !is_sep(dir[n - 1]);
    snprintf(out, cap, "%s%s%s", dir, sep ? (PATHSEP == '/' ? "/" : "\\") : "", name);
}

/* A path the way Python's pathlib writes it: runs of separators become one, "." parts and a trailing separator go
 * (".." stays). What a person typed is cleaned like this, so the same file is always shown under the same name. */
static void path_lexical(const char *in, char *out, size_t cap) {
    size_t o = 0;
    const char *p = in;
    int need_sep = 0; /* a separator goes before the next part */
    if (cap < 2) {
        if (cap) out[0] = 0;
        return;
    }
#define PUT_CH(ch) \
    do { \
        if (o + 1 < cap) out[o++] = (ch); \
    } while (0)
#ifdef _WIN32
    if (((p[0] >= 'A' && p[0] <= 'Z') || (p[0] >= 'a' && p[0] <= 'z')) && p[1] == ':') { /* a drive */
        PUT_CH(p[0]);
        PUT_CH(':');
        p += 2;
        if (is_sep(*p)) PUT_CH(PATHSEP);
    } else if (is_sep(p[0]) && is_sep(p[1]) && p[2] && !is_sep(p[2])) { /* \\server\share: two separators stay */
        PUT_CH(PATHSEP);
        PUT_CH(PATHSEP);
    } else if (is_sep(*p)) {
        PUT_CH(PATHSEP);
    }
#else
    if (is_sep(p[0]) && is_sep(p[1]) && !is_sep(p[2])) { /* exactly two slashes at the start stay */
        PUT_CH('/');
        PUT_CH('/');
    } else if (is_sep(*p)) {
        PUT_CH('/');
    }
#endif
    while (is_sep(*p)) p++;
    while (*p) {
        const char *s = p;
        size_t n;
        while (*p && !is_sep(*p)) p++;
        n = (size_t)(p - s);
        while (is_sep(*p)) p++;
        if (n == 0 || (n == 1 && s[0] == '.')) continue;
        if (need_sep) PUT_CH(PATHSEP);
        while (n-- > 0) PUT_CH(*s++);
        need_sep = 1;
    }
#undef PUT_CH
    if (o == 0) out[o++] = '.';
    out[o] = 0;
}

#ifdef _WIN32
/* An absolute path with "." and ".." taken out, in the long form of every name that exists (C:\Users\RUNNER~1 becomes
 * C:\Users\runneradmin), which is how Python's Path.resolve() writes it. 0 when the system does not say. */
static int win_resolve(const char *path, char *out, size_t cap) {
    wchar_t in[PATHMAX], full[PATHMAX * 2], longer[PATHMAX * 2];
    DWORD n;
    size_t cut;
    if (!to_wide(path, in, PATHMAX)) return 0;
    n = GetFullPathNameW(in, PATHMAX * 2, full, NULL);
    if (n == 0 || n >= PATHMAX * 2) return 0;
    for (cut = n; cut > 0;) { /* the longest start of the path that exists, then the rest as it was */
        wchar_t keep = full[cut];
        DWORD m;
        full[cut] = 0;
        m = GetLongPathNameW(full, longer, PATHMAX * 2);
        full[cut] = keep;
        if (m > 0 && m < PATHMAX * 2) {
            if (wcslen(longer) + wcslen(full + cut) + 1 > PATHMAX * 2) return 0;
            wcscat(longer, full + cut);
            from_wide(longer, out, (int)cap);
            return out[0] != 0;
        }
        while (cut > 0 && full[cut - 1] != L'\\') cut--;
        if (cut > 0) cut--;
    }
    from_wide(full, out, (int)cap);
    return out[0] != 0;
}
#endif

/* An absolute path with "." and ".." taken out (and, where the system can, links followed), like Path.resolve(). */
static void path_resolve(const char *path, char *out, size_t cap) {
    char full[PATHMAX * 2];
#ifdef _WIN32
    if (win_resolve(path, out, cap)) return;
#endif
    if (!path_is_absolute(path)) {
        char cwd[PATHMAX];
        if (!os_cwd(cwd, sizeof cwd)) strcpy(cwd, ".");
        path_join(cwd, path, full, sizeof full);
    } else {
        snprintf(full, sizeof full, "%s", path);
    }
#ifndef _WIN32
    {
        char *real = realpath(full, NULL); /* the C library allocates a buffer that is long enough */
        char dir[PATHMAX];
        if (real) {
            snprintf(out, cap, "%s", real);
            free(real);
            return;
        }
        path_dir(full, dir, sizeof dir);
        real = realpath(dir, NULL);
        if (real) {
            path_join(real, path_name(full), out, cap);
            free(real);
            return;
        }
    }
#endif
    /* by hand: split at the separators, drop "." and go up for "..", keeping a drive or the root in front */
    {
        char *segs[256], *p = full, *end;
        int n = 0, i;
        char head[8] = "";
        size_t o = 0;
        if (full[0] && full[1] == ':') {
            head[0] = full[0];
            head[1] = ':';
            head[2] = 0;
            p = full + 2;
        }
#ifdef _WIN32
        else if (is_sep(full[0]) && is_sep(full[1]) && full[2] && !is_sep(full[2])) { /* \\server\share: both stay */
            head[0] = PATHSEP;
            head[1] = 0;
        }
#endif
        for (end = p; *end; end++)
            if (is_sep(*end)) *end = 0;
            else if (end == p || end[-1] == 0) {
                if (n < 256) segs[n++] = end;
            }
        {
            int keep = 0;
            for (i = 0; i < n; i++) {
                if (strcmp(segs[i], ".") == 0) continue;
                if (strcmp(segs[i], "..") == 0) {
                    if (keep) keep--;
                    continue;
                }
                segs[keep++] = segs[i];
            }
            n = keep;
        }
        o += (size_t)snprintf(out + o, cap - o, "%s", head);
        for (i = 0; i < n && o < cap; i++) o += (size_t)snprintf(out + o, cap - o, "%c%s", PATHSEP, segs[i]);
        if (n == 0 && o < cap) snprintf(out + o, cap - o, "%c", PATHSEP);
    }
}

/* the folder the program is in, where the data lives unless --data says otherwise */
static void exe_dir(const char *argv0, char *out, size_t cap) {
    char path[PATHMAX * 2] = "";
#ifdef _WIN32
    wchar_t w[PATHMAX];
    DWORD n = GetModuleFileNameW(NULL, w, PATHMAX);
    if (n > 0 && n < PATHMAX) from_wide(w, path, (int)sizeof path);
#elif defined(__APPLE__)
    char raw[PATHMAX];
    uint32_t size = sizeof raw;
    if (_NSGetExecutablePath(raw, &size) == 0) snprintf(path, sizeof path, "%s", raw);
#else
    ssize_t n = readlink("/proc/self/exe", path, sizeof path - 1);
    if (n > 0) path[n] = 0;
    else path[0] = 0;
#endif
    if (!path[0] && argv0 && strchr(argv0, '/')) snprintf(path, sizeof path, "%s", argv0);
    if (!path[0] && argv0 && strchr(argv0, '\\')) snprintf(path, sizeof path, "%s", argv0);
    if (!path[0]) {
        if (!os_cwd(out, cap)) snprintf(out, cap, ".");
        return;
    }
    char full[PATHMAX * 2];
    path_resolve(path, full, sizeof full);
    path_dir(full, out, cap);
}

/* the home folder of the person, for a path that starts with ~ (empty when it is not known) */
static void home_dir(char *out, size_t cap) {
    out[0] = 0;
#ifdef _WIN32
    {
        wchar_t w[PATHMAX], h[PATHMAX], both[2 * PATHMAX];
        DWORD n = GetEnvironmentVariableW(L"USERPROFILE", w, PATHMAX);
        if (n > 0 && n < PATHMAX) {
            from_wide(w, out, (int)cap);
            return;
        }
        n = GetEnvironmentVariableW(L"HOMEPATH", w, PATHMAX);
        if (n > 0 && n < PATHMAX) {
            DWORD d = GetEnvironmentVariableW(L"HOMEDRIVE", h, PATHMAX);
            both[0] = 0;
            if (d > 0 && d < PATHMAX) wcscpy(both, h);
            wcscat(both, w);
            from_wide(both, out, (int)cap);
        }
    }
#else
    {
        const char *h = getenv("HOME");
        struct passwd *pw;
        if (h && *h) snprintf(out, cap, "%s", h);
        else if ((pw = getpwuid(getuid())) != NULL && pw->pw_dir) snprintf(out, cap, "%s", pw->pw_dir);
    }
#endif
}

/* the home folder of another person, for a path that starts with ~name (empty when there is none, or on Windows) */
static void home_dir_of(const char *name, char *out, size_t cap) {
    out[0] = 0;
#ifndef _WIN32
    {
        struct passwd *pw = getpwnam(name);
        if (pw && pw->pw_dir) snprintf(out, cap, "%s", pw->pw_dir);
    }
#else
    (void)name;
    (void)cap;
#endif
}

/* ------------------------------------------------------------------------------------------------------------- *
 * the data file
 * ------------------------------------------------------------------------------------------------------------- */

enum { ST_OK = 0, ST_DATA = 1, ST_IO = 2 }; /* what can go wrong: the file is not usable, or it cannot be written */

typedef struct {
    char path[PATHMAX];
    char dir[PATHMAX];
    char stem[256];
    char backups[PATHMAX + 32];
    char temp[PATHMAX + 8];
} Store;

typedef struct {
    int ok;
    ll size, mtime_ns;
} Stamp;

static void store_init(Store *s, const char *path) {
    snprintf(s->path, sizeof s->path, "%s", path);
    path_dir(s->path, s->dir, sizeof s->dir);
    const char *name = path_name(s->path), *dot = strrchr(name, '.');
    size_t n = (dot && dot != name) ? (size_t)(dot - name) : strlen(name);
    if (n >= sizeof s->stem) n = sizeof s->stem - 1;
    memcpy(s->stem, name, n);
    s->stem[n] = 0;
    path_join(s->dir, "study_backups", s->backups, sizeof s->backups);
    path_join(s->dir, s->stem, s->temp, sizeof s->temp);
    strcat(s->temp, ".tmp");
}

static Stamp store_stamp(const Store *s) {
    FInfo fi;
    Stamp st;
    os_stat(s->path, &fi);
    st.ok = fi.ok;
    st.size = fi.size;
    st.mtime_ns = fi.mtime_ns;
    return st;
}

static int stamp_same(Stamp a, Stamp b) { return a.ok == b.ok && a.size == b.size && a.mtime_ns == b.mtime_ns; }

/* DIFFICULTY: the name and the weight of each level of difficulty */
static const char *const DIFF_NAME[4] = {"", "Easy", "Medium", "Hard"};
static const double DIFF_WEIGHT[4] = {0.0, 1.0, 1.3, 1.6};

static J j_zero = {J_INT, 0, 0, {0}};

/* num(): a number that is not negative, or 0 */
static J *n_num(const J *x) { return (jis_num(x) && jnum(x) >= 0) ? (J *)x : &j_zero; }

/* whole(): a number that is not negative; a float without a fraction becomes an integer */
static J *n_whole(Arena *a, const J *x) {
    J *n = n_num(x);
    if (n->t == J_FLT && n->u.d == ffloor(n->u.d) && n->u.d < 9.0e18) return jint(a, (ll)n->u.d);
    return n;
}

static int is_zero_num(const J *x) { return jnum(x) == 0; }

static int full_date(const char *s, Day *out) { return parse_day(s, out); }

/* does a subject with this id exist? */
static int known_id(const J *subjects, const char *id) {
    for (int i = 0; i < subjects->n; i++)
        if (strcmp(jtext(jfind(subjects->u.a[i], "id")), id) == 0) return 1;
    return 0;
}

/* Tidy loaded or imported data (in place). Anything this version does not use is carried along untouched. */
static void normalize(Arena *a, J *d, double now_ms) {
    J *subs = jarr(a), *sessions = jarr(a), *src;
    int i;

    src = jfind(d, "subjects");
    for (i = 0; src && src->t == J_ARR && i < src->n; i++) {
        J *x = src->u.a[i];
        if (x->t != J_OBJ) continue;
        /* difficulty: 1 to 3 as a number or as text, anything else means "not set" */
        J *dv = jfind(x, "difficulty");
        ll difficulty = 0;
        if (jis_str(dv)) {
            Arena *t = a;
            char *s = strip_text(t, dv->u.s);
            int digits = *s != 0 && strlen(s) < 18;
            for (const char *c = s; *c; c++)
                if (*c < '0' || *c > '9') digits = 0;
            if (digits) difficulty = strtoll(s, NULL, 10);
        } else if (jis_num(dv) && jnum(dv) == ffloor(jnum(dv)) && jnum(dv) < 1e9 && jnum(dv) > -1e9) {
            difficulty = (ll)jnum(dv);
        }
        if (difficulty < 1 || difficulty > 3) difficulty = 0;
        J *exam = jfind(x, "examDate");
        Day ignored;
        const char *id = jtext(jfind(x, "id")), *name = jtext(jfind(x, "name"));
        J *color = n_num(jfind(x, "color")), *goal = n_num(jfind(x, "goalHours"));
        /* int(color) % 8: for a huge whole number only its last digits matter, because 1000 is a multiple of 8 */
        ll c = color->t == J_INT ? color->u.i
               : color->t == J_BIG ? atoll(strlen(color->u.s) > 3 ? color->u.s + strlen(color->u.s) - 3 : color->u.s)
               : (color->u.d >= 9.0e18 ? 0 : (ll)color->u.d);
        jset(a, x, "id", jstr(a, id[0] ? id : new_id(a)));
        jset(a, x, "name", jstr(a, name[0] ? name : "Untitled"));
        jset(a, x, "color", jint(a, c % 8));
        jset(a, x, "goalHours", is_zero_num(goal) ? &j_null : goal);
        jset(a, x, "examDate", (jis_str(exam) && full_date(exam->u.s, &ignored)) ? exam : &j_null);
        jset(a, x, "difficulty", difficulty ? jint(a, difficulty) : &j_null);
        jpush(a, subs, x);
    }

    /* an id that belongs to a subject: the subject of a session or of the chronometer */
#define KNOWN(v) known_id(subs, (v))
    src = jfind(d, "sessions");
    for (i = 0; src && src->t == J_ARR && i < src->n; i++) {
        J *x = src->u.a[i];
        if (x->t != J_OBJ) continue;
        const char *id = jtext(jfind(x, "id"));
        J *sid = jfind(x, "subjectId");
        jset(a, x, "id", jstr(a, id[0] ? id : new_id(a)));
        jset(a, x, "subjectId", (jis_str(sid) && KNOWN(sid->u.s)) ? sid : &j_null);
        jset(a, x, "start", n_whole(a, jfind(x, "start")));
        jset(a, x, "seconds", n_num(jfind(x, "seconds")));
        if (jnum(jfind(x, "start")) > 0) jpush(a, sessions, x);
    }

    J *t = jfind(d, "timer"), *timer = &j_null;
    if (t && t->t == J_OBJ && t->n > 0) {
        J *started = n_whole(a, jfind(t, "startedAt")), *sid = jfind(t, "subjectId"), *first = n_whole(a, jfind(t, "firstStart"));
        if (is_zero_num(started)) started = &j_null;
        jset(a, t, "subjectId", (jis_str(sid) && KNOWN(sid->u.s)) ? sid : &j_null);
        jset(a, t, "accumulated", n_num(jfind(t, "accumulated")));
        jset(a, t, "startedAt", started);
        jset(a, t, "firstStart", !is_zero_num(first) ? first : started->t != J_NULL ? started : jint(a, (ll)now_ms));
        timer = t;
    }
    J *rev = n_num(jfind(d, "rev"));
    jset(a, d, "version", jint(a, VERSION));
    jset(a, d, "rev", rev->t == J_INT ? rev : jint(a, rev->t == J_FLT && rev->u.d < 9.0e18 ? (ll)rev->u.d : 0));
    jset(a, d, "subjects", subs);
    jset(a, d, "sessions", sessions);
    jset(a, d, "timer", timer);
    J *theme = jfind(d, "theme");
    if (!(jis_str(theme) && (strcmp(theme->u.s, "light") == 0 || strcmp(theme->u.s, "dark") == 0))) jdel(d, "theme");
#undef KNOWN
}

static J *blank_data(Arena *a) {
    J *d = jobj(a);
    jset(a, d, "rev", jint(a, 0));
    jset(a, d, "version", jint(a, VERSION));
    jset(a, d, "subjects", jarr(a));
    jset(a, d, "sessions", jarr(a));
    jset(a, d, "timer", &j_null);
    return d;
}

/* Read and tidy the data file into the arena. A file that does not exist is an empty log. A file that cannot be
 * used is an error, and nothing is ever written over it in that case. */
static int store_load(const Store *s, Arena *a, J **out, char *err, size_t errsz) {
    FInfo fi;
    size_t n = 0;
    const char *why = "";
    char jerr[200];
    if (!os_stat(s->path, &fi)) {
        *out = blank_data(a);
        return ST_OK;
    }
    char *text = read_file(s->path, &n, (size_t)256 << 20, &why);
    if (!text) {
        snprintf(err, errsz, "%s: %s", s->path, why);
        return ST_DATA;
    }
    J *d = jparse(a, text, n, jerr, sizeof jerr);
    free(text);
    if (!d) {
        snprintf(err, errsz, "%s: %s", s->path, jerr);
        return ST_DATA;
    }
    J *rev = jfind(d, "rev"), *subs = jfind(d, "subjects"), *ses = jfind(d, "sessions"), *ver = jfind(d, "version");
    if (d->t != J_OBJ || !rev || rev->t != J_INT || !subs || subs->t != J_ARR || !ses || ses->t != J_ARR) {
        snprintf(err, errsz, "%s is not a Study Tracker data file", s->path);
        return ST_DATA;
    }
    if (jis_num(ver) && jnum(ver) > VERSION) {
        snprintf(err, errsz, "%s was written by a newer version of Study Tracker", s->path);
        return ST_DATA;
    }
    normalize(a, d, now_sec() * 1000.0);
    *out = d;
    return ST_OK;
}

/* Once a day, keep a copy of the data as it was before that day's first change (the last 14 copies stay). */
static int store_backup(const Store *s, char *err, size_t errsz) {
    char name[PATHMAX], target[PATHMAX + 64];
    int y, m, d, i, keep;
    FInfo fi;
    Arena scratch = {0};
    Names names;
    civil_from_days(today_of(now_sec()), &y, &m, &d);
    snprintf(name, sizeof name, "%s-%04d-%02d-%02d.json", s->stem, y, m, d);
    path_join(s->backups, name, target, sizeof target);
    if (!os_stat(s->path, &fi) || os_stat(target, &fi)) return ST_OK;
    if (!os_mkdir1(s->backups) || !os_copy(s->path, target)) {
        snprintf(err, errsz, "%s: %s", s->backups, strerror(errno));
        return ST_IO;
    }
    size_t want = strlen(s->stem) + 1 + 10 + 5;
    if (os_list(s->backups, &names, &scratch)) {
        char **mine = (char **)aalloc(&scratch, sizeof(char *) * (size_t)(names.n + 1));
        int count = 0;
        for (i = 0; i < names.n; i++) {
            const char *f = names.name[i];
            int fits = strlen(f) == want && strncmp(f, s->stem, strlen(s->stem)) == 0 && strcmp(f + want - 5, ".json") == 0;
            for (size_t k = strlen(s->stem); fits && k < want - 5; k++) {
                size_t at = k - strlen(s->stem);
                int digit = f[k] >= '0' && f[k] <= '9';
                if (at == 0 || at == 5 || at == 8) fits = f[k] == '-';
                else fits = digit;
            }
            if (fits) mine[count++] = names.name[i];
        }
        for (i = 1; i < count; i++) { /* the oldest first: names that start with the date sort by date */
            char *v = mine[i];
            int k = i - 1;
            while (k >= 0 && strcmp(mine[k], v) > 0) {
                mine[k + 1] = mine[k];
                k--;
            }
            mine[k + 1] = v;
        }
        keep = count - KEEP_BACKUPS;
        for (i = 0; i < keep; i++) {
            char old[PATHMAX + 64];
            path_join(s->backups, mine[i], old, sizeof old);
            os_remove(old);
        }
    }
    afree(&scratch);
    return ST_OK;
}

/* The whole file, written to a side file first and then moved into place, so it is never half written. */
static int store_write(const Store *s, const J *data, char *err, size_t errsz) {
    Buf b = {0};
    FILE *f;
    int ok;
    if (!os_mkdirs(s->dir)) {
        snprintf(err, errsz, "%s: %s", s->dir, strerror(errno));
        return ST_IO;
    }
    if (store_backup(s, err, errsz) != ST_OK) return ST_IO;
    jwrite(&b, data);
    f = os_fopen(s->temp, "wb");
    if (!f) {
        snprintf(err, errsz, "%s: %s", s->temp, strerror(errno));
        free(b.p);
        return ST_IO;
    }
    ok = fwrite(b.p, 1, b.n, f) == b.n && fflush(f) == 0 && os_sync(f) == 0;
    if (fclose(f) != 0) ok = 0;
    free(b.p);
    if (!ok || !os_replace(s->temp, s->path)) {
        snprintf(err, errsz, "%s: %s", s->path, strerror(errno));
        os_remove(s->temp);
        return ST_IO;
    }
    return ST_OK;
}

/* A change is applied to the data on disk right now, so a change made by another window (or by a web edition) is
 * never overwritten. It returns 1 to save, or 0 when it turned out to be unnecessary (then the file is left alone). */
typedef int (*ChangeFn)(void *ctx, Arena *a, J *data, int *outcome);

static int store_update(const Store *s, Arena *fresh, ChangeFn fn, void *ctx, J **out, int *outcome, char *err, size_t errsz) {
    int st;
    areset(fresh);
    st = store_load(s, fresh, out, err, errsz); /* raises if the file is damaged, so it is never overwritten */
    if (st != ST_OK) return st;
    if (!fn(ctx, fresh, *out, outcome)) return ST_OK;
    J *rev = jfind(*out, "rev");
    jset(fresh, *out, "rev", jint(fresh, rev->u.i + 1));
    return store_write(s, *out, err, errsz);
}

/* Put imported data (already tidied) in place of everything, keeping the revision counter going. */
static int swap_in(void *ctx, Arena *a, J *d, int *outcome) {
    J *copy = jcopy(a, (const J *)ctx);
    jset(a, copy, "rev", jint(a, jfind(d, "rev")->u.i));
    *d = *copy;
    (void)outcome;
    return 1;
}

/* ------------------------------------------------------------------------------------------------------------- *
 * the data as numbers: a typed view of the tree, the chronometer, the planner and the statistics
 * ------------------------------------------------------------------------------------------------------------- */

typedef struct {
    J *j;
    const char *id, *name;
    int color;
    double goal;      /* planned hours, 0 when there is no plan */
    const char *exam; /* "2027-01-14", or NULL */
    Day exam_day;
    int diff;  /* 1 easy, 2 medium, 3 hard, 0 not set */
    int canon; /* the first subject that has this id (ids are meant to be unique, but a damaged file might not be) */
} Subj;

typedef struct {
    J *j;
    const char *sid; /* the subject's id, or NULL */
    double start, sec;
    Day day;
    int si; /* the subject, as an index into the subjects (its canon), or -1 */
} Row;

typedef struct {
    int on;
    const char *sid;
    double accumulated, started, first; /* started is in milliseconds, 0 while paused */
} Timer;

typedef struct {
    Arena ar;
    int ns, nr;
    Subj *subs;
    Row *rows;
    Timer timer;
} Model;

static void model_build(Model *m, J *data) {
    J *subs = jfind(data, "subjects"), *ses = jfind(data, "sessions"), *t = jfind(data, "timer");
    areset(&m->ar);
    m->ns = subs->n;
    m->nr = ses->n;
    m->subs = (Subj *)acalloc(&m->ar, sizeof(Subj) * (size_t)(m->ns + 1));
    m->rows = (Row *)acalloc(&m->ar, sizeof(Row) * (size_t)(m->nr + 1));
    for (int i = 0; i < m->ns; i++) {
        J *x = subs->u.a[i];
        Subj *s = &m->subs[i];
        const J *exam = jfind(x, "examDate"), *diff = jfind(x, "difficulty");
        s->j = x;
        s->id = jtext(jfind(x, "id"));
        s->name = jtext(jfind(x, "name"));
        s->color = (int)jnum(jfind(x, "color"));
        s->goal = jnum(jfind(x, "goalHours"));
        s->exam = jis_str(exam) ? exam->u.s : NULL;
        if (s->exam) parse_day(s->exam, &s->exam_day);
        s->diff = diff && diff->t == J_INT ? (int)diff->u.i : 0;
        s->canon = i;
        for (int k = 0; k < i; k++)
            if (strcmp(m->subs[k].id, s->id) == 0) {
                s->canon = m->subs[k].canon;
                break;
            }
    }
    for (int i = 0; i < m->nr; i++) {
        J *x = ses->u.a[i];
        Row *r = &m->rows[i];
        const J *sid = jfind(x, "subjectId");
        r->j = x;
        r->sid = jis_str(sid) ? sid->u.s : NULL;
        r->start = jnum(jfind(x, "start"));
        r->sec = jnum(jfind(x, "seconds"));
        r->day = local_dt(r->start).day;
        r->si = -1;
        for (int k = 0; r->sid && k < m->ns; k++)
            if (strcmp(m->subs[k].id, r->sid) == 0) {
                r->si = m->subs[k].canon;
                break;
            }
    }
    memset(&m->timer, 0, sizeof m->timer);
    if (t && t->t == J_OBJ) {
        const J *sid = jfind(t, "subjectId");
        m->timer.on = 1;
        m->timer.sid = jis_str(sid) ? sid->u.s : NULL;
        m->timer.accumulated = jnum(jfind(t, "accumulated"));
        m->timer.started = jnum(jfind(t, "startedAt"));
        m->timer.first = jnum(jfind(t, "firstStart"));
    }
}

/* the index of the subject with this id, or -1 */
static int subject_index(const Model *m, const char *id) {
    if (!id || !*id) return -1;
    for (int i = 0; i < m->ns; i++)
        if (strcmp(m->subs[i].id, id) == 0) return i;
    return -1;
}

/* ---- the chronometer ------------------------------------------------------------------------------------- */

/* Seconds on the chronometer. now is in seconds since 1970. */
static double elapsed_of(const Timer *t, double now) {
    if (!t->on) return 0;
    double more = t->started ? now - t->started / 1000.0 : 0;
    return t->accumulated + (more > 0 ? more : 0);
}

static J *timer_node(const J *data) {
    J *t = jfind(data, "timer");
    return t && t->t == J_OBJ ? t : NULL;
}

static int truthy(const J *v) {
    switch (v ? v->t : J_NULL) {
    case J_BOOL:
    case J_INT: return v->u.i != 0;
    case J_BIG: return 1;
    case J_FLT: return v->u.d != 0;
    case J_STR: return v->u.s[0] != 0;
    case J_ARR:
    case J_OBJ: return v->n > 0;
    default: return 0;
    }
}

static int timer_start(Arena *a, J *data, const char *sid, double now) {
    if (timer_node(data)) return 0;
    ll ms = (ll)(now * 1000);
    J *t = jobj(a);
    int known = sid && known_id(jfind(data, "subjects"), sid);
    jset(a, t, "subjectId", known ? jstr(a, sid) : &j_null);
    jset(a, t, "accumulated", jint(a, 0));
    jset(a, t, "startedAt", jint(a, ms));
    jset(a, t, "firstStart", jint(a, ms));
    jset(a, data, "timer", t);
    return 1;
}

static int timer_toggle(Arena *a, J *data, double now) {
    J *t = timer_node(data);
    if (!t) return 0;
    const J *started = jfind(t, "startedAt");
    if (jis_num(started) && jnum(started) != 0) {
        double more = now - jnum(started) / 1000.0;
        const J *acc = jfind(t, "accumulated");
        jset(a, t, "accumulated", more > 0 ? jflt(a, jnum(acc) + more) : (J *)acc);
        jset(a, t, "startedAt", &j_null);
    } else {
        jset(a, t, "startedAt", jint(a, (ll)(now * 1000)));
    }
    return 1;
}

/* Stop the chronometer. seconds = 0 discards. Returns 1 when a session was saved. */
static int timer_finish(Arena *a, J *data, ll seconds, int has_expected, double expected_first) {
    J *t = timer_node(data);
    int saved = 0;
    if (!t || (has_expected && jnum(jfind(t, "firstStart")) != expected_first)) return 0;
    if (seconds >= 1) {
        J *s = jobj(a), *note = jfind(t, "note");
        jset(a, s, "id", jstr(a, new_id(a)));
        jset(a, s, "subjectId", jfind(t, "subjectId"));
        jset(a, s, "start", jfind(t, "firstStart"));
        jset(a, s, "seconds", jint(a, seconds));
        if (truthy(note)) jset(a, s, "note", note);
        jpush(a, jfind(data, "sessions"), s);
        saved = 1;
    }
    jset(a, data, "timer", &j_null);
    return saved;
}

/* ---- sums ------------------------------------------------------------------------------------------------ */

typedef struct {
    int n;
    Day *day;     /* the days, in the order they first appear */
    double *sum;  /* the time on each */
    int *slot, mask; /* a table to find a day quickly */
} PerDay;

static unsigned day_hash(Day d) { return (unsigned)d * 2654435761u; }

static void perday_build(Arena *a, PerDay *pd, Row *const *rows, int nrows) {
    int size = 16;
    while (size < nrows * 2) size *= 2;
    pd->n = 0;
    pd->day = (Day *)aalloc(a, sizeof(Day) * (size_t)(nrows + 1));
    pd->sum = (double *)aalloc(a, sizeof(double) * (size_t)(nrows + 1));
    pd->slot = (int *)aalloc(a, sizeof(int) * (size_t)size);
    pd->mask = size - 1;
    memset(pd->slot, 0xff, sizeof(int) * (size_t)size);
    for (int i = 0; i < nrows; i++) {
        unsigned h = (day_hash(rows[i]->day) >> 7) & (unsigned)pd->mask;
        while (pd->slot[h] >= 0 && pd->day[pd->slot[h]] != rows[i]->day) h = (h + 1) & (unsigned)pd->mask;
        if (pd->slot[h] < 0) {
            pd->slot[h] = pd->n;
            pd->day[pd->n] = rows[i]->day;
            pd->sum[pd->n++] = 0;
        }
        pd->sum[pd->slot[h]] += rows[i]->sec;
    }
}

static double perday_get(const PerDay *pd, Day day) {
    unsigned h = (day_hash(day) >> 7) & (unsigned)pd->mask;
    while (pd->slot[h] >= 0) {
        if (pd->day[pd->slot[h]] == day) return pd->sum[pd->slot[h]];
        h = (h + 1) & (unsigned)pd->mask;
    }
    return 0;
}

static int cmp_day(const void *a, const void *b) {
    Day x = *(const Day *)a, y = *(const Day *)b;
    return x < y ? -1 : x > y;
}

/* the run of days that ends today (or yesterday, when today has no session yet), and the longest run there was */
static void streaks(Arena *scratch, Row *const *rows, int n, Day today, int *current, int *best) {
    Day *days = (Day *)aalloc(scratch, sizeof(Day) * (size_t)(n + 1));
    int count = 0, run = 0, i;
    for (i = 0; i < n; i++)
        if (rows[i]->day <= today) days[count++] = rows[i]->day;
    qsort(days, (size_t)count, sizeof(Day), cmp_day);
    int unique = 0;
    for (i = 0; i < count; i++)
        if (i == 0 || days[i] != days[i - 1]) days[unique++] = days[i];
    *best = 0;
    for (i = 0; i < unique; i++) {
        run = (i > 0 && days[i - 1] + 1 == days[i]) ? run + 1 : 1;
        if (run > *best) *best = run;
    }
    *current = 0;
    Day day = unique && days[unique - 1] == today ? today : today - 1;
    for (i = unique - 1; i >= 0 && days[i] > day; i--) {
    }
    while (i >= 0 && days[i] == day) {
        (*current)++;
        day--;
        i--;
    }
}

/* Spreads each session over the clock hours it covered. */
static void hourly(Row *const *rows, int n, double out[24]) {
    for (int h = 0; h < 24; h++) out[h] = 0;
    for (int i = 0; i < n; i++) {
        double at = rows[i]->start, left = rows[i]->sec;
        for (int guard = 0; left > 0 && guard < 100000; guard++) {
            Local d = local_dt(at);
            double room = (double)(3600 - d.minute * 60 - d.second) - (double)d.micro / 1e6, part = left < room ? left : room;
            out[d.hour] += part;
            left -= part;
            at += part * 1000;
        }
    }
}

/* ---- the planner ----------------------------------------------------------------------------------------- */

enum { S_ACTIVE, S_INCOMPLETE, S_DONE, S_PAST };

typedef struct {
    const Subj *x;
    double done;
    int has_days, days;
    int has_left;
    double left, per_day, per_week, today_left, score;
    int status;
} Out;

typedef struct {
    Arena ar;
    int n, nactive;
    Out *all;
    Out **active;
} Plan;

/* Where one subject stands. The daily share is fixed each morning: what was still missing when the day began,
 * spread evenly over the days left before the exam. */
static void outlook(Out *o, const Subj *s, double done, double done_today, Day today) {
    memset(o, 0, sizeof *o);
    o->x = s;
    o->done = done;
    int has_exam = s->exam != NULL, has_plan = s->goal != 0;
    o->has_days = has_exam;
    o->days = has_exam ? s->exam_day - today : 0;
    double planned = has_plan ? s->goal * 3600 : 0;
    o->has_left = has_plan;
    o->left = has_plan ? (planned - done > 0 ? planned - done : 0) : 0;
    o->status = (has_exam && o->days < 0) ? S_PAST : (has_plan && o->left == 0) ? S_DONE : (!has_plan || !has_exam) ? S_INCOMPLETE : S_ACTIVE;
    if (o->status == S_ACTIVE) {
        double missing = planned - (done - done_today);
        if (missing < 0) missing = 0;
        int span = imax(1, o->days);
        o->per_day = missing / span;
        o->per_week = o->per_day * (double)imin(7, imax(1, o->days));
        double want = o->per_day - done_today;
        if (want < 0) want = 0;
        o->today_left = o->left < want ? o->left : want;
        /* more hours a day, a closer exam and a harder subject all raise the priority */
        o->score = o->per_day / 3600 * DIFF_WEIGHT[s->diff ? s->diff : 2] * (1 + 7 / (double)span);
    }
}

/* Hours a day still needed, counted as more for a hard subject and less for an easy one.
 * Under 2 is on track, 4 or more is critical. */
enum { PACE_OK, PACE_WARM, PACE_HOT };

static int pace_of(const Out *o, const char **text) {
    double load = o->per_day / 3600 * (DIFF_WEIGHT[o->x->diff ? o->x->diff : 2] / DIFF_WEIGHT[2]);
    if (load >= 4) {
        *text = "Critical pace";
        return PACE_HOT;
    }
    if (load >= 2) {
        *text = "Intense pace";
        return PACE_WARM;
    }
    *text = "On track";
    return PACE_OK;
}

static int is_open(const Out *o) { return o->status == S_ACTIVE && o->today_left >= 60; }

static int cmp_active(const void *pa, const void *pb) {
    const Out *a = *(const Out *const *)pa, *b = *(const Out *const *)pb;
    int oa = !is_open(a), ob = !is_open(b);
    if (oa != ob) return oa - ob;
    if (a->score != b->score) return a->score > b->score ? -1 : 1;
    return a < b ? -1 : a > b; /* the same priority: the order of the subjects */
}

static void plan_build(Plan *pl, const Model *m, Day today) {
    areset(&pl->ar);
    double *done = (double *)acalloc(&pl->ar, sizeof(double) * (size_t)(m->ns + 1));
    double *done_today = (double *)acalloc(&pl->ar, sizeof(double) * (size_t)(m->ns + 1));
    pl->n = m->ns;
    pl->all = (Out *)acalloc(&pl->ar, sizeof(Out) * (size_t)(m->ns + 1));
    pl->active = (Out **)aalloc(&pl->ar, sizeof(Out *) * (size_t)(m->ns + 1));
    pl->nactive = 0;
    for (int i = 0; i < m->nr; i++) {
        const Row *r = &m->rows[i];
        if (r->si < 0) continue;
        done[r->si] += r->sec;
        if (r->day == today) done_today[r->si] += r->sec;
    }
    for (int i = 0; i < m->ns; i++) {
        int c = m->subs[i].canon;
        outlook(&pl->all[i], &m->subs[i], done[c], done_today[c], today);
        if (pl->all[i].status == S_ACTIVE) pl->active[pl->nactive++] = &pl->all[i];
    }
    qsort(pl->active, (size_t)pl->nactive, sizeof(Out *), cmp_active);
}

static char *reason(Arena *a, const Out *o) {
    const char *when = o->days == 0 ? "The exam is today" : o->days == 1 ? "The exam is tomorrow" : NULL;
    char *w = when ? astr(a, when) : afmt(a, "The exam is in %d days", o->days);
    const char *how = o->x->diff == 3 ? " and you marked it as hard" : o->x->diff == 1 ? " and you marked it as easy" : "";
    return afmt(a, "%s%s. %s", w, how,
                o->today_left >= 60 ? afmt(a, "%s still to do today.", dur(a, o->today_left)) : afmt(a, "%s still to do in total.", dur(a, o->left)));
}

/* ---- statistics ------------------------------------------------------------------------------------------ */

typedef struct {
    double sec;
    char label[16];
    char name[28];
} BarItem;

typedef struct {
    int si; /* the subject (canon index), or -1 for sessions with none */
    double sec;
    int first_seen;
} ByRow;

typedef struct {
    Arena ar;
    Day first, start, begin;
    int count;
    Row **shown;
    int nshown;
    double total;
    int active_days;
    Row *longest;
    int has_change, span;
    double change;
    int unit_day, nitems;
    BarItem *items;
    ByRow *by;
    int nby;
    BarItem weekdays[7], hours[24];
    Row *record;
    int has_best;
    Day best_day;
    double best_sec;
    int streak_now, streak_best;
    double all_total;
    Day monday;
    Row **everything;
    int neverything;
    PerDay everyday; /* the time on every day, for the calendar */
} Stats;

/* subject filters: -2 every subject, -1 sessions with no subject, otherwise a subject's canon index */
static int row_matches(const Row *r, int filter) { return filter == -2 || r->si == filter; }

/* The bars of the main chart: days for 7 and 30 days, months for the other two ranges. */
static void periods(Stats *st, int key, Day first, Day today) {
    PerDay days;
    if (key == 0 || key == 1) {
        int n = key == 0 ? 7 : 30;
        perday_build(&st->ar, &days, st->shown, st->nshown);
        st->unit_day = 1;
        st->nitems = n;
        st->items = (BarItem *)acalloc(&st->ar, sizeof(BarItem) * (size_t)n);
        for (int i = 0; i < n; i++) {
            Day day = today + i - n + 1;
            int y, m, d;
            civil_from_days(day, &y, &m, &d);
            st->items[i].sec = perday_get(&days, day);
            if (n == 7) snprintf(st->items[i].label, 16, "%.3s", WEEKDAYS[weekday_of(day)]);
            else if (!((n - 1 - i) % 5)) snprintf(st->items[i].label, 16, "%d %.3s", d, MONTHS[m - 1]);
        }
        return;
    }
    int ty, tm, td, fy, fm, fd;
    civil_from_days(today, &ty, &tm, &td);
    civil_from_days(first, &fy, &fm, &fd);
    int back = key == 2 ? 11 : imax(5, (ty - fy) * 12 + tm - fm);
    int every = (back + 1 + 11) / 12;
    double *sums = (double *)acalloc(&st->ar, sizeof(double) * (size_t)(back + 1));
    st->unit_day = 0;
    st->nitems = back + 1;
    st->items = (BarItem *)acalloc(&st->ar, sizeof(BarItem) * (size_t)(back + 1));
    int base = ty * 12 + tm - 1 - back;
    for (int i = 0; i < st->nshown; i++) {
        int y, m, d;
        civil_from_days(st->shown[i]->day, &y, &m, &d);
        int at = y * 12 + m - 1 - base;
        if (at >= 0 && at <= back) sums[at] += st->shown[i]->sec;
    }
    for (int i = 0; i <= back; i++) {
        int index = base + i, y = index / 12, m = index % 12 + 1;
        st->items[i].sec = sums[i];
        if (!((back - i) % every)) {
            if (m == 1) snprintf(st->items[i].label, 16, "%d", y);
            else snprintf(st->items[i].label, 16, "%.3s", MONTHS[m - 1]);
        }
    }
}

static int cmp_by(const void *pa, const void *pb) {
    const ByRow *a = (const ByRow *)pa, *b = (const ByRow *)pb;
    if (a->sec != b->sec) return a->sec > b->sec ? -1 : 1;
    return a->first_seen - b->first_seen;
}

static int heat_level(double sec) { return !sec ? 0 : sec < 3600 ? 1 : sec < 7200 ? 2 : sec < 14400 ? 3 : 4; }

/* everything the Statistics tab shows. key: 0 for 7 days, 1 for 30 days, 2 for 12 months, 3 for all time.
 * Returns 0 when there is nothing for that subject. */
static int stats_build(Stats *st, const Model *m, int key, int filter, Day today) {
    areset(&st->ar);
    int n = 0, i;
    st->everything = (Row **)aalloc(&st->ar, sizeof(Row *) * (size_t)(m->nr + 1));
    for (i = 0; i < m->nr; i++)
        if (row_matches(&m->rows[i], filter)) st->everything[n++] = &m->rows[i];
    st->neverything = n;
    if (!n) return 0;
    Day first = today;
    for (i = 0; i < n; i++)
        if (st->everything[i]->day < first) first = st->everything[i]->day;
    Day month_start = add_months(today, -11);
    Day start = key == 0 ? today - 6 : key == 1 ? today - 29 : key == 2 ? month_start : first;
    st->first = first;
    st->start = start;
    st->shown = (Row **)aalloc(&st->ar, sizeof(Row *) * (size_t)n);
    st->nshown = 0;
    st->total = 0;
    for (i = 0; i < n; i++) {
        Row *r = st->everything[i];
        if (start <= r->day && r->day <= today) {
            st->shown[st->nshown++] = r;
            st->total += r->sec;
        }
    }
    st->begin = first > start ? first : start; /* averages only count days since you began */
    st->count = today - st->begin + 1;
    {
        Day *days = (Day *)aalloc(&st->ar, sizeof(Day) * (size_t)(st->nshown + 1));
        for (i = 0; i < st->nshown; i++) days[i] = st->shown[i]->day;
        qsort(days, (size_t)st->nshown, sizeof(Day), cmp_day);
        st->active_days = 0;
        for (i = 0; i < st->nshown; i++)
            if (i == 0 || days[i] != days[i - 1]) st->active_days++;
    }
    st->longest = NULL;
    for (i = 0; i < st->nshown; i++)
        if (!st->longest || st->shown[i]->sec > st->longest->sec) st->longest = st->shown[i];

    st->span = key == 0 ? 7 : key == 1 ? 30 : 0;
    st->has_change = 0;
    if (st->span && first < start) {
        double earlier = 0;
        for (i = 0; i < n; i++)
            if (start - st->span <= st->everything[i]->day && st->everything[i]->day < start) earlier += st->everything[i]->sec;
        st->has_change = 1;
        st->change = st->total - earlier;
    }
    periods(st, key, first, today);

    /* by subject: the time on each, biggest first */
    st->by = (ByRow *)aalloc(&st->ar, sizeof(ByRow) * (size_t)(m->ns + 2));
    st->nby = 0;
    for (i = 0; i < st->nshown; i++) {
        int k;
        for (k = 0; k < st->nby && st->by[k].si != st->shown[i]->si; k++) {
        }
        if (k == st->nby) {
            st->by[k].si = st->shown[i]->si;
            st->by[k].sec = 0;
            st->by[k].first_seen = k;
            st->nby++;
        }
        st->by[k].sec += st->shown[i]->sec;
    }
    qsort(st->by, (size_t)st->nby, sizeof(ByRow), cmp_by);

    /* the average for each weekday since you began, and the time in each hour of the day */
    {
        double wd_sum[7] = {0}, per_hour[24];
        int wd_count[7] = {0};
        for (Day d = st->begin; d <= today; d++) wd_count[weekday_of(d)]++;
        for (i = 0; i < st->nshown; i++) wd_sum[weekday_of(st->shown[i]->day)] += st->shown[i]->sec;
        for (i = 0; i < 7; i++) {
            st->weekdays[i].sec = wd_count[i] ? wd_sum[i] / wd_count[i] : 0;
            snprintf(st->weekdays[i].name, sizeof st->weekdays[i].name, "%s", WEEKDAYS[i]);
            snprintf(st->weekdays[i].label, 16, "%.3s", WEEKDAYS[i]);
        }
        hourly(st->shown, st->nshown, per_hour);
        for (i = 0; i < 24; i++) {
            st->hours[i].sec = per_hour[i];
            snprintf(st->hours[i].name, sizeof st->hours[i].name, "%02d:00 to %02d:00", i, (i + 1) % 24);
            if (!(i % 6)) snprintf(st->hours[i].label, 16, "%02d:00", i);
        }
    }

    perday_build(&st->ar, &st->everyday, st->everything, n);
    st->has_best = st->everyday.n > 0;
    st->best_sec = 0;
    for (i = 0; i < st->everyday.n; i++)
        if (i == 0 || st->everyday.sum[i] > st->best_sec) {
            st->best_sec = st->everyday.sum[i];
            st->best_day = st->everyday.day[i];
        }
    st->record = st->everything[0];
    st->all_total = 0;
    for (i = 0; i < n; i++) {
        if (st->everything[i]->sec > st->record->sec) st->record = st->everything[i];
        st->all_total += st->everything[i]->sec;
    }
    streaks(&st->ar, st->everything, n, today, &st->streak_now, &st->streak_best);
    st->monday = monday_of(today);
    return 1;
}

/* ---- the totals beside the chronometer ------------------------------------------------------------------- */

typedef struct {
    Arena ar;
    double today, week, last_week;
    int count, streak, nsplit;
    ByRow *split;
    BarItem week_days[7];
} Summary;

static void summary_build(Summary *sm, const Model *m, Day today) {
    areset(&sm->ar);
    Row **all = (Row **)aalloc(&sm->ar, sizeof(Row *) * (size_t)(m->nr + 1));
    int i, k, ignored;
    sm->split = (ByRow *)aalloc(&sm->ar, sizeof(ByRow) * (size_t)(m->ns + 2));
    sm->nsplit = 0;
    sm->today = 0;
    sm->count = 0;
    for (i = 0; i < m->nr; i++) {
        const Row *r = &m->rows[i];
        all[i] = (Row *)r;
        if (r->day != today) continue;
        sm->today += r->sec;
        sm->count++;
        for (k = 0; k < sm->nsplit && sm->split[k].si != r->si; k++) {
        }
        if (k == sm->nsplit) {
            sm->split[k].si = r->si;
            sm->split[k].sec = 0;
            sm->split[k].first_seen = k;
            sm->nsplit++;
        }
        sm->split[k].sec += r->sec;
    }
    qsort(sm->split, (size_t)sm->nsplit, sizeof(ByRow), cmp_by);
    PerDay days;
    perday_build(&sm->ar, &days, all, m->nr);
    Day monday = monday_of(today);
    sm->week = 0;
    for (i = 0; i < 7; i++) {
        sm->week_days[i].sec = perday_get(&days, monday + i);
        sm->week += sm->week_days[i].sec;
        snprintf(sm->week_days[i].label, 16, "%.3s", WEEKDAYS[i]);
    }
    sm->last_week = 0;
    for (i = 0; i < m->nr; i++)
        if (monday - 7 <= m->rows[i].day && m->rows[i].day < monday) sm->last_week += m->rows[i].sec;
    streaks(&sm->ar, all, m->nr, today, &sm->streak, &ignored);
}

/* ------------------------------------------------------------------------------------------------------------- *
 * colours
 * ------------------------------------------------------------------------------------------------------------- */

#define R_OF(c) ((int)(((c) >> 16) & 255))
#define G_OF(c) ((int)(((c) >> 8) & 255))
#define B_OF(c) ((int)((c) & 255))

/* The colour a moved a fraction t of the way to b. */
static u32 mix(u32 a, u32 b, double t) {
    int r = (int)((double)R_OF(a) + (double)(R_OF(b) - R_OF(a)) * t + 0.5);
    int g = (int)((double)G_OF(a) + (double)(G_OF(b) - G_OF(a)) * t + 0.5);
    int bl = (int)((double)B_OF(a) + (double)(B_OF(b) - B_OF(a)) * t + 0.5);
    return ((u32)r << 16) | ((u32)g << 8) | (u32)bl;
}

/* luminance(c) < 0.4, worked out from a table instead of with pow() */
static int is_dark(u32 c) {
    return 2126u * LIN16[R_OF(c)] + 7152u * LIN16[G_OF(c)] + 722u * LIN16[B_OF(c)] < 262140000u;
}

/* the standard palette of a 16-colour terminal and the 6x6x6 cube of a 256-colour one */
static const unsigned char ANSI16[16][3] = {{0, 0, 0},       {205, 0, 0},   {0, 205, 0},     {205, 205, 0},
                                            {0, 0, 238},     {205, 0, 205}, {0, 205, 205},   {229, 229, 229},
                                            {127, 127, 127}, {255, 0, 0},   {0, 255, 0},     {255, 255, 0},
                                            {92, 92, 255},   {255, 0, 255}, {0, 255, 255},   {255, 255, 255}};
static const int CUBE[6] = {0, 95, 135, 175, 215, 255};

/* squared distance between two colours, weighted a little towards what the eye notices */
static int distance(int r1, int g1, int b1, int r2, int g2, int b2) {
    return 2 * (r1 - r2) * (r1 - r2) + 4 * (g1 - g2) * (g1 - g2) + 3 * (b1 - b2) * (b1 - b2);
}

static int nearest16(u32 c, int count) {
    int best = 0, bd = 0;
    for (int i = 0; i < count; i++) {
        int d = distance(ANSI16[i][0], ANSI16[i][1], ANSI16[i][2], R_OF(c), G_OF(c), B_OF(c));
        if (i == 0 || d < bd) {
            bd = d;
            best = i;
        }
    }
    return best;
}

static int cube_step(int v) {
    int best = 0, bd = 0;
    for (int i = 0; i < 6; i++) {
        int d = CUBE[i] > v ? CUBE[i] - v : v - CUBE[i];
        if (i == 0 || d < bd) {
            bd = d;
            best = i;
        }
    }
    return best;
}

static int nearest256(u32 c) {
    int r = R_OF(c), g = G_OF(c), b = B_OF(c);
    int cr = cube_step(r), cg = cube_step(g), cb = cube_step(b);
    int best_d = distance(CUBE[cr], CUBE[cg], CUBE[cb], r, g, b), best = 16 + 36 * cr + 6 * cg + cb;
    double mean = (double)(r + g + b) / 3.0, gd = 0;
    int grey = 0;
    for (int i = 0; i < 24; i++) {
        double d = fabs_((double)(8 + 10 * i) - mean);
        if (i == 0 || d < gd) {
            gd = d;
            grey = i;
        }
    }
    if (distance(8 + 10 * grey, 8 + 10 * grey, 8 + 10 * grey, r, g, b) < best_d) best = 232 + grey;
    return best;
}

/* What the terminal is told for a pair of colours at a colour depth (24, 256, 16 or 0). -1 means "its own default". */
static void resolve(int depth, u32 fg, u32 bg, long *f, long *b) {
    *f = *b = -1;
    if (depth == 24) {
        if (fg != NC) *f = (long)fg;
        if (bg != NC) *b = (long)bg;
    } else if (depth == 256) {
        if (fg != NC) *f = nearest256(fg);
        if (bg != NC) *b = nearest256(bg);
        if (*f >= 0 && *f == *b) *f = is_dark(bg) ? 231 : 16; /* never let the text vanish into its background */
    } else if (depth == 16) {
        if (fg != NC) *f = nearest16(fg, 16);
        if (bg != NC) *b = nearest16(bg, 8);
        if (*f >= 0 && *f == *b) *f = is_dark(bg) ? 15 : 0;
    }
}

static void colour_param(Buf *o, int depth, int background, long v) {
    if (v < 0) {
        bputs(o, background ? "49" : "39");
    } else if (depth == 24) {
        bprintf(o, "%d;2;%d;%d;%d", background ? 48 : 38, R_OF(v), G_OF(v), B_OF(v));
    } else if (depth == 256) {
        bprintf(o, "%d;5;%ld", background ? 48 : 38, v);
    } else {
        bprintf(o, "%ld", background ? 40 + v : (v < 8 ? 30 + v : 82 + v));
    }
}

static int detect_depth(const char *choice) {
    const char *v;
    if (strcmp(choice, "auto") != 0) return atoi(choice);
    if ((v = getenv("NO_COLOR")) && *v) return 0;
    v = getenv("COLORTERM");
    if (v) {
        char low[16];
        size_t i;
        for (i = 0; v[i] && i < sizeof low - 1; i++) low[i] = (char)((v[i] >= 'A' && v[i] <= 'Z') ? v[i] + 32 : v[i]);
        low[i] = 0;
        if (!v[i] && (strcmp(low, "truecolor") == 0 || strcmp(low, "24bit") == 0)) return 24;
    }
    if ((v = getenv("WT_SESSION")) && *v) return 24;
    v = getenv("TERM_PROGRAM");
    if (v && (strcmp(v, "iTerm.app") == 0 || strcmp(v, "vscode") == 0 || strcmp(v, "WezTerm") == 0 ||
              strcmp(v, "Hyper") == 0 || strcmp(v, "ghostty") == 0))
        return 24;
    if ((v = getenv("KONSOLE_VERSION")) && *v) return 24;
    v = getenv("TERM");
    if (!v) v = "";
    if (strcmp(v, "dumb") == 0) return 0;
    if (strstr(v, "direct") || strstr(v, "truecolor")) return 24;
    if (strstr(v, "256")) return 256;
#ifdef _WIN32
    return 24; /* Windows 10 and newer */
#else
    return *v ? 16 : 0;
#endif
}

/* ------------------------------------------------------------------------------------------------------------- *
 * the screen buffer: a grid of cells that is drawn into, then sent to the terminal as the smallest change
 * ------------------------------------------------------------------------------------------------------------- */

/* One cell. ch is a code point, or 0 for the right half of a wide character. at holds the attributes in its low
 * four bits and, above them, the number of the combining marks that follow the character (0: none; see mark_add).
 * A colour of NC means "keep what is there". */
typedef struct {
    u32 ch, fg, bg, at;
} Cell;

/* Combining marks (accents, vowel signs ...) come after their letter. A cell holds only a number; the marks of
 * every distinct sequence on the screen are kept here once, so comparing two cells is still comparing four numbers. */
#define MAX_MARKS 6
#define MARK_SEQS 4096
typedef struct {
    u32 cp[MAX_MARKS];
    int n;
} MarkSeq;
static MarkSeq mark_seq[MARK_SEQS];
static u32 mark_count = 1; /* number 0 means "no marks" */

/* The number of the sequence that is seq with one more mark. Marks that do not fit are dropped. */
static u32 mark_add(u32 seq, u32 cp) {
    MarkSeq s;
    u32 i;
    memset(&s, 0, sizeof s);
    if (seq) s = mark_seq[seq];
    if (s.n >= MAX_MARKS) return seq;
    s.cp[s.n++] = cp;
    for (i = 1; i < mark_count; i++)
        if (mark_seq[i].n == s.n && memcmp(mark_seq[i].cp, s.cp, sizeof(u32) * (size_t)s.n) == 0) return i;
    if (mark_count >= MARK_SEQS) return seq;
    mark_seq[mark_count] = s;
    return mark_count++;
}

static void emit_marks(Buf *o, u32 seq) {
    char tmp[4];
    int i;
    if (!seq) return;
    for (i = 0; i < mark_seq[seq].n; i++) bput(o, tmp, (size_t)u8put(tmp, mark_seq[seq].cp[i]));
}

typedef struct {
    int w, h, cap, grow;
    Cell base, *c;
} Canvas;

#define CELL_ATTRS(cell) ((cell).at & 15u)
#define CELL_MARK(cell) ((cell).at >> 4)

static int cell_same(const Cell *a, const Cell *b) { return a->ch == b->ch && a->fg == b->fg && a->bg == b->bg && a->at == b->at; }

static void canvas_reset(Canvas *cv, int w, int h, u32 fg, u32 bg, int grow) {
    if (w < 0) w = 0;
    if (h < 0) h = 0;
    cv->base.ch = ' ';
    cv->base.fg = fg;
    cv->base.bg = bg;
    cv->base.at = 0;
    if ((size_t)w * (size_t)(h > 0 ? h : 1) > (size_t)cv->cap) {
        cv->cap = w * (h > 0 ? h : 1) * 2;
        free(cv->c);
        cv->c = (Cell *)xmalloc(sizeof(Cell) * (size_t)cv->cap);
    }
    cv->w = w;
    cv->h = h;
    cv->grow = grow;
    for (size_t i = 0; i < (size_t)w * (size_t)h; i++) cv->c[i] = cv->base;
}

#define CELL(cv, x, y) ((cv)->c[(size_t)(y) * (size_t)(cv)->w + (size_t)(x)])

/* A canvas that grows downwards on demand (up to 4001 rows). */
static void canvas_stretch(Canvas *cv, int y) {
    int want = y < 4000 ? y : 4000;
    if (cv->h > want) return;
    int new_h = want + 1;
    size_t need = (size_t)cv->w * (size_t)new_h;
    if (need > (size_t)cv->cap) {
        cv->cap = (int)need * 2;
        cv->c = (Cell *)xrealloc(cv->c, sizeof(Cell) * (size_t)cv->cap);
    }
    for (size_t i = (size_t)cv->w * (size_t)cv->h; i < need; i++) cv->c[i] = cv->base;
    cv->h = new_h;
}

/* Overwriting half of a double-width character blanks the other half. */
static void unpair(Canvas *cv, int x, int y) {
    Cell *row = &CELL(cv, 0, y);
    if (row[x].ch == 0) {
        if (x > 0) {
            row[x - 1].ch = ' ';
            row[x - 1].at &= 15u;
        }
    } else if (x + 1 < cv->w && row[x + 1].ch == 0) {
        row[x + 1].ch = ' ';
        row[x + 1].at &= 15u;
    }
}

/* One character at column *xp of row y; *xp moves on by the width of the character. */
static void put1(Canvas *cv, int y, int *xp, u32 ch, u32 fg, u32 bg, unsigned attrs) {
    int x = *xp, cw = cpw(ch);
    Cell *row = &CELL(cv, 0, y);
    if (cw == 0) {
        if (ch >= 32 && ch != 127 && x > 0 && x <= cv->w && row[x - 1].ch != 0)
            row[x - 1].at = (row[x - 1].at & 15u) | (mark_add(CELL_MARK(row[x - 1]), ch) << 4); /* it joins the character before it */
        return;
    }
    if (x >= cv->w) {
        *xp = x + cw;
        return;
    }
    if (x < 0 || (cw == 2 && x + 1 >= cv->w)) {
        if (cw == 2 && x + 1 == cv->w && x >= 0) { /* no room for the second half */
            unpair(cv, x, y);
            row[x].ch = ' ';
            if (fg != NC) row[x].fg = fg;
            if (bg != NC) row[x].bg = bg;
            row[x].at = attrs;
        }
        *xp = x + cw;
        return;
    }
    Cell old = row[x];
    Cell nu;
    nu.ch = ch;
    nu.fg = fg != NC ? fg : old.fg;
    nu.bg = bg != NC ? bg : old.bg;
    nu.at = attrs;
    unpair(cv, x, y);
    if (cw == 2) unpair(cv, x + 1, y);
    row[x] = nu;
    if (cw == 2) {
        nu.ch = 0;
        row[x + 1] = nu;
    }
    *xp = x + cw;
}

/* Draw text starting at column x of row y. Returns how many columns it took. */
static int put(Canvas *cv, int x, int y, const char *text, u32 fg, u32 bg, unsigned attrs) {
    if (y < 0 || x >= cv->w) return tw(text);
    if (y >= cv->h && cv->grow) canvas_stretch(cv, y);
    if (y >= cv->h) return tw(text);
    int start = x;
    while (*text) put1(cv, y, &x, u8next(&text), fg, bg, attrs);
    return x - start;
}

/* the same, for one character repeated n times */
static void put_rep(Canvas *cv, int x, int y, u32 ch, int n, u32 fg, u32 bg, unsigned attrs) {
    if (y < 0 || x >= cv->w || n <= 0) return;
    if (y >= cv->h && cv->grow) canvas_stretch(cv, y);
    if (y >= cv->h) return;
    for (int i = 0; i < n && x < cv->w + 2; i++) put1(cv, y, &x, ch, fg, bg, attrs);
}

static void fill(Canvas *cv, int x, int y, int w, int h, u32 bg, u32 fg, u32 ch, unsigned attrs) {
    for (int yy = y > 0 ? y : 0; yy < y + h; yy++) {
        if (yy >= cv->h && !cv->grow) break;
        if (x >= 0) put_rep(cv, x, yy, ch, w, fg, bg, attrs);
        else put_rep(cv, 0, yy, ch, w + x, fg, bg, attrs);
    }
}

/* Change the colours (and optionally the attributes) of a block of cells, keeping the characters. */
static void recolour(Canvas *cv, int x, int y, int w, int h, u32 fg, u32 bg, int attrs) {
    for (int yy = y > 0 ? y : 0; yy < imin(cv->h, y + h); yy++)
        for (int xx = x > 0 ? x : 0; xx < imin(cv->w, x + w); xx++) {
            Cell *c = &CELL(cv, xx, yy);
            if (fg != NC) c->fg = fg;
            if (bg != NC) c->bg = bg;
            if (attrs >= 0) c->at = (c->at & ~15u) | (unsigned)attrs;
        }
}

static void vline(Canvas *cv, int x, int y, int h, u32 ch, u32 fg, u32 bg) {
    for (int yy = y; yy < y + h; yy++) put_rep(cv, x, yy, ch, 1, fg, bg, 0);
}

/* A frame. The title sits in the top edge. */
static void box(Canvas *cv, int x, int y, int w, int h, u32 fg, u32 bg, int dbl, const char *title, u32 title_fg, unsigned attrs) {
    if (w < 2 || h < 2) return;
    u32 tl = dbl ? 0x2554 : 0x250c, tr = dbl ? 0x2557 : 0x2510, bl = dbl ? 0x255a : 0x2514, br = dbl ? 0x255d : 0x2518;
    u32 hz = dbl ? 0x2550 : 0x2500, vt = dbl ? 0x2551 : 0x2502;
    put_rep(cv, x, y, tl, 1, fg, bg, attrs);
    put_rep(cv, x + 1, y, hz, w - 2, fg, bg, attrs);
    put_rep(cv, x + w - 1, y, tr, 1, fg, bg, attrs);
    put_rep(cv, x, y + h - 1, bl, 1, fg, bg, attrs);
    put_rep(cv, x + 1, y + h - 1, hz, w - 2, fg, bg, attrs);
    put_rep(cv, x + w - 1, y + h - 1, br, 1, fg, bg, attrs);
    for (int yy = y + 1; yy < y + h - 1; yy++) {
        put_rep(cv, x, yy, vt, 1, fg, bg, attrs);
        put_rep(cv, x + w - 1, yy, vt, 1, fg, bg, attrs);
    }
    if (title && *title && w > 6) {
        Arena tmp = {0};
        char *label = afmt(&tmp, " %s ", clip(&tmp, title, w - 6));
        put(cv, x + 2, y, label, title_fg != NC ? title_fg : fg, bg, attrs | BOLD);
        afree(&tmp);
    }
}

/* Copy a block of another canvas onto this one. w or h of -1: everything that is left of the source. */
static void blit(Canvas *cv, const Canvas *src, int x, int y, int sx, int sy, int w, int h) {
    if (w < 0) w = src->w - sx;
    if (h < 0) h = src->h - sy;
    for (int j = 0; j < h; j++) {
        int yy = y + j;
        if (yy < 0 || yy >= cv->h || sy + j >= src->h || sy + j < 0) continue;
        const Cell *row = &CELL(src, 0, sy + j);
        for (int i = 0; i < w; i++) {
            int xx = x + i;
            if (xx >= 0 && xx < cv->w && sx + i < src->w && sx + i >= 0) {
                Cell cell = row[sx + i];
                if (cell.ch == 0 && i == 0) {
                    cell.ch = ' ';
                    cell.at &= 15u;
                }
                unpair(cv, xx, yy);
                CELL(cv, xx, yy) = cell;
            }
        }
    }
}

/* Make everything on the grid fainter, as behind a dialog: colours move towards their background and the dim
 * attribute is set (a terminal without colours shows that one instead). */
static void dim_all(Canvas *cv, double amount) {
    for (size_t i = 0; i < (size_t)cv->w * (size_t)cv->h; i++) {
        Cell *c = &cv->c[i];
        if (c->fg != NC && c->bg != NC) c->fg = mix(c->fg, c->bg, amount);
        c->at |= DIM;
    }
}

/* ---- sending a canvas to the terminal -------------------------------------------------------------------- */

typedef struct {
    int depth, ascii, w, h;
    Cell *shown;
} Screen;

static void screen_forget(Screen *s) {
    free(s->shown);
    s->shown = NULL;
    s->w = s->h = 0;
}

/* the plain text stand-in for a character, when the terminal cannot show it */
static char ascii_for(u32 c) {
    switch (c) {
    case 0x2500: return '-';
    case 0x2502: return '|';
    case 0x250c: case 0x2510: case 0x2514: case 0x2518: case 0x251c: case 0x2524: case 0x252c: case 0x2534: case 0x253c: return '+';
    case 0x2550: return '=';
    case 0x2551: return '|';
    case 0x2554: case 0x2557: case 0x255a: case 0x255d: case 0x2560: case 0x2563: case 0x2566: case 0x2569: case 0x256c:
    case 0x2564: case 0x2567: return '+';
    case 0x2588: return '#';
    case 0x2580: return '\'';
    case 0x2584: return '_';
    case 0x258c: return '[';
    case 0x2590: return ']';
    case 0x2591: return '.';
    case 0x2592: return ':';
    case 0x2593: return '%';
    case 0x25cf: return '*';
    case 0x25cb: return 'o';
    case 0x25a0: return '#';
    case 0x25a1: return 'o';
    case 0x25ba: return '>';
    case 0x25c4: return '<';
    case 0x25b2: return '^';
    case 0x25bc: return 'v';
    case 0x2191: return '^';
    case 0x2193: return 'v';
    case 0x2190: return '<';
    case 0x2192: return '>';
    case 0x00b7: return '.';
    case 0x2022: return '*';
    case 0x00d7: return 'x';
    case 0x2026: return '~';
    default: return '?';
    }
}

static void emit_cell(Buf *o, const Cell *c, int ascii) {
    char tmp[4];
    if (c->ch == 0) return; /* the right half of a wide character is drawn with its left half */
    if (ascii) {
        if (c->ch < 128) {
            bputc(o, (char)c->ch);
        } else {
            char a = ascii_for(c->ch);
            bputc(o, a);
            if (cpw(c->ch) == 2) bputc(o, a); /* keep every column where it was */
        }
        return;
    }
    bput(o, tmp, (size_t)u8put(tmp, c->ch));
    emit_marks(o, CELL_MARK(*c));
}

#define GAP 8 /* unchanged cells that are cheaper to send again than to move the cursor over */

/* Append the escape sequences that turn what is on the terminal into cv. Nothing is added if nothing changed. */
static void screen_draw(Screen *s, const Canvas *cv, Buf *o) {
    int full = !s->shown || s->w != cv->w || s->h != cv->h;
    size_t start = o->n;
    unsigned cur_at = 0;
    long cur_f = -1, cur_b = -1; /* what the terminal is set to right now: every frame ends with a reset */
    if (full) bputs(o, "\x1b[0m\x1b[2J");
    for (int y = 0; y < cv->h; y++) {
        const Cell *row = &CELL(cv, 0, y), *old = full ? NULL : s->shown + (size_t)y * (size_t)s->w;
        int x = 0, w = cv->w;
        while (x < w) {
            int a, b;
            if (old) {
                while (x < w && cell_same(&old[x], &row[x])) x++;
                if (x >= w) break;
                a = b = x;
                for (int k = x + 1, gap = 0; k < w && gap <= GAP; k++) {
                    if (cell_same(&old[k], &row[k])) {
                        gap++;
                    } else {
                        b = k;
                        gap = 0;
                    }
                }
                if (a > 0 && row[a].ch == 0) a--;
                if (b + 1 < w && row[b + 1].ch == 0) b++;
            } else {
                a = 0;
                b = w - 1;
            }
            bprintf(o, "\x1b[%d;%dH", y + 1, a + 1);
            for (int k = a; k <= b; k++) {
                const Cell *c = &row[k];
                if (c->ch == 0) continue;
                unsigned at = CELL_ATTRS(*c) & (unsigned)(BOLD | UNDER | REV | (s->depth ? 0 : DIM));
                long f, g;
                resolve(s->depth, c->fg, c->bg, &f, &g);
                if (at != cur_at) { /* the attributes changed: start again from nothing */
                    bputs(o, "\x1b[0");
                    if (at & BOLD) bputs(o, ";1");
                    if (at & DIM) bputs(o, ";2");
                    if (at & UNDER) bputs(o, ";4");
                    if (at & REV) bputs(o, ";7");
                    if (f >= 0) {
                        bputc(o, ';');
                        colour_param(o, s->depth, 0, f);
                    }
                    if (g >= 0) {
                        bputc(o, ';');
                        colour_param(o, s->depth, 1, g);
                    }
                    bputc(o, 'm');
                    cur_at = at;
                    cur_f = f;
                    cur_b = g;
                } else if (f != cur_f || g != cur_b) {
                    bputs(o, "\x1b[");
                    if (f != cur_f) colour_param(o, s->depth, 0, f);
                    if (f != cur_f && g != cur_b) bputc(o, ';');
                    if (g != cur_b) colour_param(o, s->depth, 1, g);
                    bputc(o, 'm');
                    cur_f = f;
                    cur_b = g;
                }
                emit_cell(o, c, s->ascii);
            }
            x = b + 1;
        }
    }
    if (!s->shown || (size_t)s->w * (size_t)s->h != (size_t)cv->w * (size_t)cv->h)
        s->shown = (Cell *)xrealloc(s->shown, sizeof(Cell) * ((size_t)cv->w * (size_t)cv->h + 1));
    memcpy(s->shown, cv->c, sizeof(Cell) * (size_t)cv->w * (size_t)cv->h);
    s->w = cv->w;
    s->h = cv->h;
    if (o->n > start) bputs(o, "\x1b[0m");
}

/* ------------------------------------------------------------------------------------------------------------- *
 * the keyboard
 * ------------------------------------------------------------------------------------------------------------- */

/* A key is a code point, or one of these. */
enum {
    K_BASE = 0x110000,
    K_ENTER = K_BASE, K_TAB, K_BS, K_ESC, K_UP, K_DOWN, K_LEFT, K_RIGHT, K_HOME, K_END, K_PGUP, K_PGDN, K_INS, K_DEL, K_BTAB,
    K_F1, K_F2, K_F3, K_F4, K_F5,
    K_CTRL_A, K_CTRL_C, K_CTRL_D, K_CTRL_E, K_CTRL_K, K_CTRL_L, K_CTRL_S, K_CTRL_U, K_CTRL_W
};

/* what a control character on its own means */
static u32 ctrl_key(u32 c) {
    switch (c) {
    case '\r': case '\n': return K_ENTER;
    case '\t': return K_TAB;
    case 0x7f: case 0x08: return K_BS;
    case 0x03: return K_CTRL_C;
    case 0x13: return K_CTRL_S;
    case 0x15: return K_CTRL_U;
    case 0x01: return K_CTRL_A;
    case 0x05: return K_CTRL_E;
    case 0x0c: return K_CTRL_L;
    case 0x1b: return K_ESC;
    case 0x04: return K_CTRL_D;
    case 0x0b: return K_CTRL_K;
    case 0x17: return K_CTRL_W;
    default: return c;
    }
}

#if !defined(_WIN32) || defined(STUDY_LOG_TEST)
static u32 csi_key(int final) {
    switch (final) {
    case 'A': return K_UP;
    case 'B': return K_DOWN;
    case 'C': return K_RIGHT;
    case 'D': return K_LEFT;
    case 'H': return K_HOME;
    case 'F': return K_END;
    case 'Z': return K_BTAB;
    case 'P': return K_F1;
    case 'Q': return K_F2;
    case 'R': return K_F3;
    case 'S': return K_F4;
    default: return 0;
    }
}

static u32 tilde_key(const unsigned char *p, int n) {
    static const struct {
        const char *code;
        u32 key;
    } table[] = {{"1", K_HOME}, {"7", K_HOME}, {"4", K_END}, {"8", K_END}, {"2", K_INS}, {"3", K_DEL}, {"5", K_PGUP},
                 {"6", K_PGDN}, {"11", K_F1}, {"12", K_F2}, {"13", K_F3}, {"14", K_F4}, {"15", K_F5}};
    int len = 0;
    while (len < n && p[len] != ';') len++;
    for (int i = 0; i < COUNT(table); i++)
        if ((int)strlen(table[i].code) == len && memcmp(table[i].code, p, (size_t)len) == 0) return table[i].key;
    return 0;
}

/* Turn raw terminal bytes into keys. What is not a whole key yet stays at the front of buf (n says how much).
 * A lone Escape is only reported once flush is true (nothing else arrived right after it). */
static int parse_keys(unsigned char *buf, int *n_io, int flush, u32 *keys, int cap) {
    int i = 0, n = *n_io, count = 0;
    while (i < n && count < cap) {
        unsigned b = buf[i];
        if (b == 0x1b) {
            if (i + 1 >= n) {
                if (!flush) break;
                keys[count++] = K_ESC;
                i++;
                continue;
            }
            if (buf[i + 1] == '[' || buf[i + 1] == 'O') { /* ESC [ ... or ESC O ... */
                int j = i + 2;
                while (j < n && !(buf[j] >= 0x40 && buf[j] <= 0x7e)) j++;
                if (j >= n) {
                    if (!flush) break;
                    keys[count++] = K_ESC;
                    i++;
                    continue;
                }
                int final = buf[j];
                u32 key = 0;
                if (final == '~') key = tilde_key(buf + i + 2, j - (i + 2));
                else if (strchr("ABCDHFZ", final) || (strchr("PQRS", final) && buf[i + 1] == 'O')) key = csi_key(final);
                if (key) keys[count++] = key;
                i = j + 1;
                continue;
            }
            keys[count++] = K_ESC; /* Escape followed by a letter (Alt+letter): treat the Escape on its own */
            i++;
            continue;
        }
        if (b < 0x80) {
            keys[count++] = (b < 32 || b == 127) ? ctrl_key(b) : b;
            i++;
            continue;
        }
        int size = (b >= 0xc0 && b < 0xe0) ? 2 : (b >= 0xe0 && b < 0xf0) ? 3 : (b >= 0xf0 && b < 0xf8) ? 4 : 1;
        if (i + size > n) {
            if (!flush) break;
            i = n;
            continue;
        }
        if (size > 1) {
            const char *p = (const char *)buf + i, *q = p;
            u32 c = u8next(&q);
            if (c != 0xfffd && q - p == size) keys[count++] = c;
            else if (c == 0xfffd && size == 3 && buf[i] == 0xef && buf[i + 1] == 0xbf && buf[i + 2] == 0xbd) keys[count++] = c;
        }
        i += size;
    }
    memmove(buf, buf + i, (size_t)(n - i));
    *n_io = n - i;
    return count;
}
#endif

#if defined(_WIN32) || defined(STUDY_LOG_TEST)
/* A key press of the Windows console: the character it made (or 0), its virtual key code and the shift state. */
static u32 win_key(unsigned ch, unsigned vk, unsigned state) {
    if (ch) return ctrl_key(ch);
    switch (vk) {
    case 0x26: return K_UP;
    case 0x28: return K_DOWN;
    case 0x25: return K_LEFT;
    case 0x27: return K_RIGHT;
    case 0x24: return K_HOME;
    case 0x23: return K_END;
    case 0x21: return K_PGUP;
    case 0x22: return K_PGDN;
    case 0x2e: return K_DEL;
    case 0x2d: return K_INS;
    case 0x70: return K_F1;
    case 0x71: return K_F2;
    case 0x72: return K_F3;
    case 0x73: return K_F4;
    case 0x74: return K_F5;
    default: (void)state; return 0;
    }
}
#endif

/* ------------------------------------------------------------------------------------------------------------- *
 * the terminal itself: full-screen mode, its own screen, no cursor, raw keys; everything is put back on exit
 * ------------------------------------------------------------------------------------------------------------- */

static volatile sig_atomic_t g_signal = 0; /* set by SIGTERM, SIGHUP and SIGINT: the program leaves cleanly */
static int term_on = 0;
#define ENTER_SEQ "\x1b[?1049h\x1b[?25l\x1b[?7l\x1b[0m\x1b[2J"
#define LEAVE_SEQ "\x1b[0m\x1b[?7h\x1b[?25h\x1b[?1049l"

#ifdef _WIN32
static HANDLE h_in, h_out;
static DWORD saved_in, saved_out;

static void term_write(const char *s, size_t n) {
    static wchar_t *wide;
    static int wcap;
    while (n > 0) {
        size_t part = n < 8192 ? n : 8192;
        while (part > 1 && part < n && ((u8)s[part] & 0xc0) == 0x80) part--; /* do not cut a character in two */
        int need = MultiByteToWideChar(CP_UTF8, 0, s, (int)part, NULL, 0);
        if (need > wcap) {
            wcap = need + 64;
            wide = (wchar_t *)xrealloc(wide, sizeof(wchar_t) * (size_t)wcap);
        }
        MultiByteToWideChar(CP_UTF8, 0, s, (int)part, wide, need);
        for (int done = 0; done < need;) {
            DWORD wrote = 0;
            if (!WriteConsoleW(h_out, wide + done, (DWORD)(need - done), &wrote, NULL) || wrote == 0) return;
            done += (int)wrote;
        }
        s += part;
        n -= part;
    }
}

static void term_size(int *cols, int *rows) {
    CONSOLE_SCREEN_BUFFER_INFO info;
    *cols = 80;
    *rows = 24;
    if (GetConsoleScreenBufferInfo(h_out, &info)) {
        *cols = info.srWindow.Right - info.srWindow.Left + 1;
        *rows = info.srWindow.Bottom - info.srWindow.Top + 1;
    }
}

/* Ctrl+Break (and Ctrl+C if the console still passes it on) ask the program to leave, the way SIGINT does elsewhere. The
 * handler runs on another thread; the main loop looks at g_signal at least four times a second. */
static BOOL WINAPI on_console_event(DWORD type) {
    if (type == CTRL_C_EVENT || type == CTRL_BREAK_EVENT) {
        g_signal = SIGINT;
        return TRUE;
    }
    return FALSE; /* closing the window, logging off ...: the system's own way */
}

static void term_restore(void) {
    if (!term_on) return;
    term_on = 0;
    term_write(LEAVE_SEQ, strlen(LEAVE_SEQ));
    SetConsoleMode(h_in, saved_in | 0x0080); /* (without this flag the quick-edit setting inside saved_in is ignored) */
    SetConsoleMode(h_out, saved_out);
    SetConsoleCtrlHandler(on_console_event, FALSE);
}

static int term_open(char *err, size_t errsz) {
    DWORD mode;
    h_in = GetStdHandle(STD_INPUT_HANDLE);
    h_out = GetStdHandle(STD_OUTPUT_HANDLE);
    if (!GetConsoleMode(h_out, &mode) || !GetConsoleMode(h_in, &saved_in)) {
        snprintf(err, errsz, "This window is not a console that Study Tracker can draw in. Start it from a command prompt, "
                             "PowerShell or Windows Terminal window.");
        return 0;
    }
    saved_out = mode;
    /* processed output + virtual terminal; and no wrapping to the next row at the end of a row (the last cell of the
     * last row can be written without the window scrolling) */
    if (!SetConsoleMode(h_out, (mode | 0x0005) & ~0x0002u)) {
        snprintf(err, errsz, "This console cannot show colours. Study Tracker needs Windows 10 or newer, ideally in Windows Terminal.");
        return 0;
    }
    /* keys come as events: no line editing, no echo, no Ctrl+C handling, no mouse selection; window changes are reported */
    SetConsoleMode(h_in, (saved_in | 0x0080 | 0x0008) & ~(0x0001u | 0x0002u | 0x0004u | 0x0010u | 0x0040u | 0x0200u));
    SetConsoleCtrlHandler(on_console_event, TRUE);
    term_on = 1;
    atexit(term_emergency_restore);
    term_write(ENTER_SEQ, strlen(ENTER_SEQ));
    return 1;
}

/* Wait up to timeout_ms for keys. Returns how many keys were put into keys (maybe none). */
static int term_keys(int timeout_ms, u32 *keys, int cap) {
    static unsigned high; /* the first half of a character outside the basic plane */
    int count = 0;
    ULONGLONG end = GetTickCount64() + (ULONGLONG)(timeout_ms > 0 ? timeout_ms : 0);
    for (;;) {
        DWORD waiting = 0;
        GetNumberOfConsoleInputEvents(h_in, &waiting);
        while (waiting > 0 && count < cap - 1) {
            INPUT_RECORD rec;
            DWORD got = 0;
            if (!ReadConsoleInputW(h_in, &rec, 1, &got) || got == 0) break;
            waiting--;
            if (rec.EventType != KEY_EVENT || !rec.Event.KeyEvent.bKeyDown) continue;
            KEY_EVENT_RECORD *k = &rec.Event.KeyEvent;
            unsigned ch = k->uChar.UnicodeChar, vk = k->wVirtualKeyCode, st = k->dwControlKeyState;
            u32 key;
            if (ch >= 0xd800 && ch < 0xdc00) {
                high = ch;
                continue;
            }
            if (ch >= 0xdc00 && ch < 0xe000) {
                key = high ? 0x10000 + (((u32)high - 0xd800) << 10) + (ch - 0xdc00) : 0xfffd;
                high = 0;
            } else if (vk == 0x09 && (st & 0x0010)) { /* Shift+Tab */
                key = K_BTAB;
            } else {
                key = win_key(ch, vk, st);
            }
            if (key) { /* a key that is held down can arrive as one event with a repeat count */
                int again = k->wRepeatCount > 1 ? (k->wRepeatCount < 32 ? k->wRepeatCount : 32) : 1;
                while (again-- > 0 && count < cap) keys[count++] = key;
            }
        }
        if (count > 0) return count;
        ULONGLONG now = GetTickCount64();
        if (now >= end) return 0;
        DWORD r = WaitForSingleObject(h_in, (DWORD)(end - now));
        if (r != WAIT_OBJECT_0) return 0;
        {
            /* something arrived that is not a key (a resize, a mouse move): let the caller look at the size */
            DWORD n2 = 0;
            GetNumberOfConsoleInputEvents(h_in, &n2);
            if (n2 > 0) {
                INPUT_RECORD peek;
                DWORD got = 0;
                if (PeekConsoleInputW(h_in, &peek, 1, &got) && got && peek.EventType == WINDOW_BUFFER_SIZE_EVENT) {
                    ReadConsoleInputW(h_in, &peek, 1, &got);
                    return 0;
                }
            }
        }
    }
}
#else
static struct termios saved_tio;
static int tio_saved = 0;
static unsigned char kbuf[8192];
static int kn = 0;

static void term_write(const char *s, size_t n) {
    while (n > 0) {
        ssize_t w = write(1, s, n);
        if (w < 0) {
            if (errno == EINTR || errno == EAGAIN) continue;
            g_signal = SIGHUP; /* the terminal went away */
            return;
        }
        s += w;
        n -= (size_t)w;
    }
}

static void term_size(int *cols, int *rows) {
    struct winsize ws;
    int c = 0, r = 0;
    const char *e;
    if (ioctl(1, TIOCGWINSZ, &ws) == 0 && ws.ws_col > 0 && ws.ws_row > 0) {
        c = ws.ws_col;
        r = ws.ws_row;
    }
    if (c <= 0 && (e = getenv("COLUMNS")) && atoi(e) > 0) c = atoi(e);
    if (r <= 0 && (e = getenv("LINES")) && atoi(e) > 0) r = atoi(e);
    *cols = c > 0 ? c : 80;
    *rows = r > 0 ? r : 24;
}

static void term_restore(void) {
    if (!term_on) return;
    term_on = 0;
    {
        const char *s = LEAVE_SEQ;
        size_t n = strlen(s);
        while (n > 0) { /* by hand: this may run from a failing program */
            ssize_t w = write(1, s, n);
            if (w <= 0) break;
            s += w;
            n -= (size_t)w;
        }
    }
    if (tio_saved) {
        tcflush(0, TCIFLUSH);
        tcsetattr(0, TCSADRAIN, &saved_tio);
    }
}

static void on_signal(int sig) { g_signal = sig; }
static void on_winch(int sig) { (void)sig; }

static int term_open(char *err, size_t errsz) {
    struct termios raw;
    struct sigaction sa;
    if (!isatty(0) || !isatty(1)) {
        snprintf(err, errsz, "Study Tracker needs a real terminal window. Start it from a command prompt, PowerShell or Terminal window.");
        return 0;
    }
    if (tcgetattr(0, &saved_tio) != 0) {
        snprintf(err, errsz, "This window is not a terminal that Study Tracker can draw in.");
        return 0;
    }
    tio_saved = 1;
    raw = saved_tio;
    raw.c_iflag &= ~(tcflag_t)(IXON | ICRNL | INLCR | IGNCR | ISTRIP | BRKINT);
    raw.c_lflag &= ~(tcflag_t)(ECHO | ICANON | ISIG | IEXTEN);
    raw.c_cc[VMIN] = 1;
    raw.c_cc[VTIME] = 0;
    tcsetattr(0, TCSADRAIN, &raw);
    memset(&sa, 0, sizeof sa);
    sigemptyset(&sa.sa_mask);
    sa.sa_handler = on_signal; /* no SA_RESTART: a signal wakes the wait for keys at once */
    sigaction(SIGTERM, &sa, NULL);
    sigaction(SIGHUP, &sa, NULL);
    sigaction(SIGINT, &sa, NULL);
    sa.sa_handler = on_winch;
    sigaction(SIGWINCH, &sa, NULL);
    signal(SIGPIPE, SIG_IGN);
    term_on = 1;
    atexit(term_emergency_restore);
    term_write(ENTER_SEQ, strlen(ENTER_SEQ));
    return 1;
}

static int read_more(void) {
    ssize_t got = read(0, kbuf + kn, sizeof kbuf - (size_t)kn);
    if (got > 0) {
        kn += (int)got;
        return 1;
    }
    if (got == 0 || (errno != EINTR && errno != EAGAIN)) return -1; /* the terminal went away */
    return 0;
}

/* Is there something to read from the keyboard within timeout_ms? (select, not poll: select is the one that works for
 * terminals on every system, macOS included. A closed terminal counts as readable: reading it says so.) */
static int input_ready(int timeout_ms) {
    fd_set readable;
    struct timeval tv;
    FD_ZERO(&readable);
    FD_SET(0, &readable);
    tv.tv_sec = timeout_ms / 1000;
    tv.tv_usec = (timeout_ms % 1000) * 1000;
    return select(1, &readable, NULL, NULL, &tv) > 0;
}

/* Wait up to timeout_ms for keys. Returns how many keys were put into keys (maybe none). */
static int term_keys(int timeout_ms, u32 *keys, int cap) {
    int count = 0;
    if (input_ready(timeout_ms) && read_more() < 0) {
        keys[0] = K_CTRL_C;
        return 1;
    }
    count = parse_keys(kbuf, &kn, 0, keys, cap);
    if (kn > 0) { /* a lone Escape, or a key sequence that is still arriving: give it a moment */
        if (input_ready(40)) read_more();
        count += parse_keys(kbuf, &kn, 1, keys + count, cap - count);
        kn = 0;
    }
    return count;
}
#endif

static void term_emergency_restore(void) { term_restore(); }

static void term_title(const char *text) {
    Arena a = {0};
    Buf b = {0};
    bputs(&b, "\x1b]0;");
    bputs(&b, clean(&a, text));
    bputc(&b, 7);
    term_write(b.p, b.n);
    free(b.p);
    afree(&a);
}

/* ------------------------------------------------------------------------------------------------------------- *
 * the look: light text and a little colour on a pure black screen, like a console window (colours are 0xRRGGBB)
 * ------------------------------------------------------------------------------------------------------------- */

typedef struct {
    u32 bg, text, title, soft, faint, line, accent, sel, ghost, ok, warn, hot, ok_bg, warn_bg, hot_bg, chart, none;
    u32 heat[5], palette[8];
} Theme;

static const Theme THEME = {
    0x000000,                         /* bg: the whole screen */
    0xe6e6e6,                         /* text: normal text */
    0xffffff,                         /* title: panel titles and headings (they are also bold) */
    0xa8a8a8,                         /* soft: captions and labels */
    0x5e5e5e,                         /* faint: empty bars, rules and dots */
    0x707070,                         /* line: the thin frames */
    0xffb000,                         /* accent: amber: keys, the current tab, the chronometer when it is paused */
    0x262626,                         /* sel: the background of the row you are on */
    0x222222,                         /* ghost: the segments of the digits that are switched off */
    0x7fe0a8, 0xffcf5a, 0xff9c94,     /* ok, warn, hot: the pace labels ... */
    0x0c2a1b, 0x2b2205, 0x3a100f,     /* ... and what they sit on */
    0x3fa66b,                         /* chart: green: the chronometer while it runs, and bars with no subject */
    0x8a8a8a,                         /* none: a session without a subject */
    {0x1c1c1c, 0x2f8a58, 0x37a068, 0x4fc080, 0xa8f0c6},
    {0x4a8fd6, 0xd9742f, 0x1aa38c, 0xbd8a10, 0xd4649c, 0x4f9e38, 0x8f78d6, 0xda585c}};

/* The same look for a terminal with 16 colours: it cannot show subtle greys or tints, so the subjects get eight
 * colours it really has, the pace labels lose their tint and the row you are on is marked by its bar alone. */
static Theme theme16(void) {
    static const u32 palette[8] = {0x5c5cff, 0xcdcd00, 0x00cdcd, 0xffff00, 0xff00ff, 0x00ff00, 0xcd00cd, 0xff0000};
    static const u32 heat[5] = {0x7f7f7f, 0x00cd00, 0x00cd00, 0x00ff00, 0x00ff00};
    Theme t = THEME;
    t.ok = 0x00ff00;
    t.warn = 0xffff00;
    t.hot = 0xff0000;
    t.ok_bg = t.warn_bg = t.hot_bg = 0x000000;
    t.sel = 0x000000;
    t.chart = 0x00cd00;
    memcpy(t.heat, heat, sizeof heat);
    memcpy(t.palette, palette, sizeof palette);
    return t;
}

/* the colour of a subject (its colour number), or of a session that has none (a negative number) */
static u32 th_subject(const Theme *t, int index) { return index >= 0 ? t->palette[index % 8] : t->none; }

/* ------------------------------------------------------------------------------------------------------------- *
 * big digits in the style of a seven-segment display
 * ------------------------------------------------------------------------------------------------------------- */

/* How thick the strokes of the digits are, as a percentage of the height of a digit: 8 is light, 11 is medium,
 * 14 is bold. The digits always grow to fill the room, and their strokes grow with them. */
#define DIGIT_WEIGHT 11
#define MIN_DIGIT_ROWS 5
#define MAX_DIGIT_ROWS 25
#define FULL 0x2588u

/* A digit is drawn with half blocks, so a "pixel" is one column wide and half a row tall: about square, because a
 * character is about twice as tall as it is wide. A digit that is size rows tall has 2 * size pixel rows.
 *      a
 *    f   b
 *      g
 *    e   c
 *      d                                                                                                        */
enum { SEG_A = 1, SEG_B = 2, SEG_C = 4, SEG_D = 8, SEG_E = 16, SEG_F = 32, SEG_G = 64 };
static const unsigned char SEGMENTS[10] = {
    SEG_A | SEG_B | SEG_C | SEG_D | SEG_E | SEG_F, SEG_B | SEG_C,
    SEG_A | SEG_B | SEG_G | SEG_E | SEG_D,         SEG_A | SEG_B | SEG_G | SEG_C | SEG_D,
    SEG_F | SEG_G | SEG_B | SEG_C,                 SEG_A | SEG_F | SEG_G | SEG_C | SEG_D,
    SEG_A | SEG_F | SEG_G | SEG_E | SEG_D | SEG_C, SEG_A | SEG_B | SEG_C,
    SEG_A | SEG_B | SEG_C | SEG_D | SEG_E | SEG_F | SEG_G, SEG_A | SEG_B | SEG_C | SEG_D | SEG_F | SEG_G};

/* Columns of one digit that is size rows tall: round(size * 1.1), halves up. */
static int digit_width(int size) { return (11 * size + 5) / 10; }

/* Thickness of the segments in pixels: a pixel is a column wide, so this is also the number of columns. */
static int stroke(int size) { return imax(2, (2 * DIGIT_WEIGHT * size + 50) / 100); }

static int digit_gap(int size) { return 1 + (size >= 9) + (size >= 19); }
static int colon_width(int size) { return stroke(size); }

/* Columns taken by a readout like 01:25:09 in digits that are size rows tall. */
static int clock_width(int size, const char *text) {
    int w = 0, n = 0;
    for (; *text; text++, n++) w += *text == ':' ? colon_width(size) : digit_width(size);
    return w + digit_gap(size) * (n - 1);
}

#define MAX_PIX_W 40
#define MAX_PIX_H (2 * MAX_DIGIT_ROWS + 2)

/* One digit or colon as rows of booleans, two for every row of text (grid[row][col], MAX_PIX_W apart). With
 * lit_only false every segment is on: that is the unlit display behind the digit. Returns the width. */
static int digit_pixels(char ch, int size, int lit_only, unsigned char grid[MAX_PIX_H][MAX_PIX_W]) {
    int h = 2 * size, t = stroke(size), w, r, c;
    if (h > MAX_PIX_H) h = MAX_PIX_H;
    if (ch == ':') {
        w = imin(t, MAX_PIX_W);
        for (r = 0; r < h; r++) memset(grid[r], 0, (size_t)w);
        int tops[2] = {h / 4 - t / 2, 3 * h / 4 - t / 2};
        for (int k = 0; k < 2; k++)
            for (r = tops[k]; r < tops[k] + t && r < h; r++)
                if (r >= 0) memset(grid[r], 1, (size_t)w);
        return w;
    }
    w = imin(digit_width(size), MAX_PIX_W);
    int mid = (h - t) / 2; /* where the middle bar starts */
    unsigned on = (ch >= '0' && ch <= '9') ? SEGMENTS[ch - '0'] : 0;
    if (!lit_only) on = 127;
    for (r = 0; r < h; r++) memset(grid[r], 0, (size_t)w);
#define PAINT(c0, c1, r0, r1)                                                                                     \
    for (r = (r0); r < (r1) && r < h; r++)                                                                         \
        for (c = (c0); c < (c1) && c < w; c++)                                                                     \
            if (r >= 0 && c >= 0) grid[r][c] = 1;
    if (on & SEG_A) PAINT(1, w - 1, 0, t)
    if (on & SEG_G) PAINT(1, w - 1, mid, mid + t)
    if (on & SEG_D) PAINT(1, w - 1, h - t, h)
    if (on & SEG_F) PAINT(0, t, t, mid)
    if (on & SEG_B) PAINT(w - t, w, t, mid)
    if (on & SEG_E) PAINT(0, t, mid + t, h - t)
    if (on & SEG_C) PAINT(w - t, w, mid + t, h - t)
#undef PAINT
    return w;
}

/* Put the character that shows two pixels, one above the other. Each is 0 (off), 1 (lit) or 2 (unlit); the
 * colours say how to draw 1 and 2. An unlit half is always the background, so backgrounds stay grey. */
static void pixel_cell(Canvas *cv, int x, int y, int top, int low, u32 lit, u32 unlit, u32 bg) {
    if (!top && !low) return;
    if (top == low) put_rep(cv, x, y, FULL, 1, top == 1 ? lit : unlit, bg, 0);
    else if (!low) put_rep(cv, x, y, 0x2580, 1, top == 1 ? lit : unlit, bg, 0);
    else if (!top) put_rep(cv, x, y, 0x2584, 1, low == 1 ? lit : unlit, bg, 0);
    else put_rep(cv, x, y, top == 1 ? 0x2580 : 0x2584, 1, lit, unlit, 0); /* one half lit and the other one not */
}

/* A big readout. The segments that are off are drawn faintly in ghost (NC for none), like on a real display. */
static void draw_clock(Canvas *cv, int x, int y, const char *text, int size, u32 fg, u32 ghost, u32 bg) {
    static unsigned char lit[MAX_PIX_H][MAX_PIX_W], back[MAX_PIX_H][MAX_PIX_W];
    if (size > MAX_DIGIT_ROWS) size = MAX_DIGIT_ROWS;
    for (; *text; text++) {
        int w = digit_pixels(*text, size, 1, lit), has_back = ghost != NC && *text != ':';
        if (has_back) digit_pixels(*text, size, 0, back);
        for (int r = 0; r < size; r++)
            for (int c = 0; c < w; c++) {
                int pair[2];
                for (int k = 0; k < 2; k++) {
                    int row = 2 * r + k;
                    pair[k] = lit[row][c] ? 1 : (has_back && back[row][c]) ? 2 : 0;
                }
                pixel_cell(cv, x + c, y + r, pair[0], pair[1], fg, ghost, bg);
            }
        x += w + digit_gap(size);
    }
}

/* ------------------------------------------------------------------------------------------------------------- *
 * a stopwatch drawn with single thin lines (its outline shows the state, its hand goes once round in an hour)
 * ------------------------------------------------------------------------------------------------------------- */

/* A character is about twice as tall as it is wide, so 2 * rows - 1 columns look as wide as rows rows are tall. */
static int stopwatch_width(int rows) { return 2 * rows - 1; }

typedef struct {
    int dx, dy;
    u32 ch;
} HandCell;

enum { M_L = 1, M_R = 2, M_U = 4, M_D = 8 };

/* the thin line character that joins a cell to two of its neighbours */
static u32 join_char(int mask) {
    switch (mask) {
    case M_L | M_R: return 0x2500;
    case M_U | M_D: return 0x2502;
    case M_L | M_U: return 0x2518;
    case M_L | M_D: return 0x2510;
    case M_R | M_U: return 0x2514;
    default: return 0x250c; /* M_R | M_D */
    }
}

static int opposite(int move) { return move == M_L ? M_R : move == M_R ? M_L : move == M_U ? M_D : M_U; }

#define HAND_MAX 600

/* The hand as cells counted from the middle of the stopwatch. It is a thin staircase of line characters that
 * points to the time on the chronometer, and it takes an hour to go once round: 0:00 is 12, 0:15 is 3, 0:30 is 6
 * and 0:45 is 9. A step walks along the grid, one cell sideways or one cell up or down, whichever keeps it closest
 * to the straight line. Where the hand points to 12, 3, 6 or 9 it is one straight line. */
static int hand_cells(int rows, ll seconds, HandCell *out) {
    double reach = ((double)(stopwatch_width(rows) - 2) / 2.0 < (double)rows - 2.0 ? (double)(stopwatch_width(rows) - 2) / 2.0
                                                                                 : (double)rows - 2.0) - 2.5;
    double s, c;
    ll tenths = floormod(seconds, 3600); /* a tenth of a degree for every second: 3600 seconds make a turn */
    sincos_tenths((int)tenths, &s, &c);
    /* rounded to a billionth, so that the shape does not depend on the last digit of the sine of this computer */
    double across = ffloor(reach * s * 1e9 + 0.5) / 1e9;     /* in columns */
    double down = ffloor(-reach * c / 2.0 * 1e9 + 0.5) / 1e9; /* in rows */
    double ax = fabs_(across), ay = fabs_(down);
    int sideways = 0, vertical = 0, n = 0, total = (int)(ax + 0.5) + (int)(ay + 0.5);
    int moves[HAND_MAX];
    if (total > HAND_MAX) total = HAND_MAX;
    for (int i = 0; i < total; i++) {
        if (ay < 1e-9 || (ax > 1e-9 && ((double)sideways + 0.5) / ax < ((double)vertical + 0.5) / ay)) {
            sideways++;
            moves[n++] = across > 0 ? M_R : M_L;
        } else {
            vertical++;
            moves[n++] = down > 0 ? M_D : M_U;
        }
    }
    int dx = 0, dy = 0;
    for (int i = 0; i < n; i++) {
        dx += (moves[i] == M_R) - (moves[i] == M_L);
        dy += (moves[i] == M_D) - (moves[i] == M_U);
        int ahead = i + 1 < n ? moves[i + 1] : moves[i];
        out[i].dx = dx;
        out[i].dy = dy;
        out[i].ch = join_char(opposite(moves[i]) | ahead);
    }
    return n;
}

/* A square stopwatch: a thin frame, a mark in the middle of each side, one hand that points to the time on the
 * chronometer (it goes once round in an hour and rests at 12 when the time is 0) and a dot in the centre. rows is
 * odd (so that there is a middle row). Returns the columns and rows it took. */
static void draw_stopwatch(Canvas *cv, int x, int y, int rows, u32 outline, u32 hand, ll seconds, int *out_w, int *out_h) {
    HandCell cells[HAND_MAX];
    rows -= 1 - rows % 2;
    int width = stopwatch_width(rows), mid_x = width / 2, mid_y = rows / 2;
    put_rep(cv, x, y, 0x250c, 1, outline, NC, 0);
    put_rep(cv, x + 1, y, 0x2500, width - 2, outline, NC, 0);
    put_rep(cv, x + width - 1, y, 0x2510, 1, outline, NC, 0);
    put_rep(cv, x, y + rows - 1, 0x2514, 1, outline, NC, 0);
    put_rep(cv, x + 1, y + rows - 1, 0x2500, width - 2, outline, NC, 0);
    put_rep(cv, x + width - 1, y + rows - 1, 0x2518, 1, outline, NC, 0);
    vline(cv, x, y + 1, rows - 2, 0x2502, outline, NC);
    vline(cv, x + width - 1, y + 1, rows - 2, 0x2502, outline, NC);
    put_rep(cv, x + mid_x, y, 0x252c, 1, outline, NC, 0);
    put_rep(cv, x + mid_x, y + rows - 1, 0x2534, 1, outline, NC, 0);
    put_rep(cv, x, y + mid_y, 0x251c, 1, outline, NC, 0);
    put_rep(cv, x + width - 1, y + mid_y, 0x2524, 1, outline, NC, 0);
    int n = hand_cells(rows, seconds, cells);
    for (int i = 0; i < n; i++) put_rep(cv, x + mid_x + cells[i].dx, y + mid_y + cells[i].dy, cells[i].ch, 1, hand, NC, 0);
    put_rep(cv, x + mid_x, y + mid_y, 0x25cf, 1, hand, NC, 0);
    if (out_w) *out_w = width;
    if (out_h) *out_h = rows;
}

/* ------------------------------------------------------------------------------------------------------------- *
 * small pieces: meters, bars, charts
 * ------------------------------------------------------------------------------------------------------------- */

static const u32 LEVEL_GLYPHS[5] = {0x00b7, 0x2591, 0x2592, 0x2593, 0x2588};

/* A horizontal bar. The unfilled part is shown as light shading. */
static void meter(Canvas *cv, int x, int y, int w, double fraction, u32 fg, u32 track) {
    if (w <= 0) return;
    double f = fraction < 0.0 ? 0.0 : fraction > 1.0 ? 1.0 : fraction;
    int halves = (int)half_up(f * w * 2), full = halves / 2, half = halves % 2;
    put_rep(cv, x, y, 0x2591, w, track, NC, 0);
    put_rep(cv, x, y, FULL, full, fg, NC, 0);
    if (half && full < w) put_rep(cv, x + full, y, 0x258c, 1, fg, NC, 0);
}

/* 0, 15m, 30m, 1h, 1.5h, 2h ... the same labels the web edition puts on its scale. */
static void axis_label(ll v, char *out, size_t cap) {
    if (!v) snprintf(out, cap, "0");
    else if (v < 3600) snprintf(out, cap, "%lldm", v / 60);
    else snprintf(out, cap, "%gh", (double)v / 3600.0);
}

static void chart_scale(double biggest, ll *step, ll *top) {
    static const ll steps[] = {900, 1800, 3600, 7200, 18000, 36000, 72000, 180000, 360000, 720000};
    ll s = 1800000;
    for (int i = 0; i < COUNT(steps); i++)
        if (biggest / (double)steps[i] <= 4) {
            s = steps[i];
            break;
        }
    double need = fceil(biggest / (double)s);
    *step = s;
    *top = (need < 2 ? 2 : (ll)need) * s;
}

/* Right-justify text in n columns (longer text is not cut). */
static void put_right(Canvas *cv, int x, int y, int n, const char *text, u32 fg) {
    int len = (int)strlen(text);
    if (len < n) put_rep(cv, x, y, ' ', n - len, fg, NC, 0);
    put(cv, x + (len < n ? n - len : 0), y, text, fg, NC, 0);
}

/* Vertical bars of study time with a scale on the left and labels underneath. Occupies w columns and h rows in total
 * (scale and labels included). Returns the rows left for the bars. */
static int bar_chart(Canvas *cv, int x, int y, int w, int h, const BarItem *items, int count, const Theme *th, u32 colour, int values) {
    int plot = h - 2; /* the labels take the last row, the baseline the one before */
    if (plot < 3 || w < 12 || count <= 0) return 0;
    double biggest = 0;
    for (int i = 0; i < count; i++)
        if (items[i].sec > biggest) biggest = items[i].sec;
    ll step, top;
    chart_scale(biggest, &step, &top);
    int aw = 5, room = w - aw;
    if (count > room) {
        items += count - room;
        count = room;
    }
    int slot = room / count, gap = slot >= 3 ? 1 : 0;
    int bw = imin(slot - gap, count <= 12 ? 10 : count <= 31 ? 4 : 99);
    bw = imax(1, bw);
    int left = x + aw + (room - slot * count) / 2, span = slot * count;
    char text[32];
    vline(cv, x + aw - 1, y, plot, 0x2502, th->faint, NC); /* the scale: a line with ticks and labels */
    put_rep(cv, x + aw - 1, y + plot, 0x2514, 1, th->faint, NC, 0);
    put_rep(cv, x + aw, y + plot, 0x2500, room, th->faint, NC, 0);
    put_right(cv, x, y + plot, aw - 2, "0", th->soft);
    for (ll v = step; v <= top; v += step) {
        int row = y + plot - (int)half_up((double)v / (double)top * plot);
        put_rep(cv, left, row, 0x00b7, span, th->faint, NC, 0);
        axis_label(v, text, sizeof text);
        put_right(cv, x, row, aw - 2, text, th->soft);
        put_rep(cv, x + aw - 1, row, 0x2524, 1, th->faint, NC, 0);
    }
    u32 ink = colour == NC ? th->chart : colour;
    int centre_end = -99;
    for (int i = 0; i < count; i++) {
        int bx = left + i * slot + (slot - bw) / 2;
        int level = (int)half_up(items[i].sec / (double)top * plot * 2);
        if (items[i].sec > 0) level = imax(1, level);
        for (int r = 0; r < level / 2; r++) put_rep(cv, bx, y + plot - 1 - r, FULL, bw, ink, NC, 0);
        if (level % 2) put_rep(cv, bx, y + plot - 1 - level / 2, 0x2584, bw, ink, NC, 0);
        if (values && slot >= 8 && items[i].sec > 0) {
            Arena a = {0};
            const char *t = dur(&a, items[i].sec);
            int above = y + plot - 1 - (level + 1) / 2;
            put(cv, left + i * slot + (slot - (int)strlen(t)) / 2, imax(y, above), t, th->text, NC, 0);
            afree(&a);
        }
        char label[16];
        snprintf(label, sizeof label, "%s", items[i].label);
        int len = (int)strlen(label);
        if (len && slot < len + 1 && count <= 12) {
            len = imin(len, imax(1, slot - 1)); /* narrow bars: Mon becomes M */
            label[len] = 0;
        }
        if (len) {
            int lx = left + i * slot + (int)floordiv(slot - len, 2);
            lx = imax(x + aw, imin(lx, x + w - len));
            if (lx > centre_end) {
                put(cv, lx, y + plot + 1, label, th->soft, NC, 0);
                centre_end = lx + len;
            }
        }
    }
    return plot;
}

/* ------------------------------------------------------------------------------------------------------------- *
 * the state of the program, and the dialogs that can be open on top of a tab
 * ------------------------------------------------------------------------------------------------------------- */

enum { T_CHRONO, T_PLANNER, T_STATS, T_SESSIONS, T_SUBJECTS, NTABS };
static const char *const TAB_NAME[NTABS] = {"Chronometer", "Planner", "Statistics", "Sessions", "Subjects"};
static const char *const SHORT_TABS[NTABS] = {"Chrono", "Planner", "Stats", "Sessions", "Subjects"};
static const char *const RANGE_NAME[4] = {"7 days", "30 days", "12 months", "All time"};
static const char *const COLOUR_NAMES[8] = {"Blue", "Orange", "Teal", "Ochre", "Rose", "Green", "Violet", "Red"};

enum { CUR_PLANNER, CUR_SESSIONS, CUR_SUBJECTS };

enum { F_TEXT, F_NUMBER, F_DATE, F_TIME, F_SELECT, F_CHOICE, F_COLOUR };

typedef struct {
    const char *value, *label;
} Opt;

/* One line of a form. The text is an array of code points, so the cursor moves by characters. */
typedef struct {
    const char *name, *label, *hint;
    int kind, required;
    u32 *text;
    int len, cap, pos;
    Opt *opts;
    int nopts, index;
} Field;

enum { FK_SUBJECT, FK_SESSION, FK_LONG, FK_EXPORT, FK_IMPORT }; /* which form it is */
enum { QA_DISCARD, QA_DELETE_SUBJECT, QA_DELETE_SESSION, QA_WRITE_EXPORT, QA_IMPORT }; /* what "yes" does */
enum { M_FORM = 1, M_QUESTION, M_NOTICE, M_HELP };

/* A dialog: a form, a yes or no question, a notice or the help. Everything it points to lives in its own arena. */
typedef struct Modal {
    int type;
    Arena ar;
    const char *title, *intro, *text, *save_label, *yes_label, *no_label;
    Field *fields;
    int nfields, focus;
    const char *error;
    int kind;           /* FK_ for a form, QA_ for a question */
    const char *ident;  /* the subject or session being edited or deleted, or the file to write */
    double number;      /* the first start of the chronometer, for the long session form */
    J *payload;         /* the data of a backup that was read, for the import question */
    int top;            /* the first line of the help that is shown */
} Modal;

typedef struct {
    int has, a, b; /* the rows of the page that should stay in view */
} Focus;

typedef struct App {
    Store store;
    Arena data_ar, spare_ar, fa; /* the data tree, the one a new tree is loaded into, and the scratch space of one frame */
    J *data;
    Stamp stamp;
    Model model;
    Plan plan;
    Stats stats;
    Summary summary;
    unsigned version;
    int have_plan, have_stats, have_summary;
    unsigned plan_v, stats_v, summary_v;
    Day plan_day, stats_day, summary_day;
    int stats_range;
    char *stats_key;
    int tab, range, days, follow, quit;
    int cursor[3], scroll[NTABS];
    char *pick, *saved, *stats_subject, *log_subject;
    char message[512];
    double message_until, checked;
    Modal *modal, *handling; /* handling: the dialog that is busy with a key right now */
    int w, h, depth, ascii;
    Theme theme;
    char export_dir[PATHMAX];
    Canvas screen, page;
    Focus focus;
    Screen term;
    Buf out;
} App;

static double app_now(void) { return now_sec(); }
static Day app_today(void) { return today_of(app_now()); }

/* seconds on the chronometer right now */
static double app_elapsed(const App *app) { return elapsed_of(&app->model.timer, app_now()); }

/* the subject with this id as an index (the first one when an id appears twice), or -1 */
static int app_subject(const App *app, const char *id) { return subject_index(&app->model, id); }

static int app_colour_of(const App *app, int si) { return si >= 0 && si < app->model.ns ? app->model.subs[si].color : -1; }

static const char *app_name_of(App *app, int si) {
    return si >= 0 && si < app->model.ns ? clean(&app->fa, app->model.subs[si].name) : "No subject";
}

static const char *app_name_of_id(App *app, const char *id) { return app_name_of(app, id ? app_subject(app, id) : -1); }

/* the options of the subject filters: all subjects, then every subject, then "no subject" when a session has none */
static int filter_options(const App *app, const char **opts, int cap) {
    int n = 0;
    opts[n++] = "";
    for (int i = 0; i < app->model.ns && n < cap - 1; i++) opts[n++] = app->model.subs[i].id;
    for (int i = 0; i < app->model.nr; i++)
        if (!app->model.rows[i].sid) {
            opts[n++] = "none";
            break;
        }
    return n;
}

/* a filter that is still valid, as the text that stands for it ("" when it is not) */
static const char *valid_filter(App *app, const char *value) {
    int ns = app->model.ns;
    const char **opts = (const char **)aalloc(&app->fa, sizeof(char *) * (size_t)(ns + 3));
    int n = filter_options(app, opts, ns + 3);
    for (int i = 0; i < n; i++)
        if (strcmp(opts[i], value) == 0) return value;
    return "";
}

/* the filter as the number the statistics use: -2 all subjects, -1 sessions with no subject, otherwise a subject */
static int filter_code(App *app, const char *value) {
    const char *v = valid_filter(app, value);
    if (!*v) return -2;
    if (strcmp(v, "none") == 0) return -1;
    return app_subject(app, v);
}

static const char *filter_label(App *app, const char *value) {
    const char *v = valid_filter(app, value);
    if (!*v) return "All subjects";
    if (strcmp(v, "none") == 0) return "No subject";
    return app_name_of_id(app, v);
}

static void app_ensure_plan(App *app) {
    Day today = app_today();
    if (app->have_plan && app->plan_v == app->version && app->plan_day == today) return;
    plan_build(&app->plan, &app->model, today);
    app->have_plan = 1;
    app->plan_v = app->version;
    app->plan_day = today;
}

static void app_ensure_summary(App *app) {
    Day today = app_today();
    if (app->have_summary && app->summary_v == app->version && app->summary_day == today) return;
    summary_build(&app->summary, &app->model, today);
    app->have_summary = 1;
    app->summary_v = app->version;
    app->summary_day = today;
}

/* the statistics, or NULL when there is nothing for this subject */
static Stats *app_stats(App *app) {
    Day today = app_today();
    const char *flt = valid_filter(app, app->stats_subject);
    if (!(app->have_stats && app->stats_v == app->version && app->stats_day == today && app->stats_range == app->range &&
          app->stats_key && strcmp(app->stats_key, flt) == 0)) {
        int code = filter_code(app, flt);
        app->stats.neverything = 0;
        stats_build(&app->stats, &app->model, app->range, code, today);
        app->have_stats = 1;
        app->stats_v = app->version;
        app->stats_day = today;
        app->stats_range = app->range;
        set_str(&app->stats_key, flt);
    }
    return app->stats.neverything ? &app->stats : NULL;
}

/* ------------------------------------------------------------------------------------------------------------- *
 * drawing helpers shared by the tabs
 * ------------------------------------------------------------------------------------------------------------- */

#define FMT(...) afmt(&app->fa, __VA_ARGS__)

/* text broken into lines of at most width columns (at least one line) */
static char **wrap(Arena *a, const char *text, int width, int *count) {
    char *t = clean(a, text);
    int cap = 8, n = 0;
    char **lines = (char **)aalloc(a, sizeof(char *) * (size_t)cap);
    char *line = astr(a, "");
    const char *p = t;
    for (;;) {
        const char *sp = strchr(p, ' ');
        char *word = astrn(a, p, sp ? (size_t)(sp - p) : strlen(p));
        if (*line && tw(line) + 1 + tw(word) > width) {
            if (n == cap) {
                char **bigger = (char **)aalloc(a, sizeof(char *) * (size_t)cap * 2);
                memcpy(bigger, lines, sizeof(char *) * (size_t)cap);
                lines = bigger;
                cap *= 2;
            }
            lines[n++] = line;
            line = astr(a, "");
        }
        line = !*line ? word : afmt(a, "%s %s", line, word);
        if (!sp) break;
        p = sp + 1;
    }
    if (n == cap) {
        char **bigger = (char **)aalloc(a, sizeof(char *) * (size_t)cap + sizeof(char *));
        memcpy(bigger, lines, sizeof(char *) * (size_t)cap);
        lines = bigger;
    }
    lines[n++] = line;
    if (width > 0) {
        for (int i = 0; i < n; i++) lines[i] = clip(a, lines[i], width);
    } else {
        n = 1;
        lines[0] = astr(a, "");
    }
    *count = n;
    return lines;
}

/* A thin frame that clears what is behind it. Content goes at (x + 2, y + 1), w - 4 columns wide. */
static void panel(Canvas *cv, int x, int y, int w, int h, const Theme *th, const char *title, u32 edge, int dbl) {
    fill(cv, x, y, w, h, th->bg, NC, ' ', 0);
    box(cv, x, y, w, h, edge == NC ? th->line : edge, th->bg, dbl, title, th->title, 0);
}

static int press_width(const char *key, const char *rest) { return 6 + tw(key) + 1 + tw(rest); }

/* A quiet hint such as "Press Space to start." with the key in the accent colour. Returns its width. */
static int press(Canvas *cv, int x, int y, const char *key, const char *rest, const Theme *th) {
    char *tail = (char *)xmalloc(strlen(rest) + 2);
    put(cv, x, y, "Press ", th->soft, NC, 0);
    put(cv, x + 6, y, key, th->accent, NC, BOLD);
    sprintf(tail, " %s", rest);
    put(cv, x + 6 + tw(key), y, tail, th->soft, NC, 0);
    free(tail);
    return press_width(key, rest);
}

/* The name of a tab or period: the current one is amber, bold and underlined, the others are grey. */
static void tab_label(Canvas *cv, int x, int y, const char *text, int active, const Theme *th) {
    if (active) put(cv, x, y, text, th->accent, NC, BOLD | UNDER);
    else put(cv, x, y, text, th->soft, NC, 0);
}

/* The pace label: coloured by how hard the pace is, and always spelled out. */
static int pill(Arena *a, Canvas *cv, int x, int y, const char *text, int level, const Theme *th) {
    u32 bg = level == PACE_OK ? th->ok_bg : level == PACE_WARM ? th->warn_bg : th->hot_bg;
    u32 fg = level == PACE_OK ? th->ok : level == PACE_WARM ? th->warn : th->hot;
    put(cv, x, y, afmt(a, " %s ", text), fg, bg, BOLD);
    return (int)strlen(text) + 2;
}

/* name on the left in soft text, value on the right */
static void value_line(Arena *a, Canvas *cv, int x, int y, int w, const char *name, const char *value, const Theme *th, int strong) {
    put(cv, x, y, clip(a, name, w), th->soft, NC, 0);
    const char *shown = clip(a, value, imax(0, w - tw(name) - 1));
    put(cv, x + w - tw(shown), y, shown, th->text, NC, strong ? BOLD : 0);
}

/* (x, width) of each of parts equal columns that together fill width */
static void column_spans(int width, int parts, int gap, int *xs, int *ws) {
    int room = width - gap * (parts - 1);
    int each = (int)floordiv(room, parts), extra = (int)floormod(room, parts), x = 0;
    for (int i = 0; i < parts; i++) {
        int size = each + (i < extra ? 1 : 0);
        xs[i] = x;
        ws[i] = size;
        x += size + gap;
    }
}

static void set_focus(App *app, int a, int b) {
    app->focus.has = 1;
    app->focus.a = a;
    app->focus.b = b;
}

/* ------------------------------------------------------------------------------------------------------------- *
 * the chronometer tab
 * ------------------------------------------------------------------------------------------------------------- */

enum { ST_READY, ST_RUNNING, ST_PAUSED };

static int timer_state_of(const Timer *t) { return !t->on ? ST_READY : t->started != 0 ? ST_RUNNING : ST_PAUSED; }

static u32 lamp_colour(int state, const Theme *th) { return state == ST_READY ? th->faint : state == ST_RUNNING ? th->chart : th->accent; }

/* Rows the readout takes: the digits, a blank row and the names of the units. */
static int display_rows(int size) { return size + 2; }

/* Rows the case needs: frame, title, display, subject and message with a blank row between (and a summary). */
static int case_height(int size, int with_summary) { return 2 + 1 + 1 + display_rows(size) + 1 + 1 + 1 + 1 + (with_summary ? 2 : 0); }

/* The height in rows of the biggest digits that fit a case w columns wide and h rows tall. */
static int pick_size(const char *text, int w, int h, int with_summary) {
    for (int rows = MAX_DIGIT_ROWS; rows > MIN_DIGIT_ROWS; rows--)
        if (clock_width(rows, text) + 8 <= w && case_height(rows, with_summary) <= h) return rows;
    return MIN_DIGIT_ROWS;
}

static void draw_case(App *app, Canvas *cv, int x, int y, int w, int h, int with_summary) {
    const Theme *th = &app->theme;
    const Timer *timer = &app->model.timer;
    int state = timer_state_of(timer);
    char now_text[32];
    clock_text(app_elapsed(app), now_text);
    int size = pick_size(now_text, w, h, with_summary);
    panel(cv, x, y, w, h, th, "", state != ST_READY ? lamp_colour(state, th) : th->line, 0);
    /* the rows, top to bottom: title, display, subject, message and summary; spare rows go around the display */
    int nblocks = with_summary ? 5 : 4, blocks[5] = {1, display_rows(size), 1, 1, 1}, gaps[4] = {1, 1, 1, 1}, rows[5];
    int sum_blocks = 0, sum_gaps = nblocks - 1;
    for (int i = 0; i < nblocks; i++) sum_blocks += blocks[i];
    int slack = imax(0, h - 2 - sum_blocks - sum_gaps);
    gaps[0] += slack - slack / 2;
    gaps[1] += slack / 2;
    for (int i = 0, at = y + 1; i < nblocks; i++) {
        rows[i] = at;
        at += blocks[i] + (i < nblocks - 1 ? gaps[i] : 0);
    }
    int title_row = rows[0], display_y = rows[1], pick_row = rows[2], message_row = rows[3];
    /* state strip: the name of the state is always spelled out, the colour only adds to it */
    const char *label = state == ST_READY ? "Ready" : state == ST_RUNNING ? "Running" : "Paused";
    put(cv, x + 3, title_row, "Chronometer", th->soft, NC, 0);
    put(cv, x + w - 4 - (int)strlen(label) - 2, title_row, "\xe2\x97\x8f", state != ST_READY ? lamp_colour(state, th) : th->soft, NC, 0);
    put(cv, x + w - 4 - (int)strlen(label), title_row, label, th->text, NC, BOLD);
    /* the readout, straight on the black screen: lit in the colour of the subject, switched-off segments barely visible */
    int cw = clock_width(size, now_text);
    const char *subject = timer->on ? timer->sid : (app->pick[0] ? app->pick : NULL);
    int si = subject ? app_subject(app, subject) : -1;
    u32 lit = (subject && *subject) ? th_subject(th, app_colour_of(app, si)) : th->accent;
    if (state == ST_PAUSED) lit = mix(lit, th->bg, 0.3);
    else if (state == ST_READY) lit = mix(lit, th->bg, 0.45);
    u32 ghost = (app->depth == 24 || app->depth == 256) ? th->ghost : NC;
    int dx = x + (int)floordiv(w - cw, 2);
    draw_clock(cv, dx, display_y, now_text, size, lit, ghost, NC);
    int gap = digit_gap(size), pair = digit_width(size) * 2 + gap, step = pair + colon_width(size) + 2 * gap;
    static const char *const UNITS[3] = {"HOURS", "MIN", "SEC"};
    for (int i = 0; i < 3; i++)
        put(cv, dx + i * step + (int)floordiv(pair - (int)strlen(UNITS[i]), 2), display_y + size + 1, UNITS[i], th->soft, NC, 0);
    /* below the display: the subject and one quiet line (the keys are in the footer) */
    const char *pick_text = app_name_of(app, subject ? si : -1);
    u32 swatch = subject && *subject ? th_subject(th, app_colour_of(app, si)) : th->none;
    const char *shown = clip(&app->fa, pick_text, w - 16);
    int sx = x + (int)floordiv(w - (tw(shown) + 8), 2);
    put(cv, sx, pick_row, "\xe2\x97\x84", th->accent, NC, BOLD);
    put(cv, sx + 2, pick_row, "\xe2\x97\x8f", swatch, NC, 0);
    put(cv, sx + 4, pick_row, shown, th->text, NC, BOLD);
    put(cv, sx + 5 + tw(shown), pick_row, "\xe2\x96\xba", th->accent, NC, BOLD);
    const char *message;
    u32 colour;
    if (state == ST_READY) {
        message = app->saved[0] ? app->saved : "Press Space to start.";
        colour = app->saved[0] ? th->ok : th->soft;
    } else {
        message = FMT("Space %s. S stops and saves. D discards.", state == ST_RUNNING ? "pauses" : "resumes");
        colour = th->soft;
    }
    const char *m = clip(&app->fa, message, w - 4);
    put(cv, x + (int)floordiv(w - tw(m), 2), message_row, m, colour, NC, 0);
    if (with_summary) {
        app_ensure_summary(app);
        const Summary *sm = &app->summary;
        const char *line = FMT("Today %s   This week %s   Streak %s", dur(&app->fa, sm->today), dur(&app->fa, sm->week),
                               plural(&app->fa, sm->streak, "day"));
        const char *l = clip(&app->fa, line, w - 4);
        put(cv, x + (int)floordiv(w - tw(l), 2), rows[4], l, th->soft, NC, 0);
    }
}

/* Rows of the stopwatch beside the chronometer (0 = no room). Today and This week keep 16 rows. */
static int dial_size(int w, int h) {
    int rows = imin(imin(15, (w - 1) / 2), h - 17);
    rows -= 1 - (int)floormod(rows, 2); /* an odd number, so that the face has a middle row */
    return rows >= 7 ? rows : 0;
}

/* A thin stopwatch (its outline shows the state and its hand goes once round for every hour on the chronometer),
 * then today and this week. */
static void draw_side(App *app, Canvas *cv, int x, int y, int w, int h) {
    const Theme *th = &app->theme;
    int dial = dial_size(w, h);
    if (dial) {
        int state = timer_state_of(&app->model.timer), uw, used;
        u32 outline = state != ST_READY ? lamp_colour(state, th) : th->line;
        draw_stopwatch(cv, x + (w - stopwatch_width(dial)) / 2, y, dial, outline, th->text, whole_seconds(app_elapsed(app)), &uw, &used);
        y += used + 1;
        h -= used + 1;
    }
    app_ensure_summary(app);
    const Summary *sm = &app->summary;
    int shown = imax(0, imin(imin(sm->nsplit, 5), h - 10));
    int more = sm->nsplit > shown && shown > 0;
    int ph = imin(5 + shown + (more ? 1 : 0), h - 5);
    panel(cv, x, y, w, ph, th, "Today", NC, 0);
    put(cv, x + 2, y + 1, dur(&app->fa, sm->today), th->text, NC, BOLD);
    put(cv, x + 2, y + 2, clip(&app->fa, FMT("%s logged today", plural(&app->fa, sm->count, "session")), w - 4), th->soft, NC, 0);
    for (int i = 0; i < shown; i++) {
        const ByRow *item = &sm->split[i];
        const char *length = dur(&app->fa, item->sec);
        put(cv, x + 2, y + 3 + i, "\xe2\x97\x8f", th_subject(th, app_colour_of(app, item->si)), NC, 0);
        put(cv, x + 4, y + 3 + i, clip(&app->fa, app_name_of(app, item->si), w - 4 - 10), th->text, NC, 0);
        put(cv, x + w - 2 - (int)strlen(length), y + 3 + i, length, th->soft, NC, 0);
    }
    if (more) put(cv, x + 4, y + 3 + shown, clip(&app->fa, FMT("and %d more", sm->nsplit - shown), w - 6), th->faint, NC, 0);
    int y2 = y + ph, h2 = h - ph;
    if (h2 < 11) h2 = imin(h2, 5); /* no room for the chart: the panel is only as tall as its text */
    panel(cv, x, y2, w, h2, th, "This week", NC, 0);
    put(cv, x + 2, y2 + 1, dur(&app->fa, sm->week), th->text, NC, BOLD);
    put(cv, x + 2, y2 + 2, clip(&app->fa, FMT("Last week: %s", dur(&app->fa, sm->last_week)), w - 4), th->soft, NC, 0);
    put(cv, x + 2, y2 + 3, clip(&app->fa, FMT("Streak: %s", plural(&app->fa, sm->streak, "day")), w - 4), th->soft, NC, 0);
    int chart_h = h2 - 6;
    if (chart_h >= 5) bar_chart(cv, x + 2, y2 + 5, w - 4, chart_h, sm->week_days, 7, th, NC, 0);
}

static void view_chrono(App *app, int w, int h) {
    const Theme *th = &app->theme;
    Canvas *cv = &app->page;
    canvas_reset(cv, w, h, th->text, th->bg, 0);
    int side = w >= 96 ? imax(30, imin(44, (int)(w * 0.27))) : 0;
    if (side > 30) {
        /* bigger digits matter more than a roomy side column: give up width when that lets the next size fit */
        char text[32];
        clock_text(app_elapsed(app), text);
        if (pick_size(text, w - 31, h, 0) > pick_size(text, w - side - 1, h, 0)) side = 30;
    }
    int left = w - side - (side ? 1 : 0);
    draw_case(app, cv, 0, 0, left, h, !side);
    if (side) draw_side(app, cv, left + 1, 0, side, h);
}

/* ------------------------------------------------------------------------------------------------------------- *
 * empty states and the planner
 * ------------------------------------------------------------------------------------------------------------- */

static int empty_state(App *app, Canvas *cv, int y, int w, const char *title, const char *text, const char *key, const char *action) {
    const Theme *th = &app->theme;
    int inner = imin(w, 64), x = (w - inner) / 2, n;
    char **lines = wrap(&app->fa, text, inner - 6, &n);
    int height = n + 6;
    panel(cv, x, y, inner, height, th, "", NC, 0);
    put(cv, x + (inner - tw(title)) / 2, y + 1, title, th->text, NC, BOLD);
    for (int i = 0; i < n; i++) put(cv, x + (inner - tw(lines[i])) / 2, y + 2 + i, lines[i], th->soft, NC, 0);
    press(cv, x + (inner - press_width(key, action)) / 2, y + 3 + n, key, action, th);
    return height;
}

/* Highlight the rows of the selected entry: a lighter background and an amber bar on its left edge.
 * Call it before drawing the text of those rows. */
static void selection_mark(Canvas *cv, int x, int y0, int y1, int w, const Theme *th) {
    fill(cv, x, y0, w, y1 - y0, th->sel, NC, ' ', 0);
    for (int yy = y0; yy < y1; yy++) put_rep(cv, x, yy, 0x258c, 1, th->accent, th->sel, 0);
}

/* the four figures on a ranked subject */
static void planner_facts(App *app, const Out *o, const char *names[4], const char *values[4]) {
    names[0] = "Days left";
    values[0] = o->days == 0 ? "Exam today" : FMT("%d", o->days);
    names[1] = "Per day";
    values[1] = dur(&app->fa, o->per_day);
    names[2] = o->days >= 7 ? "Per week" : "Before the exam";
    values[2] = dur(&app->fa, o->per_week);
    names[3] = "Left today";
    values[3] = is_open(o) ? dur(&app->fa, o->today_left) : "Done";
}

static const char *totals_line(App *app, Out *const *active, int n) {
    double today = 0, day = 0, week = 0;
    for (int i = 0; i < n; i++) {
        today += active[i]->today_left;
        day += active[i]->per_day;
        week += active[i]->per_week;
    }
    return FMT("All subjects together: %s left today, %s a day, %s over the coming week.", dur(&app->fa, today),
               dur(&app->fa, day), dur(&app->fa, week));
}

/* What the planner says about a subject that is not ranked. */
static const char *group_info(App *app, const Out *o) {
    const Subj *s = o->x;
    if (o->status == S_INCOMPLETE) {
        int no_goal = s->goal == 0, no_exam = s->exam == NULL;
        const char *missing = no_goal && no_exam ? "planned hours and an exam date" : no_goal ? "planned hours" : "an exam date";
        return FMT("%sNeeds %s.", o->has_days ? FMT("%s. ", days_text(&app->fa, o->days)) : "", missing);
    }
    if (o->status == S_DONE)
        return FMT("%s studied%s.", dur(&app->fa, o->done), o->has_days ? FMT(". %s", days_text(&app->fa, o->days)) : "");
    return FMT("%s studied, exam on %s.", dur(&app->fa, o->done), short_day(&app->fa, s->exam_day));
}

static const char *const DIFF_LOWER[4] = {"", "easy", "medium", "hard"};

/* One ranked subject: its pace, the hours it needs and how far along it is. Returns the rows used. */
static int planner_entry(App *app, Canvas *cv, int x, int y, int w, const Out *o, int rank, int selected) {
    const Theme *th = &app->theme;
    const Subj *s = o->x;
    int iw = w - 4, wide = iw >= 70, rows = wide ? 4 : 5;
    if (selected) selection_mark(cv, x, y, y + rows, w, th);
    put(cv, x + 2, y, FMT("%d", rank), th->soft, NC, BOLD);
    put(cv, x + 5, y, "\xe2\x97\x8f", th_subject(th, s->color), NC, 0);
    const char *text;
    int level = pace_of(o, &text);
    const char *name = clip(&app->fa, s->name, iw - 12 - (int)strlen(text));
    put(cv, x + 7, y, name, th->text, NC, BOLD);
    pill(&app->fa, cv, x + 8 + tw(name), y, text, level, th);
    const char *fn[4], *fv[4];
    planner_facts(app, o, fn, fv);
    int row;
    if (wide) {
        int fx = x + 7;
        for (int i = 0; i < 4; i++) {
            put(cv, fx, y + 1, fn[i], th->soft, NC, 0);
            put(cv, fx + (int)strlen(fn[i]) + 1, y + 1, fv[i], th->text, NC, BOLD);
            fx += (int)strlen(fn[i]) + (int)strlen(fv[i]) + 4;
        }
        row = y + 2;
    } else {
        for (int i = 0; i < 4; i++) {
            int fx = x + 7 + (i % 2) * ((iw - 5) / 2);
            put(cv, fx, y + 1 + i / 2, fn[i], th->soft, NC, 0);
            put(cv, fx + (int)strlen(fn[i]) + 1, y + 1 + i / 2, fv[i], th->text, NC, BOLD);
        }
        row = y + 3;
    }
    int mw = imax(10, imin(iw / 3, 36));
    meter(cv, x + 7, row, mw, s->goal ? o->done / (s->goal * 3600.0) : 0, th_subject(th, s->color), th->faint);
    put(cv, x + 8 + mw, row, clip(&app->fa, FMT("%s of %s studied", dur(&app->fa, o->done), hours_text(&app->fa, s->goal)), iw - mw - 8),
        th->soft, NC, 0);
    const char *detail = FMT("Exam on %s. Difficulty: %s.", short_day(&app->fa, s->exam_day), DIFF_LOWER[s->diff ? s->diff : 2]);
    put(cv, x + 7, row + 1, clip(&app->fa, detail, iw - 7), th->soft, NC, 0);
    return rows;
}

/* Every subject in the order the planner lists them: the ones to study first, then the rest. */
static int planner_order(App *app, Out **order) {
    const Plan *pl = &app->plan;
    int n = 0;
    for (int i = 0; i < pl->nactive; i++) order[n++] = pl->active[i];
    static const int rest[3] = {S_INCOMPLETE, S_DONE, S_PAST};
    for (int k = 0; k < 3; k++)
        for (int i = 0; i < pl->n; i++)
            if (pl->all[i].status == rest[k]) order[n++] = &pl->all[i];
    return n;
}

static void text_block(App *app, Canvas *cv, int *y, int w, const char *text) {
    int n;
    char **lines = wrap(&app->fa, text, w, &n);
    for (int i = 0; i < n; i++) put(cv, 0, (*y)++, lines[i], app->theme.soft, NC, 0);
}

static void view_planner(App *app, int w, int h) {
    (void)h;
    const Theme *th = &app->theme;
    Canvas *cv = &app->page;
    canvas_reset(cv, w, 0, th->text, th->bg, 1);
    put(cv, 0, 0, "What to study next", th->soft, NC, 0);
    int y = 2;
    if (app->model.ns == 0) {
        empty_state(app, cv, y, w, "No subjects yet", "Add a subject with its planned hours, exam date and difficulty to get a suggestion.", "N", "to add a subject.");
        return;
    }
    app_ensure_plan(app);
    const Plan *pl = &app->plan;
    static const struct {
        const char *title;
        int status;
    } groups[3] = {{"Add details to rank these", S_INCOMPLETE}, {"Planned hours reached", S_DONE}, {"Exam passed", S_PAST}};
    Out **order = (Out **)aalloc(&app->fa, sizeof(Out *) * (size_t)(pl->n + 1));
    int norder = planner_order(app, order);
    int cur = app->cursor[CUR_PLANNER] = imax(0, imin(app->cursor[CUR_PLANNER], norder - 1));
    int (*spans)[2] = (int (*)[2])aalloc(&app->fa, sizeof(int[2]) * (size_t)(norder + 1));
    int busy = app->model.timer.on;
    if (pl->nactive) {
        const Out *first = pl->active[0];
        u32 colour = th_subject(th, first->x->color);
        int btn = press_width("Enter", "to start."), n;
        char **lines = wrap(&app->fa, reason(&app->fa, first), imax(10, w - 8 - btn), &n);
        int height = 4 + n;
        vline(cv, 0, y, height, 0x258c, colour, NC);
        put(cv, 3, y + 1, is_open(first) ? "Focus on" : "Today is covered. To get ahead", th->soft, NC, 0);
        put(cv, 3, y + 2, clip(&app->fa, first->x->name, w - btn - 8), th->text, NC, BOLD | UNDER);
        for (int i = 0; i < n; i++) put(cv, 3, y + 3 + i, lines[i], th->text, NC, 0);
        if (!busy) press(cv, w - btn - 2, y + 2, "Enter", "to start.", th);
        y += height + 1;
    }
    if (busy) {
        put(cv, 0, y, clip(&app->fa, "A session is already open. Stop or discard it on the Chronometer tab before starting another.", w), th->warn, NC, 0);
        y++;
    }
    if (pl->nactive > 1) text_block(app, cv, &y, w, totals_line(app, pl->active, pl->nactive));
    if (pl->nactive) {
        y++;
        int rows_needed = pl->nactive * ((w - 6 >= 70 ? 4 : 5) + 1);
        panel(cv, 0, y, w, rows_needed + 1, th, "Ranking", NC, 0);
        int ey = y + 1;
        for (int i = 0; i < pl->nactive; i++) {
            int used = planner_entry(app, cv, 1, ey, w - 2, pl->active[i], i + 1, cur == i);
            spans[i][0] = ey;
            spans[i][1] = ey + used;
            ey += used;
            if (i < pl->nactive - 1) put_rep(cv, 2, ey, 0x2500, w - 4, th->faint, NC, 0);
            ey++;
        }
        y = ey + 1;
        text_block(app, cv, &y, w, "The order weighs the hours a day each subject needs, how close its exam is and how hard it is. A subject moves down once its hours for today are done.");
        text_block(app, cv, &y, w, "Pace: under 2 h a day is on track, 2 to 4 h is intense, 4 h or more is critical. A hard subject counts about a quarter more, an easy one about a quarter less.");
        y++;
    }
    int index = pl->nactive;
    for (int g = 0; g < 3; g++) {
        int count = 0;
        for (int i = 0; i < pl->n; i++) count += pl->all[i].status == groups[g].status;
        if (!count) continue;
        panel(cv, 0, y, w, count + 2, th, groups[g].title, NC, 0);
        int k = 0;
        for (int i = 0; i < pl->n; i++) {
            const Out *o = &pl->all[i];
            if (o->status != groups[g].status) continue;
            const Subj *s = o->x;
            int row = y + 1 + k++;
            if (cur == index) selection_mark(cv, 1, row, row + 1, w - 2, th);
            spans[index][0] = row;
            spans[index][1] = row + 1;
            index++;
            put(cv, 3, row, "\xe2\x97\x8f", th_subject(th, s->color), NC, 0);
            put(cv, 5, row, clip(&app->fa, s->name, w / 3), th->text, NC, BOLD);
            put(cv, 6 + w / 3, row, clip(&app->fa, group_info(app, o), w - 9 - w / 3), th->soft, NC, 0);
        }
        y += count + 3;
    }
    if (cur >= 0 && cur < norder) set_focus(app, spans[cur][0], spans[cur][1]);
}

/* ------------------------------------------------------------------------------------------------------------- *
 * the statistics tab
 * ------------------------------------------------------------------------------------------------------------- */

static void caption(App *app, Canvas *cv, int x, int y, int w, const char *text) {
    put(cv, x, y, clip(&app->fa, text, w), app->theme.soft, NC, 0);
}

static const BarItem *peak(const BarItem *items, int n) {
    const BarItem *best = &items[0];
    for (int i = 0; i < n; i++)
        if (items[i].sec > best->sec) best = &items[i];
    return best;
}

/* The last twelve months, one mark per day, Monday at the top. Returns the rows used. */
static int draw_calendar(App *app, Canvas *cv, int x, int y, int w, const Stats *st) {
    const Theme *th = &app->theme;
    Day today = app_today(), first = monday_of(today) - 7 * 52;
    int cell = w - 5 >= 53 * 2 ? 2 : 1, gx = x + 4, end = -1;
    for (int i = 1; i < 53; i++) {
        int m1, m0, ignore;
        civil_from_days(first + i * 7 + 6, &ignore, &m1, &ignore);
        civil_from_days(first + (i - 1) * 7 + 6, &ignore, &m0, &ignore);
        if (m1 != m0 && gx + i * cell > end) {
            put(cv, gx + i * cell, y, FMT("%.3s", MONTHS[m1 - 1]), th->soft, NC, 0);
            end = gx + i * cell + 4;
        }
    }
    static const char *const NAMES[3] = {"Mon", "Wed", "Fri"};
    for (int r = 0; r < 3; r++) put(cv, x, y + 1 + 2 * r, NAMES[r], th->soft, NC, 0);
    for (int i = 0; i < 53; i++)
        for (int r = 0; r < 7; r++) {
            Day day = first + i * 7 + r;
            if (day > today) continue;
            int level = heat_level(perday_get(&st->everyday, day));
            put_rep(cv, gx + i * cell, y + 1 + r, LEVEL_GLYPHS[level], 1, level == 0 ? th->faint : th->heat[level], NC, 0);
        }
    static const char *const LEGEND[5] = {"None", "Under 1 h", "1 to 2 h", "2 to 4 h", "4 h or more"};
    int lx = x;
    for (int level = 0; level < 5; level++) {
        put_rep(cv, lx, y + 9, LEVEL_GLYPHS[level], 1, level == 0 ? th->faint : th->heat[level], NC, 0);
        put(cv, lx + 2, y + 9, LEGEND[level], th->soft, NC, 0);
        lx += (int)strlen(LEGEND[level]) + 5;
    }
    return 10;
}

typedef struct {
    const char *name, *value, *note;
    int arrow;
} Tile;

static void stat_tile(App *app, Canvas *cv, int x, int y, int w, int h, const Tile *t, char **notes, int nnotes) {
    const Theme *th = &app->theme;
    panel(cv, x, y, w, h, th, "", NC, 0);
    put(cv, x + 2, y + 1, clip(&app->fa, t->name, w - 4), th->soft, NC, 0);
    put(cv, x + 2, y + 2, clip(&app->fa, t->value, w - 4), th->text, NC, BOLD);
    for (int i = 0; i < nnotes; i++) {
        put(cv, x + 2, y + 3 + i, clip(&app->fa, notes[i], w - 4), th->soft, NC, 0);
        if (t->arrow && i == 0) {
            const char *p = notes[i];
            u32 c = u8next(&p);
            put_rep(cv, x + 2, y + 3 + i, c, 1, c == 0x25b2 ? th->ok : th->warn, NC, 0);
        }
    }
}

/* the five figures at the top of the statistics */
static void stat_tiles(App *app, const Stats *st, Tile tiles[5]) {
    Arena *a = &app->fa;
    int arrow = 0;
    const char *note;
    if (!st->has_change) {
        note = plural(a, st->nshown, "session");
    } else if (fabs_(st->change) < 60) {
        note = FMT("Same as the %d days before", st->span);
    } else {
        note = FMT("%s %s %s than the %d days before", st->change > 0 ? "\xe2\x96\xb2" : "\xe2\x96\xbc", dur(a, fabs_(st->change)),
                   st->change > 0 ? "more" : "less", st->span);
        arrow = 1;
    }
    tiles[0] = (Tile){"Total time", dur(a, st->total), note, arrow};
    tiles[1] = (Tile){"Daily average", dur(a, st->total / st->count), FMT("over %s", plural(a, st->count, "day")), 0};
    tiles[2] = (Tile){"Days studied", FMT("%d of %d", st->active_days, st->count),
                      FMT("%lld%% of days", half_up((double)st->active_days / (double)st->count * 100)), 0};
    tiles[3] = (Tile){"Average session", dur(a, st->nshown ? st->total / st->nshown : 0), plural(a, st->nshown, "session"), 0};
    tiles[4] = (Tile){"Longest session", dur(a, st->longest ? st->longest->sec : 0),
                      st->longest ? short_day(a, st->longest->day) : "None in this period", 0};
}

static void view_stats(App *app, int w, int h) {
    const Theme *th = &app->theme;
    Day today = app_today();
    Canvas *cv = &app->page;
    canvas_reset(cv, w, 0, th->text, th->bg, 1);
    if (app->model.nr == 0) {
        empty_state(app, cv, 1, w, "Nothing to measure yet", "Time your first session and the statistics will appear here.", "1", "to open the chronometer.");
        return;
    }
    int x = 0;
    for (int i = 0; i < 4; i++) {
        tab_label(cv, x, 0, RANGE_NAME[i], i == app->range, th);
        x += (int)strlen(RANGE_NAME[i]) + 3;
    }
    const char *chooser = FMT("Subject  \xe2\x97\x84 %s \xe2\x96\xba", filter_label(app, app->stats_subject));
    put(cv, imax(x + 2, w - tw(chooser)), 0, clip(&app->fa, chooser, w - x - 2), th->text, NC, 0);
    Stats *st = app_stats(app);
    if (!st) {
        put(cv, 0, 2, "No time recorded for this subject yet.", th->soft, NC, 0);
        return;
    }
    put(cv, 0, 1, st->start == today ? short_day(&app->fa, st->start) : FMT("%s to %s", short_day(&app->fa, st->start), short_day(&app->fa, today)), th->soft, NC, 0);
    double sum = st->total;
    Tile tiles[5];
    stat_tiles(app, st, tiles);
    int cols = w >= 100 ? 5 : 3, sx[5], sw[5];
    column_spans(w, cols, 1, sx, sw);
    char **notes[5];
    int nnotes[5], most = 0;
    for (int i = 0; i < 5; i++) {
        int n;
        char **lines = wrap(&app->fa, tiles[i].note, sw[0] - 4, &n);
        nnotes[i] = imin(n, 3);
        notes[i] = lines;
        most = imax(most, nnotes[i]);
    }
    int tile_h = 4 + most, y = 3;
    for (int i = 0; i < 5; i++) stat_tile(app, cv, sx[i % cols], y + (i / cols) * tile_h, sw[i % cols], tile_h, &tiles[i], notes[i], nnotes[i]);
    y += tile_h * ((5 + cols - 1) / cols) + 1;

    int chart_rows = imax(10, imin(18, (h - 12) * 2 / 3));
    panel(cv, 0, y, w, chart_rows + 2, th, FMT("Study time per %s", st->unit_day ? "day" : "month"), NC, 0);
    bar_chart(cv, 2, y + 1, w - 4, chart_rows, st->items, st->nitems, th, NC, st->unit_day && st->nitems == 7);
    y += chart_rows + 3;

    /* by subject and records, side by side when there is room */
    int side = w >= 90, bx[2], bw[2];
    if (side) {
        column_spans(w, 2, 1, bx, bw);
    } else {
        bx[0] = bx[1] = 0;
        bw[0] = bw[1] = w;
    }
    int by_h = 3 + 2 * imax(1, st->nby);
    struct {
        const char *name, *value, *when;
    } records[5];
    records[0].name = "Longest session";
    records[0].value = dur(&app->fa, st->record->sec);
    records[0].when = short_day(&app->fa, st->record->day);
    records[1].name = "Best day";
    records[1].value = st->has_best ? dur(&app->fa, st->best_sec) : "None";
    records[1].when = st->has_best ? short_day(&app->fa, st->best_day) : "";
    records[2].name = "Current streak";
    records[2].value = plural(&app->fa, st->streak_now, "day");
    records[2].when = "";
    records[3].name = "Longest streak";
    records[3].value = plural(&app->fa, st->streak_best, "day");
    records[3].when = "";
    records[4].name = "All-time total";
    records[4].value = dur(&app->fa, st->all_total);
    records[4].when = FMT("since %s", short_day(&app->fa, st->first));
    int rec_h = 3 + 5 * (bw[1] >= 44 ? 1 : 2);
    int height = side ? imax(by_h, rec_h) : by_h;
    int x0 = bx[0], w0 = bw[0];
    panel(cv, x0, y, w0, height, th, "By subject", NC, 0);
    caption(app, cv, x0 + 2, y + 1, w0 - 4, "Share of the time in this period");
    for (int i = 0; i < st->nby; i++) {
        const ByRow *e = &st->by[i];
        int row = y + 2 + 2 * i;
        u32 colour = th_subject(th, app_colour_of(app, e->si));
        const char *label = FMT("%s (%lld%%)", dur(&app->fa, e->sec), sum ? half_up(e->sec / sum * 100) : 0);
        put(cv, x0 + 2, row, "\xe2\x97\x8f", colour, NC, 0);
        put(cv, x0 + 4, row, clip(&app->fa, app_name_of(app, e->si), w0 - 8 - (int)strlen(label)), th->text, NC, 0);
        put(cv, x0 + w0 - 2 - (int)strlen(label), row, label, th->soft, NC, 0);
        meter(cv, x0 + 2, row + 1, w0 - 4, sum ? e->sec / sum : 0, colour, th->faint);
    }
    if (!st->nby) put(cv, x0 + 2, y + 2, "No study time in this period.", th->text, NC, 0);
    int x1, w1, ry;
    if (side) {
        x1 = bx[1];
        w1 = bw[1];
        ry = y;
    } else {
        x1 = 0;
        w1 = w;
        ry = y + by_h + 1;
    }
    panel(cv, x1, ry, w1, side ? height : rec_h, th, "Records", NC, 0);
    caption(app, cv, x1 + 2, ry + 1, w1 - 4, "From all your sessions, whatever the period");
    int row = ry + 2;
    for (int i = 0; i < 5; i++) {
        if (w1 >= 44) {
            const char *v = records[i].when[0] ? FMT("%s  %s", records[i].value, records[i].when) : records[i].value;
            value_line(&app->fa, cv, x1 + 2, row, w1 - 4, records[i].name, v, th, 1);
            row++;
        } else {
            value_line(&app->fa, cv, x1 + 2, row, w1 - 4, records[i].name, records[i].value, th, 1);
            if (records[i].when[0]) put(cv, x1 + 2, row + 1, records[i].when, th->soft, NC, 0);
            row += 2;
        }
    }
    y = side ? y + height + 1 : ry + rec_h + 1;

    /* weekday and hour charts */
    int small = imax(9, chart_rows - 4), pair = w >= 100, px[2], pw[2];
    if (pair) {
        column_spans(w, 2, 1, px, pw);
    } else {
        px[0] = px[1] = 0;
        pw[0] = pw[1] = w;
    }
    panel(cv, px[0], y, pw[0], small + 3, th, "By weekday", NC, 0);
    caption(app, cv, px[0] + 2, y + 1, pw[0] - 4, sum ? FMT("Average per day. %s is your strongest.", peak(st->weekdays, 7)->name) : "Average per day");
    bar_chart(cv, px[0] + 2, y + 2, pw[0] - 4, small, st->weekdays, 7, th, NC, 1);
    int y2 = pair ? y : y + small + 4;
    panel(cv, px[1], y2, pw[1], small + 3, th, "By time of day", NC, 0);
    caption(app, cv, px[1] + 2, y2 + 1, pw[1] - 4, sum ? FMT("Your busiest hour is %s.", peak(st->hours, 24)->name) : "Total time in each hour");
    bar_chart(cv, px[1] + 2, y2 + 2, pw[1] - 4, small, st->hours, 24, th, NC, 0);
    y = y2 + small + 4;

    panel(cv, 0, y, w, 13, th, "Study calendar", NC, 0);
    caption(app, cv, 2, y + 1, w - 4, "The last 12 months. One mark per day, Monday at the top.");
    draw_calendar(app, cv, 2, y + 2, w - 4, st);
}

/* ------------------------------------------------------------------------------------------------------------- *
 * the sessions tab
 * ------------------------------------------------------------------------------------------------------------- */

static int cmp_newest(const void *pa, const void *pb) {
    const Row *a = *(const Row *const *)pa, *b = *(const Row *const *)pb;
    if (a->start != b->start) return a->start > b->start ? -1 : 1; /* newest first, the file's order for equal times */
    return a < b ? -1 : a > b;
}

/* The sessions to show, newest first, and the days they fall on (the days are counted into *ndays). */
static Row **session_list(App *app, int *nfound, Day **days, int *ndays) {
    int code = filter_code(app, app->log_subject), n = 0;
    Row **found = (Row **)aalloc(&app->fa, sizeof(Row *) * (size_t)(app->model.nr + 1));
    for (int i = 0; i < app->model.nr; i++)
        if (row_matches(&app->model.rows[i], code)) found[n++] = &app->model.rows[i];
    qsort(found, (size_t)n, sizeof(Row *), cmp_newest);
    *days = (Day *)aalloc(&app->fa, sizeof(Day) * (size_t)(n + 1));
    *ndays = 0;
    for (int i = 0; i < n; i++)
        if (!*ndays || (*days)[*ndays - 1] != found[i]->day) (*days)[(*ndays)++] = found[i]->day;
    *nfound = n;
    return found;
}

/* the sessions of the days that are shown (the newest app->days of them) */
static Row **visible_sessions(App *app, int *nflat, int *ndays_total) {
    int n, nd;
    Day *days;
    Row **found = session_list(app, &n, &days, &nd);
    int keep = imin(nd, app->days), count = 0;
    Row **flat = (Row **)aalloc(&app->fa, sizeof(Row *) * (size_t)(n + 1));
    for (int i = 0; i < n; i++) {
        int shown = 0;
        for (int k = 0; k < keep && !shown; k++) shown = days[k] == found[i]->day;
        if (shown) flat[count++] = found[i];
    }
    *nflat = count;
    *ndays_total = nd;
    return flat;
}

static void view_sessions(App *app, int w, int h) {
    (void)h;
    const Theme *th = &app->theme;
    Day today = app_today();
    Canvas *cv = &app->page;
    canvas_reset(cv, w, 0, th->text, th->bg, 1);
    int n, nd;
    Day *days;
    Row **found = session_list(app, &n, &days, &nd);
    double all = 0;
    for (int i = 0; i < n; i++) all += found[i]->sec;
    put(cv, 0, 0, FMT("%s, %s in total", plural(&app->fa, n, "session"), dur(&app->fa, all)), th->soft, NC, 0);
    const char *chooser = FMT("Subject  \xe2\x97\x84 %s \xe2\x96\xba", filter_label(app, app->log_subject));
    put(cv, imax(0, w - tw(chooser)), 0, clip(&app->fa, chooser, w), th->text, NC, 0);
    int y = 2;
    if (!n) {
        put(cv, 0, y, app->model.nr ? "No sessions for this subject yet." : "No sessions yet. Start the chronometer to record your first one.", th->soft, NC, 0);
        press(cv, 0, y + 2, "A", "to log a past session.", th);
        return;
    }
    int nshown = imin(nd, app->days), nflat = 0;
    Row **flat = (Row **)aalloc(&app->fa, sizeof(Row *) * (size_t)(n + 1));
    for (int i = 0; i < n; i++) {
        int shown = 0;
        for (int k = 0; k < nshown && !shown; k++) shown = days[k] == found[i]->day;
        if (shown) flat[nflat++] = found[i];
    }
    int cur = app->cursor[CUR_SESSIONS] = imax(0, imin(app->cursor[CUR_SESSIONS], nflat - 1));
    int index = 0;
    for (int d = 0; d < nshown; d++) {
        Day day = days[d];
        double day_total = 0;
        for (int i = 0; i < nflat; i++)
            if (flat[i]->day == day) day_total += flat[i]->sec;
        const char *name = day_name(&app->fa, day, today), *total_text = dur(&app->fa, day_total);
        put(cv, 0, y, name, th->title, NC, BOLD);
        put(cv, w - (int)strlen(total_text), y, total_text, th->soft, NC, 0);
        put_rep(cv, tw(name) + 1, y, 0x2500, imax(0, w - (int)strlen(total_text) - tw(name) - 3), th->faint, NC, 0);
        y++;
        for (int i = 0; i < nflat; i++) {
            const Row *r = flat[i];
            if (r->day != day) continue;
            if (index == cur) {
                selection_mark(cv, 0, y, y + 1, w, th);
                set_focus(app, y, y + 1);
            }
            index++;
            const char *length = dur(&app->fa, r->sec);
            Local t = local_dt(r->start);
            put(cv, 2, y, FMT("%02d:%02d", t.hour, t.minute), th->soft, NC, 0);
            put(cv, 9, y, "\xe2\x97\x8f", th_subject(th, app_colour_of(app, r->si)), NC, 0);
            const char *nm = clip(&app->fa, app_name_of(app, r->si), w - 26);
            put(cv, 11, y, nm, th->text, NC, 0);
            int lead = w - 2 - (int)strlen(length) - 13 - tw(nm);
            if (lead > 2) put_rep(cv, 12 + tw(nm), y, 0x00b7, lead - 1, th->faint, NC, 0);
            put(cv, w - 2 - (int)strlen(length), y, length, th->text, NC, BOLD);
            y++;
        }
        y++;
    }
    if (nd > nshown) put(cv, 0, y, FMT("%d older days not shown. Press O to show more.", nd - nshown), th->soft, NC, 0);
}

/* ------------------------------------------------------------------------------------------------------------- *
 * the subjects tab
 * ------------------------------------------------------------------------------------------------------------- */

static int subject_cols(int w) { return w < 84 ? 1 : w < 126 ? 2 : 3; }

static int card_height(const Out *o) { return o->status == S_ACTIVE ? 11 : 9; }

static void subject_card(App *app, Canvas *cv, int x, int y, int w, int h, const Out *o, int selected) {
    const Theme *th = &app->theme;
    const Subj *s = o->x;
    u32 colour = th_subject(th, s->color);
    panel(cv, x, y, w, h, th, "", selected ? th->accent : th->line, selected);
    int iw = w - 4;
    put(cv, x + 2, y + 1, "\xe2\x97\x8f", colour, NC, 0);
    put(cv, x + 4, y + 1, clip(&app->fa, s->name, iw - 2), th->text, NC, BOLD);
    double goal = s->goal, percent = goal ? o->done * 100 / (goal * 3600) + 1e-9 : 0;
    char num[32], fixed[32], pct[40];
    if (!(percent == percent)) percent = 0;
    snprintf(pct, sizeof pct, "%.0f", percent < 9.0e15 ? (double)(ll)percent : percent); /* int(percent), whatever its size */
    fixed1(o->done / 3600.0, fixed, sizeof fixed);
    const char *hours = FMT("%sh", fixed);
    put(cv, x + 2, y + 2, hours, th->text, NC, BOLD);
    trim_fixed1(goal, num, sizeof num);
    put(cv, x + 3 + (int)strlen(hours), y + 2, clip(&app->fa, goal ? FMT("of %sh goal (%s%%)", num, pct) : "No goal set", iw - (int)strlen(hours) - 1), th->soft, NC, 0);
    meter(cv, x + 2, y + 3, iw, goal ? o->done / (goal * 3600.0) : 0, colour, th->faint);
    put(cv, x + 2, y + 4, clip(&app->fa, s->exam ? FMT("Exam: %s", s->exam) : "No exam date", iw), th->soft, NC, 0);
    if (s->exam) {
        const char *left = days_text(&app->fa, o->days);
        put(cv, x + w - 2 - (int)strlen(left), y + 4, left, th->text, NC, BOLD);
    }
    put_rep(cv, x + 2, y + 5, 0x2500, iw, th->faint, NC, 0);
    /* the small facts under the card */
    double last = 0;
    for (int i = 0; i < app->model.nr; i++)
        if (app->model.rows[i].si == s->canon && app->model.rows[i].start > last) last = app->model.rows[i].start;
    int line = y + 6;
    value_line(&app->fa, cv, x + 2, line++, iw, "Difficulty", s->diff ? DIFF_NAME[s->diff] : "Not set", th, 0);
    if (o->status == S_ACTIVE) {
        value_line(&app->fa, cv, x + 2, line++, iw, "Per day", dur(&app->fa, o->per_day), th, 0);
        value_line(&app->fa, cv, x + 2, line++, iw, o->days >= 7 ? "Per week" : "Before the exam", dur(&app->fa, o->per_week), th, 0);
    }
    value_line(&app->fa, cv, x + 2, line++, iw, "Last studied", last ? day_name(&app->fa, local_dt(last).day, app_today()) : "Not yet", th, 0);
}

static void view_subjects(App *app, int w, int h) {
    (void)h;
    const Theme *th = &app->theme;
    Canvas *cv = &app->page;
    canvas_reset(cv, w, 0, th->text, th->bg, 1);
    int ns = app->model.ns;
    put(cv, 0, 0, plural(&app->fa, ns, "subject"), th->soft, NC, 0);
    if (!ns) {
        empty_state(app, cv, 2, w, "No subjects yet", "Add one, such as \"Maths Paper 2\", to see where your time goes.", "N", "to add a subject.");
        return;
    }
    int cols = subject_cols(w), xs[3], ws[3];
    column_spans(w, cols, 1, xs, ws);
    app_ensure_plan(app);
    const Plan *pl = &app->plan;
    int cur = app->cursor[CUR_SUBJECTS] = imax(0, imin(app->cursor[CUR_SUBJECTS], ns - 1)), y = 2;
    for (int start = 0; start < ns; start += cols) {
        int count = imin(cols, ns - start), height = 0;
        const Out *os[3];
        for (int i = 0; i < count; i++) {
            int last = start + i; /* a table by id keeps the last subject of an id: so did the Python edition */
            for (int k = start + i + 1; k < ns; k++)
                if (strcmp(app->model.subs[k].id, app->model.subs[start + i].id) == 0) last = k;
            os[i] = &pl->all[last];
            height = imax(height, card_height(os[i]));
        }
        for (int i = 0; i < count; i++) {
            int selected = start + i == cur;
            subject_card(app, cv, xs[i], y, ws[i], height, os[i], selected);
            if (selected) set_focus(app, y, y + height);
        }
        y += height + 1;
    }
}

/* ------------------------------------------------------------------------------------------------------------- *
 * dialogs: forms, questions and notices
 * ------------------------------------------------------------------------------------------------------------- */

static const char *form_save(App *app, Modal *m); /* what a form does with its values: it returns a problem, or NULL */
static void question_yes(App *app, Modal *m);     /* what a question does when the answer is yes */

static Modal *modal_new(int type, const char *title) {
    Modal *m = (Modal *)xmalloc(sizeof *m);
    memset(m, 0, sizeof *m);
    m->type = type;
    m->title = title;
    m->error = "";
    m->intro = "";
    m->save_label = "Save";
    m->yes_label = "Yes";
    m->no_label = "Cancel";
    return m;
}

static void modal_free(Modal *m) {
    if (!m) return;
    for (int i = 0; i < m->nfields; i++) free(m->fields[i].text);
    free(m->fields);
    afree(&m->ar);
    free(m);
}

/* ---- one line of a form ---------------------------------------------------------------------------------- */

static void field_set_text(Field *f, const char *utf8) {
    int n = 0;
    for (const char *p = utf8; *p; n++) u8next(&p);
    if (n + 1 > f->cap) {
        f->cap = n + 16;
        f->text = (u32 *)xrealloc(f->text, sizeof(u32) * (size_t)f->cap);
    }
    n = 0;
    for (const char *p = utf8; *p;) f->text[n++] = u8next(&p);
    f->len = f->pos = n;
}

static Field *form_field(Modal *m, const char *name, const char *label, int kind, const char *value, int required, const char *hint) {
    int cap = m->nfields + 1;
    m->fields = (Field *)xrealloc(m->fields, sizeof(Field) * (size_t)cap);
    Field *f = &m->fields[m->nfields++];
    memset(f, 0, sizeof *f);
    f->name = name;
    f->label = label;
    f->kind = kind;
    f->required = required;
    f->hint = hint;
    field_set_text(f, value ? value : "");
    return f;
}

/* the options of a field that is picked from a list; the one whose value is value starts selected */
static void field_options(Modal *m, Field *f, const Opt *opts, int n, const char *value) {
    f->opts = (Opt *)aalloc(&m->ar, sizeof(Opt) * (size_t)(n + 1));
    memcpy(f->opts, opts, sizeof(Opt) * (size_t)n);
    f->nopts = n;
    f->index = 0;
    for (int i = 0; i < n; i++)
        if (strcmp(opts[i].value, value ? value : "") == 0) f->index = i;
}

static int field_picked(const Field *f) { return f->kind == F_SELECT || f->kind == F_CHOICE || f->kind == F_COLOUR; }

static char *field_utf8(Arena *a, const Field *f, int from, int to) {
    char *out = (char *)aalloc(a, (size_t)(to - from) * 4 + 1), *o = out;
    for (int i = from; i < to; i++) o += u8put(o, f->text[i]);
    *o = 0;
    return out;
}

/* what the field holds: the chosen option, or the text without white space around it */
static char *field_value(Arena *a, const Field *f) {
    if (field_picked(f) && f->nopts) return astr(a, f->opts[f->index].value);
    return strip_text(a, field_utf8(a, f, 0, f->len));
}

static int all_digits(const char *s, int from, int to) {
    for (int i = from; i < to; i++)
        if (s[i] < '0' || s[i] > '9') return 0;
    return 1;
}

/* PgUp and PgDn change a date by a day and a time by five minutes. */
static void field_shift(Field *f, int step) {
    Arena a = {0};
    char *text = strip_text(&a, field_utf8(&a, f, 0, f->len)), out[32];
    if (f->kind == F_DATE) {
        Day day;
        int ok = strlen(text) == 10 && text[4] == '-' && text[7] == '-' && all_digits(text, 0, 4) && all_digits(text, 5, 7) &&
                 all_digits(text, 8, 10) && parse_day(text, &day);
        if (!ok) day = today_of(app_now());
        day += step;
        if (day < days_from_civil(1, 1, 1)) day = days_from_civil(1, 1, 1);
        if (day > days_from_civil(9999, 12, 31)) day = days_from_civil(9999, 12, 31);
        format_day(day, out);
        field_set_text(f, out);
    } else if (f->kind == F_TIME) {
        size_t n = strlen(text);
        ll minutes = 0;
        int colon = n == 4 ? 1 : n == 5 ? 2 : -1;
        if (colon > 0 && text[colon] == ':' && all_digits(text, 0, colon) && all_digits(text, colon + 1, (int)n))
            minutes = (ll)atoi(text) * 60 + atoi(text + colon + 1);
        minutes += 5 * step;
        snprintf(out, sizeof out, "%02lld:%02lld", floormod(floordiv(minutes, 60), 24), floormod(minutes, 60));
        field_set_text(f, out);
    }
    afree(&a);
}

static int field_allows(const Field *f, u32 k) {
    const char *allowed = f->kind == F_NUMBER ? "0123456789." : f->kind == F_DATE ? "0123456789-" : f->kind == F_TIME ? "0123456789:" : NULL;
    return !allowed || (k < 128 && strchr(allowed, (int)k) != NULL);
}

/* Handle a key. Returns 1 when the field used it. */
static int field_key(Field *f, u32 k) {
    if (field_picked(f)) {
        if (!f->nopts) return 0;
        if (k == K_LEFT) f->index = (f->index + f->nopts - 1) % f->nopts;
        else if (k == K_RIGHT || k == ' ') f->index = (f->index + 1) % f->nopts;
        else return 0;
        return 1;
    }
    if (k == K_LEFT) {
        f->pos = imax(0, f->pos - 1);
    } else if (k == K_RIGHT) {
        f->pos = imin(f->len, f->pos + 1);
    } else if (k == K_HOME || k == K_CTRL_A) {
        f->pos = 0;
    } else if (k == K_END || k == K_CTRL_E) {
        f->pos = f->len;
    } else if (k == K_BS) {
        if (f->pos) {
            memmove(f->text + f->pos - 1, f->text + f->pos, sizeof(u32) * (size_t)(f->len - f->pos));
            f->pos--;
            f->len--;
        }
    } else if (k == K_DEL) {
        if (f->pos < f->len) {
            memmove(f->text + f->pos, f->text + f->pos + 1, sizeof(u32) * (size_t)(f->len - f->pos - 1));
            f->len--;
        }
    } else if (k == K_CTRL_U) {
        memmove(f->text, f->text + f->pos, sizeof(u32) * (size_t)(f->len - f->pos));
        f->len -= f->pos;
        f->pos = 0;
    } else if (k == K_CTRL_K) {
        f->len = f->pos;
    } else if ((k == K_PGUP || k == K_PGDN) && (f->kind == F_DATE || f->kind == F_TIME)) {
        field_shift(f, k == K_PGUP ? 1 : -1);
    } else if (k >= 32 && k != 127 && k < K_BASE) {
        if (f->kind == F_NUMBER && k == ',') k = '.';
        if (!field_allows(f, k)) return 1;
        if (f->len + 2 > f->cap) {
            f->cap = f->len + 32;
            f->text = (u32 *)xrealloc(f->text, sizeof(u32) * (size_t)f->cap);
        }
        memmove(f->text + f->pos + 1, f->text + f->pos, sizeof(u32) * (size_t)(f->len - f->pos));
        f->text[f->pos++] = k;
        f->len++;
    } else {
        return 0;
    }
    return 1;
}

/* ---- the form -------------------------------------------------------------------------------------------- */

/* Returns 1 when the values were saved (the dialog can close). */
static int form_submit(App *app, Modal *m) {
    Arena tmp = {0};
    for (int i = 0; i < m->nfields; i++) {
        const Field *f = &m->fields[i];
        if (f->required && !*field_value(&tmp, f)) {
            m->error = afmt(&m->ar, "%s is required.", f->label);
            m->focus = i;
            afree(&tmp);
            return 0;
        }
    }
    afree(&tmp);
    const char *problem = form_save(app, m);
    if (problem && *problem) {
        m->error = astr(&m->ar, problem);
        return 0;
    }
    return 1;
}

/* Returns 1 when the dialog should close. */
static int form_key(App *app, Modal *m, u32 k) {
    int n = m->nfields, count = n + 2;
    if (k == K_ESC) return 1;
    if (k == K_CTRL_S) return form_submit(app, m);
    if (m->focus < n && field_key(&m->fields[m->focus], k)) {
        m->error = "";
        return 0;
    }
    if (k == K_TAB || k == K_DOWN) {
        m->focus = (m->focus + 1) % count;
    } else if (k == K_BTAB || k == K_UP) {
        m->focus = (m->focus + count - 1) % count;
    } else if (k == K_ENTER) {
        if (m->focus < n - 1) m->focus++;
        else if (m->focus == n + 1) return 1;
        else return form_submit(app, m);
    } else if ((k == K_LEFT || k == K_RIGHT) && m->focus >= n) {
        m->focus = m->focus == n ? n + 1 : n;
    }
    return 0;
}

/* One answer at the bottom of a dialog, such as "Y Replace". The one that Enter would pick has an arrow.
 * Returns the columns it took. */
static int option(Canvas *cv, int x, int y, const char *key, const char *name, int focused, const Theme *th) {
    if (focused) put(cv, x, y, "\xe2\x96\xba", th->accent, NC, BOLD);
    else put(cv, x, y, " ", th->accent, NC, BOLD);
    put(cv, x + 2, y, key, th->accent, NC, BOLD);
    put(cv, x + 3 + tw(key), y, name, focused ? th->text : th->soft, NC, focused ? BOLD : 0);
    return 3 + tw(key) + tw(name);
}

static void draw_picker(Canvas *cv, const Theme *th, Arena *a, const Field *f, int x, int y, int w, int focused) {
    if (!f->nopts) return;
    if (f->kind == F_CHOICE) {
        for (int i = 0; i < f->nopts; i++) {
            put(cv, x, y, afmt(a, "%s %s", i == f->index ? "\xe2\x97\x8f" : "\xe2\x97\x8b", f->opts[i].label), i == f->index ? th->text : th->soft, NC,
                i == f->index ? BOLD : 0);
            x += (int)strlen(f->opts[i].label) + 5;
        }
    } else if (f->kind == F_COLOUR) {
        for (int i = 0; i < f->nopts; i++) {
            u32 swatch = th_subject(th, i);
            if (i == f->index) {
                put(cv, x, y, "[", th->text, NC, BOLD);
                put(cv, x + 1, y, "\xe2\x96\xa0", swatch, NC, 0);
                put(cv, x + 2, y, "]", th->text, NC, BOLD);
            } else {
                put(cv, x + 1, y, "\xe2\x96\xa0", swatch, NC, 0);
            }
            x += 3;
        }
        put(cv, x + 1, y, f->opts[f->index].label, th->text, NC, 0);
    } else {
        const char *text = afmt(a, "\xe2\x97\x84 %s \xe2\x96\xba", clip(a, f->opts[f->index].label, w - 4));
        put(cv, x, y, text, th->text, focused ? th->sel : NC, focused ? BOLD : 0);
    }
}

static void form_draw(App *app, Modal *m, Canvas *cv) {
    const Theme *th = &app->theme;
    int w = cv->w, h = cv->h, dw = imin(w - 4, 66), nl = 0;
    char **lines = NULL;
    if (m->intro[0]) lines = wrap(&app->fa, m->intro, dw - 6, &nl);
    int dh = 2 + (nl ? nl + 1 : 1) + m->nfields + 4;
    int x = (int)floordiv(w - dw, 2), y = imax(0, (int)floordiv(h - dh, 2));
    panel(cv, x, y, dw, dh, th, m->title, th->accent, 1);
    int row = y + 1;
    for (int i = 0; i < nl; i++) put(cv, x + 3, row++, lines[i], th->text, NC, 0);
    row++;
    int label_w = 0;
    for (int i = 0; i < m->nfields; i++) label_w = imax(label_w, (int)strlen(m->fields[i].label));
    label_w += 2;
    int field_w = dw - 6 - label_w;
    for (int i = 0; i < m->nfields; i++) {
        const Field *f = &m->fields[i];
        int focused = m->focus == i;
        put(cv, x + 3, row + i, f->label, focused ? th->text : th->soft, NC, focused ? BOLD : 0);
        int fx = x + 3 + label_w;
        if (field_picked(f)) {
            draw_picker(cv, th, &app->fa, f, fx, row + i, field_w, focused);
        } else {
            int start = imax(0, f->pos - field_w + 1), stop = imin(f->len, start + imax(0, field_w));
            const char *shown = field_utf8(&app->fa, f, imin(start, f->len), stop);
            if (focused) {
                put_rep(cv, fx, row + i, ' ', field_w, th->text, th->sel, 0);
                put(cv, fx, row + i, shown, th->text, th->sel, 0);
                recolour(cv, fx + f->pos - start, row + i, 1, 1, NC, NC, REV);
            } else {
                put_rep(cv, fx, row + i, '_', field_w, th->faint, NC, 0);
                put(cv, fx, row + i, shown, th->text, NC, 0);
            }
        }
    }
    row += m->nfields + 1;
    const char *hint = m->focus < m->nfields ? m->fields[m->focus].hint : "";
    put(cv, x + 3, row, clip(&app->fa, hint, dw - 6), th->soft, NC, 0);
    put(cv, x + 3, row + 1, clip(&app->fa, m->error, dw - 6), th->hot, NC, BOLD);
    int bx = x + 3;
    bx += option(cv, bx, y + dh - 2, "Ctrl+S", m->save_label, m->focus == m->nfields, th) + 4;
    option(cv, bx, y + dh - 2, "Esc", "Cancel", m->focus == m->nfields + 1, th);
}

/* ---- questions and notices ------------------------------------------------------------------------------- */

/* a yes or no question: the safe answer (No) is the one Enter gives */
static int question_key(App *app, Modal *m, u32 k) {
    if (k == 'y' || k == 'Y') {
        question_yes(app, m);
        return 1;
    }
    if (k == 'n' || k == 'N' || k == K_ESC) return 1;
    if (k == K_LEFT || k == K_RIGHT || k == K_TAB || k == K_BTAB || k == K_UP || k == K_DOWN) {
        m->focus = 1 - m->focus;
    } else if (k == K_ENTER || k == ' ') {
        if (m->focus == 0) question_yes(app, m);
        return 1;
    }
    return 0;
}

static void box_dialog(App *app, Modal *m, Canvas *cv, int *px, int *py, int *pdh) {
    int dw = imin(cv->w - 4, 60), n;
    char **lines = wrap(&app->fa, m->text, dw - 6, &n);
    int dh = n + 6, x = (int)floordiv(cv->w - dw, 2), y = imax(0, (int)floordiv(cv->h - dh, 2));
    panel(cv, x, y, dw, dh, &app->theme, m->title, app->theme.accent, 1);
    for (int i = 0; i < n; i++) put(cv, x + 3, y + 2 + i, lines[i], app->theme.text, NC, 0);
    *px = x;
    *py = y;
    *pdh = dh;
}

static void question_draw(App *app, Modal *m, Canvas *cv) {
    int x, y, dh;
    box_dialog(app, m, cv, &x, &y, &dh);
    int bx = x + 3;
    bx += option(cv, bx, y + dh - 2, "Y", m->yes_label, m->focus == 0, &app->theme) + 4;
    option(cv, bx, y + dh - 2, "N", m->no_label, m->focus == 1, &app->theme);
}

static int notice_key(u32 k) { return k == K_ENTER || k == K_ESC || k == ' ' || k == 'q'; }

static void notice_draw(App *app, Modal *m, Canvas *cv) {
    int x, y, dh;
    box_dialog(app, m, cv, &x, &y, &dh);
    press(cv, x + 3, y + dh - 2, "Enter", "to close.", &app->theme);
}

/* ---- the help -------------------------------------------------------------------------------------------- */

typedef struct {
    const char *key, *text; /* a title has no text */
} HelpLine;

static const HelpLine HELP_LINES[] = {
    {"Everywhere", NULL}, {"1 to 5", "Go to a tab (Tab and Shift+Tab also work)"}, {"B", "Export a backup file"},
    {"I", "Import a backup file"}, {"?", "This help"}, {"Q", "Quit. A running chronometer keeps counting"}, {"", NULL},
    {"Chronometer", NULL}, {"Space", "Start, pause and resume"}, {"S", "Stop and save the session"},
    {"D", "Discard the time"}, {"Left, Right", "Choose the subject"}, {"N", "New subject"}, {"", NULL},
    {"Planner", NULL}, {"Up, Down", "Choose a subject"}, {"Enter", "Start a session on it"}, {"E", "Edit it"}, {"", NULL},
    {"Statistics", NULL}, {"Left, Right", "Change the period"}, {"F", "Filter by subject"}, {"Up, Down", "Scroll"}, {"", NULL},
    {"Sessions", NULL}, {"Up, Down", "Choose a session"}, {"Enter or E", "Edit it"}, {"Del or X", "Delete it"},
    {"A", "Log a past session"}, {"F", "Filter by subject"}, {"O", "Show older days"}, {"", NULL},
    {"Subjects", NULL}, {"Arrows", "Choose a subject"}, {"Enter", "Start a session on it"}, {"E", "Edit it"},
    {"Del or X", "Delete it"}, {"N", "New subject"}};

static int help_key(Modal *m, u32 k) {
    if (k == K_DOWN || k == K_PGDN) m->top += k == K_DOWN ? 1 : 8;
    else if (k == K_UP || k == K_PGUP) m->top = imax(0, m->top - (k == K_UP ? 1 : 8));
    else return k == K_ESC || k == K_ENTER || k == 'q' || k == '?' || k == 'h' || k == K_F1;
    return 0;
}

static void help_draw(App *app, Modal *m, Canvas *cv) {
    const Theme *th = &app->theme;
    int n = COUNT(HELP_LINES), dw = imin(cv->w - 4, 76), dh = imin(n + 4, cv->h - 2), room = dh - 4;
    m->top = imax(0, imin(m->top, n - room));
    int x = (int)floordiv(cv->w - dw, 2), y = (int)floordiv(cv->h - dh, 2);
    panel(cv, x, y, dw, dh, th, "Keys", th->accent, 1);
    for (int i = 0; i < room && m->top + i < n; i++) {
        const HelpLine *l = &HELP_LINES[m->top + i];
        int row = y + 2 + i;
        if (!l->text) {
            put(cv, x + 3, row, l->key, th->title, NC, BOLD);
        } else if (l->key[0]) {
            put(cv, x + 5, row, afmt(&app->fa, "%-13s", l->key), th->accent, NC, BOLD);
            put(cv, x + 19, row, clip(&app->fa, l->text, dw - 22), th->text, NC, 0);
        }
    }
    put(cv, x + 3, y + dh - 2, n > room ? "Esc closes this help.  Up and Down scroll." : "Esc closes this help.", th->soft, NC, 0);
}

/* ---- all of them ----------------------------------------------------------------------------------------- */

/* Returns 1 when the dialog should close. */
static int modal_key(App *app, Modal *m, u32 k) {
    switch (m->type) {
    case M_FORM: return form_key(app, m, k);
    case M_QUESTION: return question_key(app, m, k);
    case M_NOTICE: return notice_key(k);
    default: return help_key(m, k);
    }
}

static void modal_draw(App *app, Modal *m, Canvas *cv) {
    switch (m->type) {
    case M_FORM: form_draw(app, m, cv); break;
    case M_QUESTION: question_draw(app, m, cv); break;
    case M_NOTICE: notice_draw(app, m, cv); break;
    default: help_draw(app, m, cv); break;
    }
}

/* ------------------------------------------------------------------------------------------------------------- *
 * the program: saving, the chronometer, subjects, sessions, backups
 * ------------------------------------------------------------------------------------------------------------- */

static App APP;

static void app_open_modal(App *app, Modal *m) {
    if (app->modal && app->modal != app->handling) modal_free(app->modal);
    app->modal = m;
}

static void app_notice(App *app, const char *title, const char *text) {
    Modal *m = modal_new(M_NOTICE, title);
    m->title = astr(&m->ar, title);
    m->text = astr(&m->ar, text);
    app_open_modal(app, m);
}

static void flash(App *app, const char *text, double seconds) {
    snprintf(app->message, sizeof app->message, "%s", text);
    app->message_until = app_now() + seconds;
}

/* the data of the app has been replaced (by a change here or by a change made somewhere else) */
static void app_new_data(App *app, J *data, Arena *from) {
    Arena old = app->data_ar;
    app->data_ar = *from;
    *from = old;
    areset(from); /* the spare arena keeps its biggest block for the next load */
    app->data = data;
    app->stamp = store_stamp(&app->store);
    app->version++;
    model_build(&app->model, app->data);
}

/* Apply fn to what is saved right now, so nothing another window did is lost. Returns -1 when it could not be saved
 * (a dialog says why), otherwise whatever the change put in outcome. */
static int app_change(App *app, ChangeFn fn, void *ctx) {
    char err[PATHMAX + 300];
    J *data;
    int outcome = 0;
    int st = store_update(&app->store, &app->spare_ar, fn, ctx, &data, &outcome, err, sizeof err);
    if (st == ST_DATA) {
        app_notice(app, "Not saved", afmt(&app->fa, "Your data file could not be read, so nothing was changed. %s", err));
        return -1;
    }
    if (st == ST_IO) {
        app_notice(app, "Not saved", afmt(&app->fa, "The data file could not be written: %s", err));
        return -1;
    }
    app_new_data(app, data, &app->spare_ar);
    return outcome;
}

static void app_go(App *app, int tab) {
    app->tab = tab;
    set_str(&app->saved, "");
    app->follow = 1;
}

/* ---- the chronometer ------------------------------------------------------------------------------------- */

typedef struct {
    double now;
    const char *id;     /* a subject */
    ll seconds;         /* how long a session was */
    int has_first;
    double first;       /* the first start the chronometer must still have */
    int saved;          /* out: a session was saved */
} TimerCtx;

static int ch_start(void *ctx, Arena *a, J *d, int *outcome) {
    TimerCtx *c = (TimerCtx *)ctx;
    *outcome = timer_start(a, d, c->id, c->now);
    return *outcome;
}

static int ch_toggle(void *ctx, Arena *a, J *d, int *outcome) {
    TimerCtx *c = (TimerCtx *)ctx;
    *outcome = timer_toggle(a, d, c->now);
    return *outcome;
}

static int ch_finish(void *ctx, Arena *a, J *d, int *outcome) {
    TimerCtx *c = (TimerCtx *)ctx;
    c->saved = timer_finish(a, d, c->seconds, c->has_first, c->first);
    *outcome = 1;
    return 1; /* the file is written even when nothing was left to stop, like the Python edition does */
}

static void app_start(App *app, const char *subject_id) {
    if (app->model.timer.on) {
        flash(app, "A session is already open. Stop or discard it first.", 4);
        return;
    }
    TimerCtx c = {0};
    c.now = app_now();
    c.id = subject_id && *subject_id ? subject_id : NULL;
    if (app_change(app, ch_start, &c) > 0) {
        set_str(&app->pick, subject_id ? subject_id : "");
        set_str(&app->saved, "");
        app->tab = T_CHRONO;
    }
}

static void app_toggle(App *app) {
    if (!app->model.timer.on) {
        app_start(app, app->pick);
    } else {
        TimerCtx c = {0};
        c.now = app_now();
        app_change(app, ch_toggle, &c);
    }
}

static void app_finish(App *app, ll seconds, int has_first, double first) {
    if (!app->model.timer.on) return;
    if (!has_first) {
        has_first = 1;
        first = app->model.timer.first;
    }
    int si = app->model.timer.sid ? app_subject(app, app->model.timer.sid) : -1;
    const char *name = app_name_of(app, si);
    TimerCtx c = {0};
    c.seconds = seconds;
    c.has_first = has_first;
    c.first = first;
    int r = app_change(app, ch_finish, &c);
    if (r < 0) return;
    set_str(&app->saved, c.saved ? afmt(&app->fa, "Saved %s to %s.", dur(&app->fa, (double)seconds), name) : "");
}

/* parse a number the way Python's float() does for what a number field can hold: digits and at most one point */
static int parse_number(const char *s, double *out) {
    char *end;
    if (!*s) return 0;
    *out = strtod(s, &end);
    return end != s && !*end;
}

static void app_stop(App *app) {
    if (!app->model.timer.on) return;
    ll seconds = half_up(app_elapsed(app));
    if (seconds <= LONG_SESSION) {
        app_finish(app, seconds, 0, 0);
        return;
    }
    Modal *m = modal_new(M_FORM, "That was a long session");
    m->title = astr(&m->ar, m->title);
    m->kind = FK_LONG;
    m->number = app->model.timer.first;
    m->save_label = "Save";
    m->intro = afmt(&m->ar, "The chronometer shows %s. How many minutes did you actually study?", dur(&m->ar, (double)seconds));
    form_field(m, "minutes", "Minutes", F_NUMBER, afmt(&m->ar, "%lld", half_up((double)seconds / 60.0)), 1, "A number, such as 90");
    app_open_modal(app, m);
}

static void app_discard(App *app) {
    if (!app->model.timer.on) return;
    Modal *m = modal_new(M_QUESTION, "Discard this time?");
    m->kind = QA_DISCARD;
    m->text = "Discard this time? It will not be saved.";
    m->yes_label = "Discard";
    m->focus = 1;
    app_open_modal(app, m);
}

static int ch_set_timer_subject(void *ctx, Arena *a, J *d, int *outcome) {
    const char *id = (const char *)ctx;
    J *t = timer_node(d);
    if (!t) {
        *outcome = 0;
        return 0;
    }
    jset(a, t, "subjectId", id && *id ? jstr(a, id) : &j_null);
    *outcome = 1;
    return 1;
}

static void app_choose_subject(App *app, int step) {
    const Model *m = &app->model;
    int n = m->ns + 1, cur = 0;
    const char *current = m->timer.on ? (m->timer.sid ? m->timer.sid : "") : app->pick;
    for (int i = 0; i < m->ns; i++)
        if (strcmp(m->subs[i].id, current) == 0) {
            cur = i + 1;
            break;
        }
    int next = (cur + step % n + n) % n;
    const char *id = next ? m->subs[next - 1].id : "";
    char *copy = astr(&app->fa, id);
    set_str(&app->saved, "");
    if (m->timer.on) app_change(app, ch_set_timer_subject, copy);
    set_str(&app->pick, copy);
}

/* ---- subjects -------------------------------------------------------------------------------------------- */

typedef struct {
    App *app;
    const char *ident; /* the subject being edited, or NULL for a new one */
    const char *name;
    int color, difficulty;
    double hours;
    const char *exam;
    int chrono_tab;
    const char *made; /* out: the id of the new subject */
} SubjectCtx;

static int ch_subject(void *ctx, Arena *a, J *d, int *outcome) {
    SubjectCtx *c = (SubjectCtx *)ctx;
    J *subs = jfind(d, "subjects");
    if (c->ident) {
        for (int i = 0; i < subs->n; i++) {
            J *s = subs->u.a[i];
            if (strcmp(jtext(jfind(s, "id")), c->ident) != 0) continue;
            jset(a, s, "name", jstr(a, c->name));
            jset(a, s, "color", jint(a, c->color));
            jset(a, s, "goalHours", c->hours > 0 ? jflt(a, c->hours) : &j_null);
            jset(a, s, "examDate", c->exam ? jstr(a, c->exam) : &j_null);
            jset(a, s, "difficulty", jint(a, c->difficulty));
            *outcome = 1;
            return 1;
        }
        *outcome = 0;
        return 0;
    }
    J *s = jobj(a);
    const char *id = new_id(a);
    jset(a, s, "name", jstr(a, c->name));
    jset(a, s, "color", jint(a, c->color));
    jset(a, s, "goalHours", c->hours > 0 ? jflt(a, c->hours) : &j_null);
    jset(a, s, "examDate", c->exam ? jstr(a, c->exam) : &j_null);
    jset(a, s, "difficulty", jint(a, c->difficulty));
    jset(a, s, "id", jstr(a, id));
    jpush(a, subs, s);
    if (c->chrono_tab && timer_node(d)) jset(a, timer_node(d), "subjectId", jstr(a, id));
    c->made = id;
    *outcome = 1;
    return 1;
}

static void app_edit_subject(App *app, const Subj *subject) {
    int taken[8] = {0}, free_colour = 0;
    for (int i = 0; i < app->model.ns; i++) taken[app->model.subs[i].color % 8]++;
    for (int c = 1; c < 8; c++)
        if (taken[c] < taken[free_colour]) free_colour = c;
    Modal *m = modal_new(M_FORM, subject ? "Edit subject" : "New subject");
    m->kind = FK_SUBJECT;
    m->ident = subject ? astr(&m->ar, subject->id) : NULL;
    char num[40];
    if (subject && subject->goal) trim_fixed1(subject->goal, num, sizeof num);
    else num[0] = 0;
    form_field(m, "name", "Name", F_TEXT, subject ? subject->name : "", 1, "");
    form_field(m, "hours", "Hours planned", F_NUMBER, num, 0, "In total for this subject. Leave empty if you have no plan.");
    form_field(m, "exam", "Exam date", F_DATE, subject && subject->exam ? subject->exam : "", 0,
               "YYYY-MM-DD. PgUp and PgDn change the day. Leave empty if unknown.");
    static const Opt LEVELS[3] = {{"1", "Easy"}, {"2", "Medium"}, {"3", "Hard"}};
    Field *f = form_field(m, "difficulty", "How hard is it?", F_CHOICE, "", 0, "Left and Right choose.");
    field_options(m, f, LEVELS, 3, subject ? (subject->diff == 1 ? "1" : subject->diff == 3 ? "3" : "2") : "2");
    Opt colours[8];
    for (int i = 0; i < 8; i++) {
        colours[i].value = astr(&m->ar, afmt(&m->ar, "%d", i));
        colours[i].label = COLOUR_NAMES[i];
    }
    f = form_field(m, "colour", "Colour", F_COLOUR, "", 0, "Left and Right choose.");
    field_options(m, f, colours, 8, afmt(&m->ar, "%d", subject ? subject->color : free_colour));
    app_open_modal(app, m);
}

static Field *field_named(Modal *m, const char *name) {
    for (int i = 0; i < m->nfields; i++)
        if (strcmp(m->fields[i].name, name) == 0) return &m->fields[i];
    return NULL;
}

static const char *fval(App *app, Modal *m, const char *name) { return field_value(&app->fa, field_named(m, name)); }

static int is_date_text(const char *s, Day *day) {
    return strlen(s) == 10 && s[4] == '-' && s[7] == '-' && all_digits(s, 0, 4) && all_digits(s, 5, 7) && all_digits(s, 8, 10) &&
           parse_day(s, day);
}

static const char *save_subject(App *app, Modal *m) {
    double hours = 0;
    const char *h = fval(app, m, "hours"), *exam = fval(app, m, "exam");
    Day day;
    if (*h && !parse_number(h, &hours)) return "Hours planned must be a number.";
    if (*exam && !is_date_text(exam, &day)) return "Write the exam date as YYYY-MM-DD, for example 2027-01-14.";
    SubjectCtx c = {0};
    c.app = app;
    c.ident = m->ident;
    c.name = fval(app, m, "name");
    c.color = atoi(fval(app, m, "colour"));
    c.difficulty = atoi(fval(app, m, "difficulty"));
    c.hours = hours;
    c.exam = *exam ? exam : NULL;
    c.chrono_tab = app->tab == T_CHRONO;
    int result = app_change(app, ch_subject, &c);
    if (result == 0 && c.ident) app_notice(app, "Subject not found", "This subject was deleted in another window.");
    else if (result > 0 && !c.ident && app->tab == T_CHRONO) {
        set_str(&app->pick, c.made);
        set_str(&app->saved, "");
    }
    return NULL;
}

typedef struct {
    const char *id;
} IdCtx;

static int ch_delete_subject(void *ctx, Arena *a, J *d, int *outcome) {
    const char *id = ((IdCtx *)ctx)->id;
    J *subs = jfind(d, "subjects"), *ses = jfind(d, "sessions"), *kept = jarr(a), *t = timer_node(d);
    for (int i = 0; i < subs->n; i++)
        if (strcmp(jtext(jfind(subs->u.a[i], "id")), id) != 0) jpush(a, kept, subs->u.a[i]);
    jset(a, d, "subjects", kept);
    for (int i = 0; i < ses->n; i++) {
        const J *sid = jfind(ses->u.a[i], "subjectId");
        if (jis_str(sid) && strcmp(sid->u.s, id) == 0) jset(a, ses->u.a[i], "subjectId", &j_null);
    }
    if (t) {
        const J *sid = jfind(t, "subjectId");
        if (jis_str(sid) && strcmp(sid->u.s, id) == 0) jset(a, t, "subjectId", &j_null);
    }
    *outcome = 1;
    return 1;
}

static void app_delete_subject(App *app, const Subj *s) {
    int n = 0;
    for (int i = 0; i < app->model.nr; i++)
        if (app->model.rows[i].sid && strcmp(app->model.rows[i].sid, s->id) == 0) n++;
    Modal *m = modal_new(M_QUESTION, "Delete subject");
    m->kind = QA_DELETE_SUBJECT;
    m->ident = astr(&m->ar, s->id);
    m->text = afmt(&m->ar, "Delete \"%s\"?%s", clean(&m->ar, s->name),
                   n ? afmt(&m->ar, " Its %s will stay in your history as \"No subject\".", plural(&m->ar, n, "session")) : "");
    m->yes_label = "Delete";
    m->focus = 1;
    app_open_modal(app, m);
}

/* ---- sessions -------------------------------------------------------------------------------------------- */

typedef struct {
    const char *ident, *subject;
    ll seconds, start_ms;
    int unchanged;
} SessionCtx;

static int ch_session(void *ctx, Arena *a, J *d, int *outcome) {
    SessionCtx *c = (SessionCtx *)ctx;
    J *ses = jfind(d, "sessions");
    if (c->ident) {
        for (int i = 0; i < ses->n; i++) {
            J *x = ses->u.a[i];
            if (strcmp(jtext(jfind(x, "id")), c->ident) != 0) continue;
            jset(a, x, "subjectId", c->subject && *c->subject ? jstr(a, c->subject) : &j_null);
            jset(a, x, "seconds", jint(a, c->seconds));
            if (!c->unchanged) jset(a, x, "start", jint(a, c->start_ms));
            *outcome = 1;
            return 1;
        }
        *outcome = 0;
        return 0;
    }
    J *x = jobj(a);
    jset(a, x, "subjectId", c->subject && *c->subject ? jstr(a, c->subject) : &j_null);
    jset(a, x, "seconds", jint(a, c->seconds));
    jset(a, x, "id", jstr(a, new_id(a)));
    jset(a, x, "start", jint(a, c->start_ms));
    jpush(a, ses, x);
    *outcome = 1;
    return 1;
}

static void app_edit_session(App *app, const Row *session) {
    Local start = local_dt(session ? session->start : app_now() * 1000);
    char date[16], clock[8], minutes[40];
    format_day(start.day, date);
    snprintf(clock, sizeof clock, "%02d:%02d", start.hour, start.minute);
    const char *flt = valid_filter(app, app->log_subject);
    Modal *m = modal_new(M_FORM, session ? "Edit session" : "Log a past session");
    m->kind = FK_SESSION;
    m->ident = session ? astr(&m->ar, jtext(jfind(session->j, "id"))) : NULL;
    snprintf(minutes, sizeof minutes, "%s", "30");
    if (session) { /* round(seconds / 60, 2), then one decimal */
        char two[48];
        snprintf(two, sizeof two, "%.2f", session->sec / 60.0);
        trim_fixed1(strtod(two, NULL), minutes, sizeof minutes);
    }
    const char *subject_value = session ? (session->sid ? session->sid : "") : (strcmp(flt, "none") == 0 ? "" : flt);
    Opt *opts = (Opt *)aalloc(&m->ar, sizeof(Opt) * (size_t)(app->model.ns + 1));
    opts[0].value = "";
    opts[0].label = "No subject";
    for (int i = 0; i < app->model.ns; i++) {
        opts[i + 1].value = astr(&m->ar, app->model.subs[i].id);
        opts[i + 1].label = clean(&m->ar, app->model.subs[i].name);
    }
    Field *f = form_field(m, "subject", "Subject", F_SELECT, "", 0, "Left and Right choose.");
    field_options(m, f, opts, app->model.ns + 1, subject_value);
    form_field(m, "date", "Date", F_DATE, date, 1, "YYYY-MM-DD. PgUp and PgDn change the day.");
    form_field(m, "time", "Start time", F_TIME, clock, 1, "HH:MM, 24 hours. PgUp and PgDn change it by 5 minutes.");
    form_field(m, "minutes", "Length in minutes", F_NUMBER, minutes, 1, "A number, such as 45");
    m->text = astr(&m->ar, afmt(&m->ar, "%s %s", date, clock)); /* what the form showed first, to see whether the time was touched */
    m->number = (double)app_today(); /* "today" is the day the form was opened, even if midnight passes while it is open */
    app_open_modal(app, m);
}

static const char *save_session(App *app, Modal *m) {
    Day today = (Day)m->number, day;
    const char *date = fval(app, m, "date"), *time_text = fval(app, m, "time"), *mins = fval(app, m, "minutes");
    size_t n = strlen(time_text);
    int colon = n == 4 ? 1 : n == 5 ? 2 : -1, hour = 0, minute = 0;
    int valid_day = is_date_text(date, &day);
    int valid_time = colon > 0 && time_text[colon] == ':' && all_digits(time_text, 0, colon) && all_digits(time_text, colon + 1, (int)n) && n - (size_t)colon - 1 == 2;
    if (!valid_day) return "Write the date as YYYY-MM-DD.";
    if (day > today) return "The date cannot be in the future.";
    if (valid_time) {
        hour = atoi(time_text);
        minute = atoi(time_text + colon + 1);
    }
    if (!valid_time || hour > 23 || minute > 59) return "Write the time as HH:MM, for example 18:30.";
    double minutes = 0;
    if (!parse_number(mins, &minutes)) minutes = 0;
    if (minutes < 0.1) return "The length must be at least 0.1 minutes.";
    SessionCtx c = {0};
    c.ident = m->ident;
    c.subject = fval(app, m, "subject");
    c.seconds = half_up(minutes * 60);
    c.start_ms = local_ms(day, hour, minute);
    c.unchanged = m->ident && strcmp(m->text, afmt(&app->fa, "%s %02d:%02d", date, hour, minute)) == 0;
    int result = app_change(app, ch_session, &c);
    if (result == 0 && c.ident) app_notice(app, "Session not found", "This session was deleted in another window.");
    return NULL;
}

static int ch_delete_session(void *ctx, Arena *a, J *d, int *outcome) {
    const char *id = ((IdCtx *)ctx)->id;
    J *ses = jfind(d, "sessions"), *kept = jarr(a);
    for (int i = 0; i < ses->n; i++)
        if (strcmp(jtext(jfind(ses->u.a[i], "id")), id) != 0) jpush(a, kept, ses->u.a[i]);
    jset(a, d, "sessions", kept);
    *outcome = 1;
    return 1;
}

static void app_delete_session(App *app, const Row *r) {
    Modal *m = modal_new(M_QUESTION, "Delete session");
    m->kind = QA_DELETE_SESSION;
    m->ident = astr(&m->ar, jtext(jfind(r->j, "id")));
    m->text = afmt(&m->ar, "Delete this %s session?", dur(&m->ar, r->sec));
    m->yes_label = "Delete";
    m->focus = 1;
    app_open_modal(app, m);
}

/* ---- backups --------------------------------------------------------------------------------------------- */

/* the text of a path field: quotes around it taken off, and ~ at its start turned into the home folder */
static char *typed_path(Arena *a, const char *text) {
    const char *s = text;
    size_t n = strlen(s);
    while (n && (s[n - 1] == '"' || s[n - 1] == '\'')) n--;
    while (n && (*s == '"' || *s == '\'')) {
        s++;
        n--;
    }
    char *p = astrn(a, s, n);
    if (p[0] == '~') {
        size_t len = 1;
        char home[PATHMAX];
        while (p[len] && !is_sep(p[len])) len++;
        if (len == 1) {
            home_dir(home, sizeof home);
        } else {
            char name[256];
            snprintf(name, sizeof name, "%.*s", (int)(len - 1 < 255 ? len - 1 : 255), p + 1);
            home_dir_of(name, home, sizeof home);
        }
        if (home[0]) p = afmt(a, "%s%s", home, p + len);
    }
    {
        char *clean_path = (char *)aalloc(a, strlen(p) + 2);
        path_lexical(p, clean_path, strlen(p) + 2);
        return clean_path;
    }
}

static void write_export(App *app, const char *path) {
    char dir[PATHMAX];
    Buf b = {0};
    path_dir(path, dir, sizeof dir);
    int ok = os_mkdirs(dir);
    FILE *f = ok ? os_fopen(path, "wb") : NULL;
    if (f) {
        jwrite(&b, app->data);
        ok = fwrite(b.p, 1, b.n, f) == b.n;
        if (fclose(f) != 0) ok = 0;
    } else {
        ok = 0;
    }
    free(b.p);
    if (!ok) {
        app_notice(app, "Not exported", afmt(&app->fa, "The file could not be written: %s", strerror(errno)));
        return;
    }
    flash(app, afmt(&app->fa, "Exported to %s", path), 8);
}

static const char *save_export(App *app, Modal *m) {
    const char *typed = fval(app, m, "path");
    char *path = typed_path(&app->fa, typed);
    FInfo fi;
    if (!*typed) return "Type where to save the file.";
    if (!*path) path = (char *)".";
    if (os_stat(path, &fi) && fi.is_dir) return afmt(&app->fa, "That is a folder. Add a file name, for example %s.", m->text);
    if (os_stat(path, &fi)) {
        Modal *q = modal_new(M_QUESTION, "Replace this file?");
        q->kind = QA_WRITE_EXPORT;
        q->ident = astr(&q->ar, path);
        q->text = afmt(&q->ar, "%s already exists. Replace it?", path);
        q->yes_label = "Replace";
        q->focus = 1;
        app_open_modal(app, q);
    } else {
        write_export(app, path);
    }
    return NULL;
}

static void app_export(App *app) {
    int y, mo, d;
    civil_from_days(app_today(), &y, &mo, &d);
    char name[64], full[PATHMAX * 2];
    snprintf(name, sizeof name, "study-log-%04d-%02d-%02d.json", y, mo, d);
    path_join(app->export_dir, name, full, sizeof full);
    Modal *m = modal_new(M_FORM, "Export a backup");
    m->kind = FK_EXPORT;
    m->text = astr(&m->ar, name); /* the name that is suggested, for the message about folders */
    m->save_label = "Export";
    m->intro = "Saves everything (subjects, sessions and the chronometer) in one file.";
    form_field(m, "path", "File", F_TEXT, full, 1, "");
    app_open_modal(app, m);
}

static int is_object_with_lists(const J *d) {
    const J *s = jfind(d, "subjects"), *x = jfind(d, "sessions");
    return d && d->t == J_OBJ && s && s->t == J_ARR && x && x->t == J_ARR;
}

static const char *save_import(App *app, Modal *m) {
    const char *typed = fval(app, m, "path");
    char *path = typed_path(&app->fa, typed), err[200];
    FInfo fi;
    size_t n = 0;
    const char *why = "";
    if (os_stat(path, &fi) && fi.size > MAX_FILE) return "That file is too large to be a Study Tracker backup.";
    char *text = os_stat(path, &fi) ? read_file(path, &n, MAX_FILE + 1, &why) : NULL;
    if (!text) return "That file is not a Study Tracker backup.";
    Modal *q = modal_new(M_QUESTION, "Replace everything?");
    J *imported = jparse(&q->ar, text, n, err, sizeof err);
    free(text);
    if (!imported || !is_object_with_lists(imported)) {
        modal_free(q);
        return "That file is not a Study Tracker backup.";
    }
    q->kind = QA_IMPORT;
    q->payload = imported;
    q->text = "Replace everything here with the contents of this file?";
    q->yes_label = "Replace";
    q->focus = 1;
    app_open_modal(app, q);
    return NULL;
}

static void app_import(App *app) {
    Modal *m = modal_new(M_FORM, "Import a backup");
    m->kind = FK_IMPORT;
    m->save_label = "Import";
    m->intro = "Type or paste the path of a Study Tracker backup file. Everything here is replaced by it.";
    form_field(m, "path", "File", F_TEXT, "", 1, "");
    app_open_modal(app, m);
}

/* what a form does with its values: it returns a problem to show, or NULL when it is done */
static const char *form_save(App *app, Modal *m) {
    switch (m->kind) {
    case FK_SUBJECT: return save_subject(app, m);
    case FK_SESSION: return save_session(app, m);
    case FK_EXPORT: return save_export(app, m);
    case FK_IMPORT: return save_import(app, m);
    default: {
        double minutes = 0;
        if (!parse_number(fval(app, m, "minutes"), &minutes)) minutes = 0;
        if (!(minutes > 0)) return "Enter the number of minutes you really studied.";
        app_finish(app, half_up(minutes * 60), 1, m->number);
        return NULL;
    }
    }
}

static void question_yes(App *app, Modal *m) {
    switch (m->kind) {
    case QA_DISCARD:
        app_finish(app, 0, 0, 0);
        break;
    case QA_DELETE_SUBJECT: {
        IdCtx c = {m->ident};
        app_change(app, ch_delete_subject, &c);
        if (strcmp(app->pick, m->ident) == 0) set_str(&app->pick, "");
        break;
    }
    case QA_DELETE_SESSION: {
        IdCtx c = {m->ident};
        app_change(app, ch_delete_session, &c);
        break;
    }
    case QA_WRITE_EXPORT:
        write_export(app, m->ident);
        break;
    default: { /* the imported backup replaces everything */
        char err[PATHMAX + 300];
        J *data;
        int outcome = 0;
        normalize(&m->ar, m->payload, now_sec() * 1000.0);
        int st = store_update(&app->store, &app->spare_ar, swap_in, m->payload, &data, &outcome, err, sizeof err);
        if (st != ST_OK) {
            app_notice(app, "Not imported", err);
            break;
        }
        app_new_data(app, data, &app->spare_ar);
        set_str(&app->pick, "");
        set_str(&app->saved, "");
        flash(app, "Imported. Everything was replaced.", 4);
        break;
    }
    }
}

/* ---- keys ------------------------------------------------------------------------------------------------ */

static void app_move(App *app, int which, int step, int count) {
    app->cursor[which] = imax(0, imin(count - 1, app->cursor[which] + step));
    app->follow = 1;
}

static void page_scroll(App *app, u32 k) {
    int page = imax(1, app->h - 6);
    if (k == K_PGDN) app->scroll[app->tab] += page;
    else if (k == K_PGUP) app->scroll[app->tab] = imax(0, app->scroll[app->tab] - page);
    else if (k == K_HOME) app->scroll[app->tab] = 0;
    else if (k == K_END) app->scroll[app->tab] = 1000000;
    app->follow = 0;
}

/* the next (or previous) subject filter after current, as the text that stands for it */
static const char *next_filter(App *app, const char *current, int step) {
    const char **opts = (const char **)aalloc(&app->fa, sizeof(char *) * (size_t)(app->model.ns + 3));
    int n = filter_options(app, opts, app->model.ns + 3), cur = 0;
    const char *valid = valid_filter(app, current);
    for (int i = 0; i < n; i++)
        if (strcmp(opts[i], valid) == 0) {
            cur = i;
            break;
        }
    return opts[(cur + step % n + n) % n];
}

static void keys_chrono(App *app, u32 k) {
    if (k == ' ' || k == K_ENTER) app_toggle(app);
    else if (k == 's' || k == 'S') app_stop(app);
    else if (k == 'd' || k == 'D') app_discard(app);
    else if (k == K_LEFT || k == K_RIGHT) {
        if (app->model.ns) app_choose_subject(app, k == K_LEFT ? -1 : 1);
    } else if (k == 'n' || k == 'N') app_edit_subject(app, NULL);
}

static void keys_planner(App *app, u32 k) {
    app_ensure_plan(app);
    Out **order = (Out **)aalloc(&app->fa, sizeof(Out *) * (size_t)(app->plan.n + 1));
    int n = planner_order(app, order), cur = app->cursor[CUR_PLANNER];
    if (k == K_UP || k == K_DOWN) app_move(app, CUR_PLANNER, k == K_UP ? -1 : 1, n);
    else if (k == K_PGUP || k == K_PGDN || k == K_HOME || k == K_END) page_scroll(app, k);
    else if (k == 'n' || k == 'N') app_edit_subject(app, NULL);
    else if (n && cur >= 0 && cur < n) {
        const Out *o = order[cur];
        if (k == K_ENTER && o->status == S_ACTIVE) app_start(app, o->x->id);
        else if (k == 'e' || k == 'E' || k == K_ENTER) app_edit_subject(app, o->x);
    }
}

static void keys_stats(App *app, u32 k) {
    if (k == K_LEFT || k == K_RIGHT) {
        app->range = (app->range + (k == K_RIGHT ? 1 : 3)) % 4;
    } else if (k == 'f' || k == 'F') {
        set_str(&app->stats_subject, next_filter(app, app->stats_subject, k == 'f' ? 1 : -1));
    } else if (k == K_UP || k == K_DOWN) {
        app->scroll[T_STATS] = imax(0, app->scroll[T_STATS] + (k == K_UP ? -2 : 2));
        app->follow = 0;
    } else if (k == K_PGUP || k == K_PGDN || k == K_HOME || k == K_END) {
        page_scroll(app, k);
    }
}

static void keys_sessions(App *app, u32 k) {
    int nflat, nd;
    Row **flat = visible_sessions(app, &nflat, &nd);
    int cur = app->cursor[CUR_SESSIONS];
    if (k == K_UP || k == K_DOWN) {
        if (k == K_DOWN && cur >= nflat - 1 && nd > app->days) app->days += 14;
        int after;
        visible_sessions(app, &after, &nd);
        app_move(app, CUR_SESSIONS, k == K_UP ? -1 : 1, after);
    } else if (k == K_PGUP || k == K_PGDN) {
        app_move(app, CUR_SESSIONS, k == K_PGUP ? -8 : 8, nflat);
    } else if (k == K_HOME) {
        app_move(app, CUR_SESSIONS, -1000000, nflat);
    } else if (k == K_END) {
        app_move(app, CUR_SESSIONS, 1000000, nflat);
    } else if (k == 'a' || k == 'A' || k == 'n' || k == 'N') {
        app_edit_session(app, NULL);
    } else if (k == 'f' || k == 'F') {
        set_str(&app->log_subject, next_filter(app, app->log_subject, k == 'f' ? 1 : -1));
        app->days = 14;
        app->cursor[CUR_SESSIONS] = 0;
        app->follow = 1;
    } else if (k == 'o' || k == 'O') {
        app->days += 14;
    } else if (nflat && cur >= 0 && cur < nflat) {
        const Row *x = flat[cur];
        if (k == K_ENTER || k == 'e' || k == 'E') app_edit_session(app, x);
        else if (k == K_DEL || k == K_BS || k == 'x' || k == 'X') app_delete_session(app, x);
    }
}

static void keys_subjects(App *app, u32 k) {
    int ns = app->model.ns, cols = subject_cols(app->w - 2), cur = app->cursor[CUR_SUBJECTS];
    if (k == K_LEFT || k == K_RIGHT) app_move(app, CUR_SUBJECTS, k == K_LEFT ? -1 : 1, ns);
    else if (k == K_UP || k == K_DOWN) app_move(app, CUR_SUBJECTS, k == K_UP ? -cols : cols, ns);
    else if (k == K_HOME) app_move(app, CUR_SUBJECTS, -1000000, ns);
    else if (k == K_END) app_move(app, CUR_SUBJECTS, 1000000, ns);
    else if (k == K_PGUP || k == K_PGDN) page_scroll(app, k);
    else if (k == 'n' || k == 'N') app_edit_subject(app, NULL);
    else if (ns && cur >= 0 && cur < ns) {
        const Subj *s = &app->model.subs[cur];
        if (k == K_ENTER) app_start(app, s->id);
        else if (k == 'e' || k == 'E') app_edit_subject(app, s);
        else if (k == K_DEL || k == K_BS || k == 'x' || k == 'X') app_delete_subject(app, s);
    }
}

static void app_on_key(App *app, u32 k) {
    if (k == K_CTRL_C) {
        app->quit = 1;
        return;
    }
    if (app->modal) {
        Modal *m = app->modal;
        app->handling = m;
        int close = modal_key(app, m, k);
        app->handling = NULL;
        if (app->modal != m) modal_free(m); /* the dialog was replaced by another one while it handled the key */
        else if (close) {
            app->modal = NULL;
            modal_free(m);
        }
        return;
    }
    if (k == 'q' || k == 'Q') {
        app->quit = 1;
    } else if (k == '?' || k == K_F1) {
        Modal *m = modal_new(M_HELP, "Keys");
        app_open_modal(app, m);
    } else if (k >= '1' && k <= '5') {
        app_go(app, (int)(k - '1'));
    } else if (k == K_TAB || k == K_BTAB) {
        app_go(app, (app->tab + (k == K_TAB ? 1 : NTABS - 1)) % NTABS);
    } else if (k == 'b' || k == 'B') {
        app_export(app);
    } else if (k == 'i' || k == 'I') {
        app_import(app);
    } else {
        switch (app->tab) {
        case T_CHRONO: keys_chrono(app, k); break;
        case T_PLANNER: keys_planner(app, k); break;
        case T_STATS: keys_stats(app, k); break;
        case T_SESSIONS: keys_sessions(app, k); break;
        default: keys_subjects(app, k); break;
        }
    }
}

/* ------------------------------------------------------------------------------------------------------------- *
 * drawing the whole screen
 * ------------------------------------------------------------------------------------------------------------- */

#define MIN_W 80
#define MIN_H 24

typedef struct {
    const char *key, *name;
} Hint;

static int footer_keys(const App *app, Hint *out) {
    int n = 0;
    const Timer *t = &app->model.timer;
    switch (app->tab) {
    case T_CHRONO:
        out[n++] = (Hint){"Space", !t->on ? "Start" : t->started ? "Pause" : "Resume"};
        if (t->on) {
            out[n++] = (Hint){"S", "Stop and save"};
            out[n++] = (Hint){"D", "Discard"};
        }
        out[n++] = (Hint){"\xe2\x86\x90 \xe2\x86\x92", "Subject"};
        out[n++] = (Hint){"N", "New subject"};
        break;
    case T_PLANNER:
        out[n++] = (Hint){"\xe2\x86\x91 \xe2\x86\x93", "Choose"};
        out[n++] = (Hint){"Enter", "Start"};
        out[n++] = (Hint){"E", "Edit"};
        out[n++] = (Hint){"N", "New subject"};
        break;
    case T_STATS:
        out[n++] = (Hint){"\xe2\x86\x90 \xe2\x86\x92", "Period"};
        out[n++] = (Hint){"F", "Subject"};
        out[n++] = (Hint){"\xe2\x86\x91 \xe2\x86\x93", "Scroll"};
        break;
    case T_SESSIONS:
        out[n++] = (Hint){"\xe2\x86\x91 \xe2\x86\x93", "Choose"};
        out[n++] = (Hint){"Enter", "Edit"};
        out[n++] = (Hint){"Del", "Delete"};
        out[n++] = (Hint){"A", "Add"};
        out[n++] = (Hint){"F", "Subject"};
        out[n++] = (Hint){"O", "Older"};
        break;
    default:
        out[n++] = (Hint){"Arrows", "Choose"};
        out[n++] = (Hint){"Enter", "Start"};
        out[n++] = (Hint){"E", "Edit"};
        out[n++] = (Hint){"Del", "Delete"};
        out[n++] = (Hint){"N", "New"};
        break;
    }
    return n;
}

static void draw_header(App *app, Canvas *cv) {
    const Theme *th = &app->theme;
    int w = cv->w, x = 12;
    put(cv, 1, 0, "STUDY TRACKER", th->accent, NC, BOLD);
    for (int i = 0; i < NTABS; i++) {
        const char *label = afmt(&app->fa, "%d %s", i + 1, w >= 100 ? TAB_NAME[i] : SHORT_TABS[i]);
        tab_label(cv, x, 0, label, i == app->tab, th);
        x += (int)strlen(label) + 3;
    }
    double now = app_now();
    Local l = local_of_seconds((ll)ffloor(now), 0);
    int y, m, d;
    civil_from_days(l.day, &y, &m, &d);
    struct {
        const char *text;
        u32 colour;
    } parts[2];
    int n = 0;
    const Timer *t = &app->model.timer;
    char clock[32];
    clock_text(app_elapsed(app), clock);
    if (t->on) {
        parts[n].text = t->started ? afmt(&app->fa, "\xe2\x97\x8f %s", clock) : afmt(&app->fa, "\xe2\x97\x8b %s paused", clock);
        parts[n++].colour = t->started ? th->chart : th->accent;
    }
    parts[n].text = afmt(&app->fa, "%.3s %d %.3s  %02d:%02d", WEEKDAYS[weekday_of(l.day)], d, MONTHS[m - 1], l.hour, l.minute);
    parts[n++].colour = th->soft;
    int right = w - 1;
    for (int i = n - 1; i >= 0; i--) {
        if (right - tw(parts[i].text) - 1 > x) {
            right -= tw(parts[i].text);
            put(cv, right, 0, parts[i].text, parts[i].colour, NC, parts[i].colour != th->soft ? BOLD : 0);
            right -= 3;
        }
    }
}

static void draw_footer(App *app, Canvas *cv) {
    const Theme *th = &app->theme;
    int w = cv->w, y = cv->h - 1;
    if (app->message[0] && app_now() < app->message_until) {
        put(cv, 1, y, clip(&app->fa, app->message, w - 2), th->text, NC, BOLD);
        return;
    }
    static const Hint right[3] = {{"?", "Help"}, {"B", "Backup"}, {"Q", "Quit"}};
    int rw = 0, x;
    for (int i = 0; i < 3; i++) rw += (int)strlen(right[i].key) + (int)strlen(right[i].name) + 3;
    x = w - 1 - rw;
    for (int i = 0; i < 3; i++) {
        put(cv, x, y, right[i].key, th->accent, NC, BOLD);
        put(cv, x + (int)strlen(right[i].key) + 1, y, right[i].name, th->soft, NC, 0);
        x += (int)strlen(right[i].key) + (int)strlen(right[i].name) + 3;
    }
    Hint keys[8];
    int n = footer_keys(app, keys);
    x = 1;
    for (int i = 0; i < n; i++) {
        int width = tw(keys[i].key) + (int)strlen(keys[i].name) + 3;
        if (x + width > w - rw - 2) break;
        put(cv, x, y, keys[i].key, th->accent, NC, BOLD);
        put(cv, x + tw(keys[i].key) + 1, y, keys[i].name, th->soft, NC, 0);
        x += width;
    }
}

/* The whole screen as a canvas (app->screen). */
static void app_draw(App *app) {
    areset(&app->fa);
    const Theme *th = &app->theme;
    int w = app->w, h = app->h;
    Canvas *cv = &app->screen;
    canvas_reset(cv, w, h, th->text, th->bg, 0);
    app->focus.has = 0;
    if (w < MIN_W || h < MIN_H) {
        const char *lines[3] = {"Study Tracker needs a larger window.", afmt(&app->fa, "It is %d x %d now; it needs at least %d x %d.", w, h, MIN_W, MIN_H),
                                "Make this window bigger (or use a smaller font)."};
        for (int i = 0; i < 3; i++)
            put(cv, imax(0, (w - (int)strlen(lines[i])) / 2), imax(0, h / 2 - 1 + i), clip(&app->fa, lines[i], w), i == 0 ? th->text : th->soft, NC, i == 0 ? BOLD : 0);
        return;
    }
    draw_header(app, cv);
    draw_footer(app, cv);
    int pad = h >= 30 ? 1 : 0, vx = 1, vy = 1 + pad, vw = w - 2, vh = h - 2 - pad;
    switch (app->tab) {
    case T_CHRONO: view_chrono(app, vw, vh); break;
    case T_PLANNER: view_planner(app, vw, vh); break;
    case T_STATS: view_stats(app, vw, vh); break;
    case T_SESSIONS: view_sessions(app, vw, vh); break;
    default: view_subjects(app, vw, vh); break;
    }
    const Canvas *content = &app->page;
    int top = app->scroll[app->tab];
    if (content->h <= vh) {
        top = 0;
    } else {
        if (app->follow && app->focus.has) {
            int a = app->focus.a, b = app->focus.b;
            if (a < top + (a > 3 ? 2 : 0)) top = imax(0, a > 3 ? a - 2 : 0);
            if (b > top + vh) top = b - vh;
        }
        top = imax(0, imin(top, content->h - vh));
    }
    app->scroll[app->tab] = top;
    blit(cv, content, vx, vy, 0, top, vw, vh);
    if (content->h > vh) {
        int thumb = imax(1, vh * vh / content->h), where = top * (vh - thumb) / imax(1, content->h - vh);
        for (int i = 0; i < vh; i++) {
            int on = where <= i && i < where + thumb;
            put_rep(cv, w - 1, vy + i, on ? FULL : 0x2591, 1, on ? th->soft : th->faint, NC, 0);
        }
    }
    if (app->modal) {
        dim_all(cv, 0.55); /* the page stays visible behind the dialog, but faint */
        modal_draw(app, app->modal, cv);
    }
}

/* ------------------------------------------------------------------------------------------------------------- *
 * the main loop
 * ------------------------------------------------------------------------------------------------------------- */

typedef struct {
    ll second;
    ll minute;
    Day today;
    int message;
} Signature;

/* What the screen shows that changes by itself as time passes. The seconds on the chronometer change when the
 * chronometer says so, which is not at the turn of a clock second: the screen must follow that moment. */
static Signature signature(const App *app) {
    double now = app_now();
    Signature s;
    s.second = app->model.timer.on ? whole_seconds(app_elapsed(app)) : 0;
    s.minute = (ll)ffloor(now / 60.0);
    s.today = today_of(now);
    s.message = app->message[0] && now < app->message_until;
    return s;
}

static int same_signature(Signature a, Signature b) {
    return a.second == b.second && a.minute == b.minute && a.today == b.today && a.message == b.message;
}

/* How long to sleep (in milliseconds) until something on the screen changes by itself: the next second of a
 * running chronometer, the next minute, the end of a message. At most a second, to look at the disk and the clock. */
static int wait_ms(const App *app) {
    double now = app_now(), best = 1.0;
    const Timer *t = &app->model.timer;
    if (t->on && t->started) {
        double e = app_elapsed(app), to_next = ffloor(e) + 1.0 - e;
        if (to_next < best) best = to_next;
    }
    double to_minute = 60.0 - (now - 60.0 * ffloor(now / 60.0));
    if (to_minute < best) best = to_minute;
    if (app->message[0] && app->message_until > now && app->message_until - now < best) best = app->message_until - now;
    int ms = (int)(best * 1000.0) + 2; /* a little after the moment, never before it */
#ifdef _WIN32
    if (ms > 250) ms = 250; /* the console tells nothing about a change of its size: look now and then */
#endif
    return ms < 1 ? 1 : ms;
}

static const char *window_title(App *app) {
    const Timer *t = &app->model.timer;
    char clock[32];
    if (!t->on) return "Study Tracker";
    clock_text(app_elapsed(app), clock);
    return afmt(&app->fa, "%s%s - Study Tracker", t->started ? "" : "Paused ", clock);
}

/* Pick up changes made by another window or edition. */
static int check_disk(App *app) {
    char err[PATHMAX + 300];
    J *d;
    if (app->modal) return 0;
    Stamp st = store_stamp(&app->store);
    if (stamp_same(st, app->stamp)) return 0;
    areset(&app->spare_ar);
    if (store_load(&app->store, &app->spare_ar, &d, err, sizeof err) != ST_OK) {
        app->stamp = st;
        flash(app, afmt(&app->fa, "The data file cannot be read: %s", err), 10);
        return 1;
    }
    app_new_data(app, d, &app->spare_ar);
    app->stamp = st;
    return 1;
}

static u32 key_buffer[8192];

static void app_run(App *app) {
    Signature shown = {0, 0, 0, 0};
    char title[128] = "";
    int dirty = 1;
    while (!app->quit && !g_signal) {
        int cols, rows;
        term_size(&cols, &rows);
        if (cols != app->w || rows != app->h) {
            app->w = cols;
            app->h = rows;
            screen_forget(&app->term);
            dirty = 1;
        }
        double real = wall_clock();
        if (real - app->checked > 1) {
            app->checked = real;
            if (check_disk(app)) dirty = 1;
        }
        Signature s = signature(app);
        if (dirty || !same_signature(s, shown)) {
            shown = s;
            app_draw(app);
            app->out.n = 0;
            screen_draw(&app->term, &app->screen, &app->out);
            if (app->out.n) term_write(app->out.p, app->out.n);
            const char *text = window_title(app);
            if (strcmp(text, title) != 0) {
                snprintf(title, sizeof title, "%s", text);
                term_title(title);
            }
            dirty = 0;
        }
        int n = term_keys(wait_ms(app), key_buffer, (int)COUNT(key_buffer));
        for (int i = 0; i < n; i++) {
            app_on_key(app, key_buffer[i]);
            dirty = 1;
            if (app->quit) break;
        }
    }
}

/* Set everything up with the data that is saved. Returns 0 (and says why in err) when the data cannot be used. */
static int app_init(App *app, const char *path, int depth, int ascii, int w, int h, char *err, size_t errsz) {
    memset(app, 0, sizeof *app);
    store_init(&app->store, path);
    if (store_load(&app->store, &app->data_ar, &app->data, err, errsz) != ST_OK) return 0;
    app->stamp = store_stamp(&app->store);
    model_build(&app->model, app->data);
    app->tab = T_CHRONO;
    app->range = 0;
    app->days = 14;
    app->follow = 1;
    set_str(&app->pick, "");
    set_str(&app->saved, "");
    set_str(&app->stats_subject, "");
    set_str(&app->log_subject, "");
    app->w = w;
    app->h = h;
    app->depth = depth;
    app->ascii = ascii;
    app->theme = depth == 16 ? theme16() : THEME;
    app->term.depth = depth;
    app->term.ascii = ascii;
    snprintf(app->export_dir, sizeof app->export_dir, "%s", app->store.dir);
    return 1;
}

/* ------------------------------------------------------------------------------------------------------------- *
 * is a web edition serving this data right now?
 *
 * The web editions answer GET /api/ping on one of the ports 8765 to 8774 with the file they use. If one of them has
 * this file open, two programs would each keep their own idea of the data, so this one refuses to start. The ten
 * ports are tried at the same time and the whole check takes at most a third of a second (usually a millisecond).
 * ------------------------------------------------------------------------------------------------------------- */

#define PORT_FIRST 8765
#define PORT_COUNT 10
#define PROBE_MS 300

enum { PR_DONE, PR_CONNECT, PR_SEND, PR_READ };

typedef struct {
    intptr_t fd;
    int state, ready, n, seen;
    char reply[2048];
} Probe;

static ll tick_ms(void) {
#ifdef _WIN32
    return (ll)GetTickCount64();
#else
    struct timespec ts;
    clock_gettime(CLOCK_MONOTONIC, &ts);
    return (ll)ts.tv_sec * 1000 + ts.tv_nsec / 1000000;
#endif
}

#ifdef _WIN32
/* The sockets library is only loaded when this check runs: no extra library has to be named when building. */
typedef struct {
    int (WINAPI *startup)(WORD, void *);
    SOCKET (WINAPI *open)(int, int, int);
    int (WINAPI *control)(SOCKET, long, u_long *);
    int (WINAPI *connect)(SOCKET, const struct sockaddr *, int);
    int (WINAPI *send)(SOCKET, const char *, int, int);
    int (WINAPI *recv)(SOCKET, char *, int, int);
    int (WINAPI *select)(int, fd_set *, fd_set *, fd_set *, const struct timeval *);
    int (WINAPI *close)(SOCKET);
    int (WINAPI *option)(SOCKET, int, int, char *, int *);
    int (WINAPI *last_error)(void);
} Net;

static Net net;

static int net_load(void) {
    HMODULE dll = LoadLibraryA("ws2_32.dll");
    FARPROC f;
    char data[1024]; /* a WSADATA is smaller than this */
    if (!dll) return 0;
#define NET_FN(field, name) \
    f = GetProcAddress(dll, name); \
    if (!f) return 0; \
    memcpy(&net.field, &f, sizeof f)
    NET_FN(startup, "WSAStartup");
    NET_FN(open, "socket");
    NET_FN(control, "ioctlsocket");
    NET_FN(connect, "connect");
    NET_FN(send, "send");
    NET_FN(recv, "recv");
    NET_FN(select, "select");
    NET_FN(close, "closesocket");
    NET_FN(option, "getsockopt");
    NET_FN(last_error, "WSAGetLastError");
#undef NET_FN
    return net.startup(MAKEWORD(2, 2), data) == 0;
}

static int net_start(Probe *p, int port) {
    struct sockaddr_in a;
    u_long one = 1;
    SOCKET s = net.open(AF_INET, SOCK_STREAM, 0);
    if (s == INVALID_SOCKET) return 0;
    net.control(s, (long)FIONBIO, &one);
    memset(&a, 0, sizeof a);
    a.sin_family = AF_INET;
    a.sin_port = (u_short)(((port & 0xff) << 8) | ((port >> 8) & 0xff));
    a.sin_addr.S_un.S_addr = 0x0100007fu; /* 127.0.0.1 in network order, on a little-endian machine */
    if (net.connect(s, (const struct sockaddr *)&a, (int)sizeof a) == 0) {
        p->fd = (intptr_t)s;
        p->state = PR_SEND;
        return 1;
    }
    if (net.last_error() == WSAEWOULDBLOCK) {
        p->fd = (intptr_t)s;
        p->state = PR_CONNECT;
        return 1;
    }
    net.close(s);
    return 0;
}

static int net_connected(intptr_t fd) {
    int err = 1, len = (int)sizeof err;
    return net.option((SOCKET)fd, SOL_SOCKET, SO_ERROR, (char *)&err, &len) == 0 && err == 0;
}

static int net_send(intptr_t fd, const char *s, int n) { return net.send((SOCKET)fd, s, n, 0) == n; }

static int net_recv(intptr_t fd, char *buf, int cap) {
    int got = net.recv((SOCKET)fd, buf, cap, 0);
    if (got < 0) return net.last_error() == WSAEWOULDBLOCK ? -2 : -1;
    return got;
}

static void net_close(intptr_t fd) { net.close((SOCKET)fd); }

static void net_wait(Probe *p, int n, int ms) {
    fd_set rd, wr, ex;
    struct timeval tv;
    int i, any = 0;
    rd.fd_count = wr.fd_count = ex.fd_count = 0;
    for (i = 0; i < n; i++) {
        if (p[i].state == PR_CONNECT) {
            wr.fd_array[wr.fd_count++] = (SOCKET)p[i].fd;
            ex.fd_array[ex.fd_count++] = (SOCKET)p[i].fd;
            any = 1;
        } else if (p[i].state == PR_READ) {
            rd.fd_array[rd.fd_count++] = (SOCKET)p[i].fd;
            any = 1;
        }
        p[i].ready = 0;
    }
    if (!any) return;
    tv.tv_sec = ms / 1000;
    tv.tv_usec = (ms % 1000) * 1000;
    if (net.select(0, rd.fd_count ? &rd : NULL, wr.fd_count ? &wr : NULL, ex.fd_count ? &ex : NULL, &tv) <= 0) return;
    for (i = 0; i < n; i++) {
        u_int k;
        fd_set *sets[3] = {&rd, &wr, &ex};
        for (k = 0; k < 3; k++) {
            u_int j;
            for (j = 0; j < sets[k]->fd_count; j++)
                if (sets[k]->fd_array[j] == (SOCKET)p[i].fd) p[i].ready = 1;
        }
    }
}
#else
static int net_load(void) { return 1; }

static int net_start(Probe *p, int port) {
    struct sockaddr_in a;
    int fd = socket(AF_INET, SOCK_STREAM, 0);
    if (fd < 0) return 0;
    fcntl(fd, F_SETFL, fcntl(fd, F_GETFL, 0) | O_NONBLOCK);
    memset(&a, 0, sizeof a);
    a.sin_family = AF_INET;
    a.sin_port = htons((unsigned short)port);
    a.sin_addr.s_addr = htonl(INADDR_LOOPBACK);
    if (connect(fd, (struct sockaddr *)&a, sizeof a) == 0) {
        p->fd = fd;
        p->state = PR_SEND;
        return 1;
    }
    if (errno == EINPROGRESS) {
        p->fd = fd;
        p->state = PR_CONNECT;
        return 1;
    }
    close(fd);
    return 0;
}

static int net_connected(intptr_t fd) {
    int err = 1;
    socklen_t len = sizeof err;
    return getsockopt((int)fd, SOL_SOCKET, SO_ERROR, &err, &len) == 0 && err == 0;
}

static int net_send(intptr_t fd, const char *s, int n) {
#ifdef MSG_NOSIGNAL
    return send((int)fd, s, (size_t)n, MSG_NOSIGNAL) == n;
#else
    return send((int)fd, s, (size_t)n, 0) == n;
#endif
}

static int net_recv(intptr_t fd, char *buf, int cap) {
    ssize_t got = recv((int)fd, buf, (size_t)cap, 0);
    if (got < 0) return errno == EAGAIN || errno == EWOULDBLOCK || errno == EINTR ? -2 : -1;
    return (int)got;
}

static void net_close(intptr_t fd) { close((int)fd); }

static void net_wait(Probe *p, int n, int ms) {
    struct pollfd fds[PORT_COUNT];
    int map[PORT_COUNT], k = 0, i;
    for (i = 0; i < n; i++) {
        p[i].ready = 0;
        if (p[i].state == PR_CONNECT || p[i].state == PR_READ) {
            fds[k].fd = (int)p[i].fd;
            fds[k].events = p[i].state == PR_CONNECT ? POLLOUT : POLLIN;
            fds[k].revents = 0;
            map[k++] = i;
        }
    }
    if (k == 0 || poll(fds, (nfds_t)k, ms) <= 0) return;
    for (i = 0; i < k; i++)
        if (fds[i].revents) p[map[i]].ready = 1;
}
#endif

static void probe_finish(Probe *q) {
    if (q->state != PR_DONE) net_close(q->fd);
    q->state = PR_DONE;
}

/* Does a reply that looks like {"app": "study-log", "design": ..., "data": ...} name this data file? */
static int probe_matches(const Probe *q, const char *path, char *design, size_t cap) {
    Arena a = {0};
    char err[64];
    char *body;
    J *info;
    int hit = 0;
    if (q->n < 12 || strncmp(q->reply, "HTTP/1.", 7) != 0 || q->reply[9] != '2') return 0;
    body = strstr(q->reply, "\r\n\r\n");
    if (!body) return 0;
    body += 4;
    info = jparse(&a, body, strlen(body), err, sizeof err);
    if (info && info->t == J_OBJ) {
        const J *app = jfind(info, "app"), *data = jfind(info, "data"), *dsg = jfind(info, "design");
        if (jis_str(app) && strcmp(app->u.s, "study-log") == 0 && jis_str(data) && path_equal(data->u.s, path)) {
            snprintf(design, cap, "%s", jis_str(dsg) && *dsg->u.s ? dsg->u.s : "minimal");
            hit = 1;
        }
    }
    afree(&a);
    return hit;
}

static int web_edition_running(const char *path, char *design, size_t cap) {
    Probe p[PORT_COUNT];
    int i, found = 0;
    ll end;
    if (!net_load()) return 0;
    for (i = 0; i < PORT_COUNT; i++) {
        memset(&p[i], 0, sizeof p[i]);
        p[i].state = PR_DONE;
        net_start(&p[i], PORT_FIRST + i);
    }
    end = tick_ms() + PROBE_MS;
    for (;;) {
        int active = 0;
        ll left;
        for (i = 0; i < PORT_COUNT; i++) {
            Probe *q = &p[i];
            if (q->state == PR_CONNECT && q->ready) {
                if (net_connected(q->fd)) q->state = PR_SEND;
                else probe_finish(q);
            }
            if (q->state == PR_SEND) {
                char req[160];
                int len = snprintf(req, sizeof req, "GET /api/ping HTTP/1.1\r\nHost: 127.0.0.1:%d\r\nConnection: close\r\n\r\n", PORT_FIRST + i);
                if (net_send(q->fd, req, len)) q->state = PR_READ;
                else probe_finish(q);
                q->ready = 0;
            } else if (q->state == PR_READ && q->ready) {
                int got = net_recv(q->fd, q->reply + q->n, (int)sizeof q->reply - 1 - q->n);
                if (got > 0) q->n += got;
                if (got == -1 || got == 0 || q->n >= (int)sizeof q->reply - 1) probe_finish(q);
            }
            if (q->state != PR_DONE) active++;
            else if (!q->seen) { /* this one has just finished: is it the web edition we are looking for? */
                q->seen = 1;
                if (probe_matches(q, path, design, cap)) found = 1;
            }
            q->ready = 0;
            q->reply[q->n] = 0;
        }
        left = end - tick_ms();
        if (found || !active || left <= 0) break;
        net_wait(p, PORT_COUNT, (int)left);
    }
    for (i = 0; i < PORT_COUNT; i++) {
        if (!found && !p[i].seen && probe_matches(&p[i], path, design, cap)) found = 1; /* one that ran out of time */
        probe_finish(&p[i]);
    }
    return found;
}

/* ------------------------------------------------------------------------------------------------------------- *
 * the command line
 * ------------------------------------------------------------------------------------------------------------- */

typedef struct {
    const char *data, *colors;
    int no_color, ascii;
} Options;

static const char USAGE[] = "usage: study_tracker_console [-h] [--data DATA] [--colors {auto,24,256,16,0}] [--no-color] [--ascii]\n";

static const char HELP[] =
    "\nOffline study chronometer for the terminal.\n"
    "\noptions:\n"
    "  -h, --help            show this help message and exit\n"
    "  --data DATA           where to keep your data\n"
    "  --colors {auto,24,256,16,0}\n"
    "                        how many colours your terminal can show (default: detect)\n"
    "  --no-color            no colours, only bold, underline and reverse video\n"
    "  --ascii               draw with plain ASCII characters only\n";

/* Text for the person in the window, in UTF-8 (a Windows console needs it converted). */
static void print_utf8(FILE *to, const char *text) {
#ifdef _WIN32
    HANDLE h = GetStdHandle(to == stderr ? STD_ERROR_HANDLE : STD_OUTPUT_HANDLE);
    DWORD mode;
    if (h != INVALID_HANDLE_VALUE && GetConsoleMode(h, &mode)) {
        int n = MultiByteToWideChar(CP_UTF8, 0, text, -1, NULL, 0);
        wchar_t *w = (wchar_t *)xmalloc(sizeof(wchar_t) * (size_t)(n + 1));
        DWORD wrote;
        MultiByteToWideChar(CP_UTF8, 0, text, -1, w, n);
        WriteConsoleW(h, w, (DWORD)(n > 0 ? n - 1 : 0), &wrote, NULL);
        free(w);
        return;
    }
#endif
    fputs(text, to);
    fflush(to);
}

static void bad_usage(const char *what, const char *a, const char *b) {
    char line[PATHMAX + 200];
    print_utf8(stderr, USAGE);
    snprintf(line, sizeof line, "study_tracker_console: error: %s%s%s\n", what, a, b);
    print_utf8(stderr, line);
    exit(2);
}

/* Which long option does text (without its value) stand for? An abbreviation works when it is unique. */
static const char *long_option(const char *text, size_t len) {
    static const char *const names[] = {"--help", "--data", "--colors", "--no-color", "--ascii"};
    const char *hit = NULL;
    int i, count = 0;
    for (i = 0; i < COUNT(names); i++) {
        size_t n = strlen(names[i]);
        if (len == n && strncmp(text, names[i], len) == 0) return names[i];
        if (len >= 3 && len < n && strncmp(text, names[i], len) == 0) {
            hit = names[i];
            count++;
        }
    }
    if (count > 1) {
        char all[160];
        all[0] = 0;
        for (i = 0; i < COUNT(names); i++)
            if (len < strlen(names[i]) && strncmp(text, names[i], len) == 0) {
                if (all[0]) strcat(all, ", ");
                strcat(all, names[i]);
            }
        {
            char given[64], rest[200];
            snprintf(given, sizeof given, "%.*s", (int)(len < 63 ? len : 63), text);
            snprintf(rest, sizeof rest, " could match %s", all);
            bad_usage("ambiguous option: ", given, rest);
        }
    }
    return count == 1 ? hit : NULL;
}

static void parse_options(int argc, char **argv, Options *o) {
    int i;
    char extra[PATHMAX] = "";
    o->data = NULL;
    o->colors = "auto";
    o->no_color = o->ascii = 0;
    for (i = 1; i < argc; i++) {
        const char *arg = argv[i], *eq, *name, *value = NULL;
        if (strcmp(arg, "-h") == 0) {
            print_utf8(stdout, USAGE);
            print_utf8(stdout, HELP);
            exit(0);
        }
        if (strcmp(arg, "--") == 0) { /* what follows is not an option: there is nothing it could be */
            for (i++; i < argc; i++)
                if (strlen(extra) + strlen(argv[i]) + 2 < sizeof extra) {
                    if (extra[0]) strcat(extra, " ");
                    strcat(extra, argv[i]);
                }
            break;
        }
        if (arg[0] != '-' || arg[1] == 0 || arg[1] != '-') { /* a word, a lone dash, or a short option we do not have */
            if (strlen(extra) + strlen(arg) + 2 < sizeof extra) {
                if (extra[0]) strcat(extra, " ");
                strcat(extra, arg);
            }
            continue;
        }
        eq = strchr(arg, '=');
        name = long_option(arg, eq ? (size_t)(eq - arg) : strlen(arg));
        if (!name) {
            if (strlen(extra) + strlen(arg) + 2 < sizeof extra) {
                if (extra[0]) strcat(extra, " ");
                strcat(extra, arg);
            }
            continue;
        }
        if (strcmp(name, "--help") == 0) {
            print_utf8(stdout, USAGE);
            print_utf8(stdout, HELP);
            exit(0);
        } else if (strcmp(name, "--no-color") == 0 || strcmp(name, "--ascii") == 0) {
            if (eq) bad_usage("argument ", name, ": ignored explicit argument");
            if (name[2] == 'n') o->no_color = 1;
            else o->ascii = 1;
        } else {
            if (eq) {
                value = eq + 1;
            } else if (i + 1 < argc && (argv[i + 1][0] != '-' || argv[i + 1][1] == 0)) {
                value = argv[++i];
            } else {
                bad_usage("argument ", name, ": expected one argument");
            }
            if (strcmp(name, "--data") == 0) {
                o->data = value;
            } else if (strcmp(value, "auto") && strcmp(value, "24") && strcmp(value, "256") && strcmp(value, "16") && strcmp(value, "0")) {
                bad_usage("argument --colors: invalid choice: '", value, "' (choose from 'auto', '24', '256', '16', '0')");
            } else {
                o->colors = value;
            }
        }
    }
    if (extra[0]) bad_usage("unrecognized arguments: ", extra, "");
}

#if defined(_WIN32) || defined(STUDY_LOG_TEST)
/* Split a Windows command line into arguments (spaces separate them, double quotes group, a backslash before a quote
 * is a literal quote). Written out so the program needs no library for it. */
static char **split_command_line(Arena *a, const char *s, int *argc) {
    char **argv = (char **)aalloc(a, sizeof(char *) * (strlen(s) / 2 + 2));
    int n = 0;
    for (;;) {
        char *o;
        int quoted = 0;
        while (*s == ' ' || *s == '\t') s++;
        if (!*s) break;
        o = (char *)aalloc(a, strlen(s) + 1);
        argv[n++] = o;
        for (;;) {
            int slashes = 0;
            while (*s == '\\') {
                slashes++;
                s++;
            }
            if (*s == '"') {
                while (slashes >= 2) {
                    *o++ = '\\';
                    slashes -= 2;
                }
                if (slashes) {
                    *o++ = '"';
                } else if (quoted && s[1] == '"') {
                    *o++ = '"';
                    s++;
                } else {
                    quoted = !quoted;
                }
                s++;
                continue;
            }
            while (slashes-- > 0) *o++ = '\\';
            if (!*s || (!quoted && (*s == ' ' || *s == '\t'))) break;
            *o++ = *s++;
        }
        *o = 0;
    }
    *argc = n;
    argv[n] = NULL;
    return argv;
}
#endif

/* Is the text in this window going to be shown right? Windows consoles always take Unicode; elsewhere the locale says. */
static int utf8_wanted(void) {
#ifdef _WIN32
    return 1;
#else
    const char *v = getenv("LC_ALL");
    char low[64];
    size_t i;
    if (!v || !*v) v = getenv("LC_CTYPE");
    if (!v || !*v) v = getenv("LANG");
    if (!v || !*v || strcmp(v, "C") == 0 || strcmp(v, "POSIX") == 0) return 1; /* like Python 3.7 and newer: assume UTF-8 */
    for (i = 0; v[i] && i < sizeof low - 1; i++) low[i] = (char)((v[i] >= 'A' && v[i] <= 'Z') ? v[i] + 32 : v[i]);
    low[i] = 0;
    return strstr(low, "utf-8") != NULL || strstr(low, "utf8") != NULL;
#endif
}

static void stop_with(const char *message) {
    print_utf8(stdout, message);
    print_utf8(stdout, "\n");
#ifdef _WIN32
    {
        DWORD who[2]; /* only this program in the window: it was opened by a double click, and would vanish unread */
        if (_isatty(_fileno(stdin)) && GetConsoleProcessList(who, 2) == 1) {
            char line[16];
            print_utf8(stdout, "Press Enter to close this window.");
            if (fgets(line, sizeof line, stdin)) line[0] = 0;
        }
    }
#endif
    exit(1);
}

/* ------------------------------------------------------------------------------------------------------------- *
 * the tests drive the program without a terminal: build with -DSTUDY_LOG_TEST and run with STUDY_LOG_TEST=1.
 * Each line on the standard input is a command (now, size, depth, ascii, key, text, tick, frame); every command is
 * answered with a line "OK <quit>", and a frame also sends what would have been written to the terminal.
 * ------------------------------------------------------------------------------------------------------------- */

#ifdef STUDY_LOG_TEST
static const struct {
    const char *name;
    u32 key;
} KEY_NAMES[] = {{"enter", K_ENTER}, {"tab", K_TAB}, {"btab", K_BTAB}, {"bs", K_BS}, {"esc", K_ESC}, {"up", K_UP},
                 {"down", K_DOWN}, {"left", K_LEFT}, {"right", K_RIGHT}, {"home", K_HOME}, {"end", K_END},
                 {"pgup", K_PGUP}, {"pgdn", K_PGDN}, {"ins", K_INS}, {"del", K_DEL}, {"f1", K_F1}, {"f2", K_F2},
                 {"f3", K_F3}, {"f4", K_F4}, {"f5", K_F5}, {"ctrl-a", K_CTRL_A}, {"ctrl-c", K_CTRL_C},
                 {"ctrl-d", K_CTRL_D}, {"ctrl-e", K_CTRL_E}, {"ctrl-k", K_CTRL_K}, {"ctrl-l", K_CTRL_L},
                 {"ctrl-s", K_CTRL_S}, {"ctrl-u", K_CTRL_U}, {"ctrl-w", K_CTRL_W}, {"space", ' '}};

static int hex_digit(char c) { return c >= '0' && c <= '9' ? c - '0' : c >= 'a' && c <= 'f' ? c - 'a' + 10 : c >= 'A' && c <= 'F' ? c - 'A' + 10 : -1; }

/* the name of a key, or the character itself */
static void key_label(u32 k, char *out) {
    int i;
    for (i = 0; i < COUNT(KEY_NAMES); i++)
        if (KEY_NAMES[i].key == k) {
            strcpy(out, KEY_NAMES[i].name);
            return;
        }
    if (k == 0) strcpy(out, "nul"); /* a zero byte cannot be written into a C string */
    else out[u8put(out, k)] = 0;
}

static int test_key(const char *name, u32 *out) {
    int i;
    for (i = 0; i < COUNT(KEY_NAMES); i++)
        if (strcmp(name, KEY_NAMES[i].name) == 0) {
            *out = KEY_NAMES[i].key;
            return 1;
        }
    {
        const char *p = name;
        u32 cp = u8next(&p);
        if (*name && !*p) {
            *out = cp;
            return 1;
        }
    }
    return 0;
}

static void test_frame(App *app) {
    app_draw(app);
    app->out.n = 0;
    screen_draw(&app->term, &app->screen, &app->out);
    printf("TITLE %s\n", window_title(app));
    printf("FRAME %lu\n", (unsigned long)app->out.n);
    if (app->out.n) fwrite(app->out.p, 1, app->out.n, stdout);
    printf("\n");
}

static void test_run(App *app) {
    char line[8192];
#ifdef _WIN32
    _setmode(_fileno(stdin), _O_BINARY); /* no translation of line ends: a frame is sent as exact bytes */
    _setmode(_fileno(stdout), _O_BINARY);
#endif
    while (fgets(line, sizeof line, stdin)) {
        char *arg;
        line[strcspn(line, "\r\n")] = 0;
        arg = strchr(line, ' ');
        if (arg) *arg++ = 0;
        else arg = line + strlen(line);
        if (strcmp(line, "now") == 0) {
            test_now = strtod(arg, NULL);
        } else if (strcmp(line, "size") == 0) {
            int w = 80, h = 24;
            if (sscanf(arg, "%d %d", &w, &h) == 2) {
                app->w = w;
                app->h = h;
                screen_forget(&app->term);
            }
        } else if (strcmp(line, "depth") == 0) {
            app->depth = app->term.depth = atoi(arg);
            app->theme = app->depth == 16 ? theme16() : THEME;
            screen_forget(&app->term);
        } else if (strcmp(line, "ascii") == 0) {
            app->ascii = app->term.ascii = atoi(arg);
            screen_forget(&app->term);
        } else if (strcmp(line, "key") == 0) {
            u32 k;
            if (test_key(arg, &k)) app_on_key(app, k);
            else printf("BAD KEY %s\n", arg);
        } else if (strcmp(line, "text") == 0) {
            const char *p = arg;
            while (*p) app_on_key(app, u8next(&p));
        } else if (strcmp(line, "tick") == 0) {
            check_disk(app);
        } else if (strcmp(line, "frame") == 0) {
            test_frame(app);
        } else if (strcmp(line, "lexical") == 0) { /* a typed path, tidied like pathlib does */
            char tidy[PATHMAX];
            path_lexical(arg, tidy, sizeof tidy);
            printf("LEX %s\n", tidy);
        } else if (strcmp(line, "bytes") == 0) { /* raw terminal bytes as hex, then 1 when nothing more is coming */
            unsigned char raw[1024];
            u32 found[1024];
            int n = 0, flush = 0, count, i;
            const char *h = arg;
            while (hex_digit(h[0]) >= 0 && hex_digit(h[1]) >= 0 && n < (int)sizeof raw) {
                raw[n++] = (unsigned char)(hex_digit(h[0]) * 16 + hex_digit(h[1]));
                h += 2;
            }
            flush = atoi(h);
            count = parse_keys(raw, &n, flush, found, (int)COUNT(found));
            printf("KEYS");
            for (i = 0; i < count; i++) {
                char label[16];
                key_label(found[i], label);
                printf(" %s", label);
            }
            printf("\nREST ");
            for (i = 0; i < n; i++) printf("%02x", raw[i]);
            printf("\n");
        } else if (strcmp(line, "winkey") == 0) { /* a Windows key press (character, virtual key, shift state) and the key it must give */
            unsigned ch = 0, vk = 0, st = 0;
            char want[32] = "";
            u32 code = 0;
            sscanf(arg, "%u %u %u %31s", &ch, &vk, &st, want);
            printf("WINKEY %d\n", test_key(want, &code) && win_key(ch, vk, st) == code);
        } else if (strcmp(line, "split") == 0) { /* a Windows command line, split into its arguments */
            Arena pieces = {0};
            int n, i;
            char **v = split_command_line(&pieces, arg, &n);
            printf("ARGS %d\n", n);
            for (i = 0; i < n; i++) printf("ARG %s\n", v[i]);
            afree(&pieces);
        }
        printf("OK %d %d %d\n", app->quit, app->tab, app->modal ? app->modal->type : 0);
        fflush(stdout);
        if (app->quit) break;
    }
}
#endif

/* ------------------------------------------------------------------------------------------------------------- *
 * main
 * ------------------------------------------------------------------------------------------------------------- */

int main(int argc, char **argv) {
    Arena boot = {0};
    Options opt;
    char path[PATHMAX], design[64], err[PATHMAX + 300];
    App *app = &APP;
    int depth, w, h;
#ifdef _WIN32
    {
        wchar_t *command = GetCommandLineW();
        char *text = (char *)aalloc(&boot, (size_t)wcslen(command) * 4 + 4);
        from_wide(command, text, (int)wcslen(command) * 4 + 4);
        argv = split_command_line(&boot, text, &argc);
    }
#else
    signal(SIGPIPE, SIG_IGN);
#endif
    parse_options(argc, argv, &opt);
    if (opt.data) {
        path_resolve(opt.data, path, sizeof path);
    } else {
        char dir[PATHMAX];
        exe_dir(argc > 0 ? argv[0] : NULL, dir, sizeof dir);
        path_join(dir, "study_data.json", path, sizeof path);
    }
#ifdef STUDY_LOG_TEST
    {
        const char *t = getenv("STUDY_LOG_TEST"), *n = getenv("STUDY_LOG_NOW");
        if (n && *n) test_now = strtod(n, NULL);
        if (t && *t) {
            if (!app_init(app, path, 24, 0, 120, 34, err, sizeof err)) {
                fprintf(stderr, "%s\n", err);
                return 1;
            }
            test_run(app);
            return 0;
        }
    }
#endif
    if (web_edition_running(path, design, sizeof design)) {
        design[0] = (char)(design[0] >= 'a' && design[0] <= 'z' ? design[0] - 32 : design[0]);
        for (w = 1; design[w]; w++) design[w] = (char)(design[w] >= 'A' && design[w] <= 'Z' ? design[w] + 32 : design[w]);
        stop_with(afmt(&boot, "The %s edition of Study Tracker is already running on this data. Close its window "
                              "(or press Ctrl+C in it), then start this one again.", design));
    }
    depth = opt.no_color ? 0 : detect_depth(opt.colors);
    if (!app_init(app, path, depth, opt.ascii || !utf8_wanted(), 80, 24, err, sizeof err))
        stop_with(afmt(&boot, "Could not read your data: %s. Nothing has been overwritten.", err));
    if (!term_open(err, sizeof err)) stop_with(err);
    term_size(&w, &h);
    app->w = w;
    app->h = h;
    app_run(app);
    term_restore();
    if (g_signal == SIGTERM || g_signal == SIGHUP) return 0; /* told to stop: leave quietly, like the Python edition */
    if (app->model.timer.on) {
        char clock[32];
        clock_text(app_elapsed(app), clock);
        print_utf8(stdout, afmt(&boot, "The chronometer is still %s (%s). It keeps its time while this window is closed; "
                                       "start Study Tracker again to continue.\n",
                                app->model.timer.started ? "running" : "paused", clock));
    } else {
        print_utf8(stdout, afmt(&boot, "Your data is saved in %s\n", path));
    }
    afree(&boot);
    return 0;
}
