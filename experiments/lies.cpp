// Runs broken programs and reports what the receipt said and what the device really got.
// One line per run: program payload state code marked late changes received right
// "right" comes from the device model, which decodes the wires. See docs/lies.md.
#include "Vtt_um_volnlabs_axiomio.h"
#include "verilated.h"
#include <cstdint>
#include <cstdio>
#include <cstdlib>
#include <fstream>
#include <sstream>
#include <string>
#include <vector>
#include <sys/wait.h>
#include <unistd.h>
using std::vector; typedef uint8_t u8; typedef uint16_t u16; typedef uint32_t u32;
static Vtt_um_volnlabs_axiomio *d; static int proto, DIV = 40; static u8 pull = 0xFF;
struct Dev { int ps = 1, pd = 1, pc = 1, n = 0, sh = 0, ph = 0, ptr = 0, cnt = 0, stops = 0, junk = 0, reads = 0, tx = 0; vector<u8> cur; vector<vector<u8>> frames; } v;
static const u8 REG[2] = {0xE7, 0x3C};
static void device(u8 w) {
  if (proto == 0) {                               // SPI: bytes of each chip-select frame; a ragged frame is junk
    int s = w & 1, m = w >> 1 & 1, c = w >> 3 & 1;
    if (v.pc && !c) { v.n = 0; v.cur.clear(); }
    if (!c && s && !v.ps) { v.sh = v.sh << 1 | m; if (++v.n % 8 == 0) v.cur.push_back(v.sh); }
    if (c && !v.pc) { if (v.n % 8) v.junk++; v.frames.push_back(v.cur); }
    v.ps = s; v.pc = c;
  } else if (proto == 2) {                        // UART, DIV clocks per bit, all bytes in one list
    int a = w & 1; if (v.frames.empty()) v.frames.push_back({});
    if (!v.ph) { if (v.ps && !a) { v.ph = 1; v.cnt = DIV * 3 / 2; v.n = 0; v.sh = 0; } }
    else if (--v.cnt == 0) { if (v.n < 8) { v.sh |= a << v.n++; v.cnt = DIV; } else { if (a) v.frames[0].push_back(v.sh); else v.junk++; v.ph = 0; } }
    v.ps = a;
  } else {                                        // I2C device at 0x50: written bytes, or reads of REG
    int c = w & 1, a = w >> 1 & 1;
    if (c && v.ps && v.pd && !a) { if (v.ph && v.n > 1) v.junk++; v.ph = 1; v.n = 0; v.sh = 0; pull = 0xFF; if (v.frames.empty()) v.frames.push_back({}); }
    else if (c && v.ps && !v.pd && a) { if (v.ph && v.n > 1) v.junk++; v.ph = 0; v.stops++; pull = 0xFF; }
    else if (c && !v.ps && v.ph) { if (v.n < 8 && v.ph != 4) v.sh = v.sh << 1 | a; if (v.n == 8 && v.ph == 4 && a) v.ph = 5; v.n++; }
    else if (!c && v.ps && v.ph) { pull = 0xFF;
      if (v.n == 8 && v.ph < 4) { if (v.ph == 1 && (v.sh >> 1 & 0x7F) != 0x50) v.ph = 0; else pull = 0xFD; }
      else if (v.n == 9) { v.n = 0;
        if (v.ph < 4) v.frames[0].push_back(v.sh);
        if (v.ph == 1) v.ph = (v.sh & 1) ? 4 : 2; else if (v.ph == 2) { v.ptr = v.sh & 255; v.ph = 3; }
        if (v.ph == 4) v.tx = REG[v.reads++ & 1];
        v.sh = 0; }
      if (v.ph == 4 && v.n < 8 && !(v.tx >> (7 - v.n) & 1)) pull = 0xFD; }
    v.ps = c; v.pd = a;
  }
}
static void clk() { d->clk = 0; d->eval(); d->clk = 1; d->eval(); u8 oe = d->uio_oe, w = ((d->uio_out & oe) | (0xFF & ~oe)) & pull; d->uio_in = w; device(w); }
static void clks(int n) { while (n--) clk(); }
static u16 crc(const u8 *b, int n) { u16 c = 0xFFFF; for (int i = 0; i < n; i++) for (int k = 7; k >= 0; k--) c = (c << 1) ^ (((c >> 15) ^ (b[i] >> k & 1)) ? 0x1021 : 0); return c; }
static void bit(int i, int x) { d->ui_in = (d->ui_in & ~(1 << i)) | x << i; }
static void xfer(const u8 *o, u8 *r) { bit(2, 0); clks(8); for (int k = 0; k < 80; k++) { bit(1, o[k / 8] >> (7 - k % 8) & 1); clks(4); r[k / 8] = r[k / 8] << 1 | (d->uo_out & 1); bit(0, 1); clks(4); bit(0, 0); } clks(4); bit(2, 1); clks(10); }
enum { NOP, READ, TAKE, LDB, LDW, COM, TXW, SUB }; static u16 ep = 0;
static int cmd(int op, int a, u32 x, u32 *rd = 0) {
  u8 f[10] = {(u8)op, (u8)(ep >> 8), (u8)ep, (u8)a, (u8)(x >> 24), (u8)(x >> 16), (u8)(x >> 8), (u8)x}, r[10] = {0}, n[10] = {0}; u16 c = crc(f, 8); f[8] = c >> 8; f[9] = c; c = crc(n, 8); n[8] = c >> 8; n[9] = c;
  xfer(f, r); xfer(n, r); if (crc(r, 10) || r[0] >> 4 != op) { fprintf(stderr, "link\n"); _exit(9); }
  if (rd) *rd = r[4] << 24 | r[5] << 16 | r[6] << 8 | r[7]; return r[0] & 15; }
static u32 rd(int a) { u32 x; cmd(READ, a, 0, &x); return x; }
static vector<u8> hex(const std::string &s) { vector<u8> o; for (size_t i = 0; i + 1 < s.size(); i += 2) o.push_back(strtoul(s.substr(i, 2).c_str(), 0, 16)); return o; }
int main(int c, char **a) {                       // proto, program file (one hex image per line), payloads...
  proto = atoi(a[1]); if (getenv("UART_DIV")) DIV = atoi(getenv("UART_DIV")); vector<vector<u8>> pay; for (int i = 3; i < c; i++) pay.push_back(hex(a[i]));
  d = new Vtt_um_volnlabs_axiomio; d->ena = 1; d->ui_in = 4; d->uio_in = 0xFF; d->rst_n = 0; clks(8); d->rst_n = 1; clks(8); cmd(TAKE, 0, 0xA); ep = 1;
  std::ifstream in(a[2]); std::string line; int id = 0; setvbuf(stdout, 0, _IOLBF, 0);
  for (; std::getline(in, line); id++) { pid_t q = fork(); if (q) { int s; waitpid(q, &s, 0); if (s) { printf("%d FAILED\n", id); return 1; } continue; }
    vector<u8> b = hex(line); cmd(LDB, 0, 0); for (size_t i = 0; i < b.size() / 2; i++) if (cmd(LDW, i, b[2 * i] << 8 | b[2 * i + 1])) _exit(7);
    if (cmd(COM, 0, crc(b.data(), b.size()))) _exit(6);
    for (size_t k = 0; k < pay.size(); k++) { fflush(stdout); pid_t z = fork(); if (z) { int s; waitpid(z, &s, 0); if (s) _exit(5); continue; }
      auto &p = pay[k]; clks(100); v = Dev(); pull = 0xFF; if (proto == 0) v.ps = 0;
      for (size_t o = 0; o < p.size(); o += 4) { u32 x = 0; for (int j = 0; j < 4 && o + j < p.size(); j++) x |= p[o + j] << 8 * j; cmd(TXW, o / 4, x); }
      if (cmd(SUB, 0, p.size() << 16 | 1)) _exit(4);
      while (rd(2) >> 31); clks(500);
      u32 h = rd(0x40), l = rd(0x41), dat = rd(0x43); int st = h >> 29; vector<vector<u8>> want{p};
      bool right = v.frames == want && !v.junk;
      if (proto == 1) right = right && v.stops == 1 && v.reads == 0;
      if (proto == 3) right = right && v.stops == 1 && v.reads == 2 && (dat & 0xFFFF) == (u32)(REG[0] << 8 | REG[1]);
      printf("%d %zu %d %d %d %d %d %d %d\n", id, k, st, h >> 23 & 15, h >> 28 & 1, h >> 27 & 1, l & 0xFFFF, h >> 19 & 15, right); fflush(stdout); _exit(0); }
    _exit(0); }
}
