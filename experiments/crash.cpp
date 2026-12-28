// Exhaustive crash experiment. See docs/experiment.md.
// For every clock t: the first host dies at t, a backup takes over and finishes the job.
// For every clock t: the transaction is cut off at t by the stop pin, then a backup recovers.
// The chip is driven only through its pins. The device and the pin monitor share no code with it.
#include "Vtt_um_volnlabs_axiomio.h"
#include "verilated.h"
#include <cstdint>
#include <cstdio>
#include <cstdlib>
#include <cstring>
#include <fstream>
#include <map>
#include <string>
#include <vector>
#include <sys/wait.h>
#include <unistd.h>
using std::vector; typedef uint8_t u8; typedef uint16_t u16; typedef uint32_t u32;
static Vtt_um_volnlabs_axiomio *d; static long now = 0, die_at = -1, cut_at = -1; static bool dead = false;
struct Crash {};
static int proto; static u8 wires = 0xFF; static int devdrv = 0xFF;   // device pulls low where 0
// ---- device: counts completed effects -------------------------------------------------
struct Dev { int effects = 0; int ps = 0, pc = 1, n = 0, sh = 0, ph = 0, ptr = 0, pd = 1; vector<u8> got; int frames = 0; u8 reg0 = 0xE7; int tx = 0; int ucnt = 0, ust = 0, ush = 0; } dev;
static void device(u8 w) {
  if (proto == 0) {                               // SPI: a frame of exactly two bytes takes effect when CS rises
    int s = w & 1, c = w >> 3 & 1;
    if (dev.pc && !c) dev.n = 0;
    if (!c && s && !dev.ps) dev.n++;
    if (c && !dev.pc) { dev.frames++; if (dev.n == 16) dev.effects++; }
    dev.ps = s; dev.pc = c;
  } else if (proto == 1 || proto == 3) {          // I2C register device at 0x50; write takes effect at the data acknowledge
    int c = w & 1, a = w >> 1 & 1;
    if (c && dev.ps && dev.pd && !a) { dev.ph = 1; dev.n = 0; dev.sh = 0; devdrv = 0xFF; }
    else if (c && dev.ps && !dev.pd && a) { dev.ph = 0; devdrv = 0xFF; }
    else if (c && !dev.ps && dev.ph) { if (dev.n < 8 && dev.ph != 4) dev.sh = dev.sh << 1 | a; if (dev.n == 8 && dev.ph == 4 && a) dev.ph = 5; dev.n++; }
    else if (!c && dev.ps && dev.ph) {
      devdrv = 0xFF;
      if (dev.n == 8 && dev.ph < 4) { if (dev.ph == 1 && (dev.sh >> 1 & 0x7F) != 0x50) dev.ph = 0; else devdrv = 0xFD; }
      else if (dev.n == 9) { dev.n = 0;
        if (dev.ph == 1) dev.ph = (dev.sh & 1) ? 4 : 2; else if (dev.ph == 2) { dev.ptr = dev.sh & 255; dev.ph = 3; } else if (dev.ph == 3) dev.effects++;
        if (dev.ph == 4) { dev.tx = dev.reg0; dev.reg0 = 0; dev.effects++; }
        dev.sh = 0; }
      if (dev.ph == 4 && dev.n < 8 && !(dev.tx >> (7 - dev.n) & 1)) devdrv = 0xFD;
    }
    dev.ps = c; dev.pd = a;
  } else {                                        // UART receiver, 40 clocks per bit
    int a = w & 1;
    if (!dev.ust) { if (dev.ps && !a) { dev.ust = 1; dev.ucnt = 60; dev.n = 0; dev.ush = 0; } }
    else if (--dev.ucnt == 0) { if (dev.n < 8) { dev.ush |= a << dev.n; dev.n++; dev.ucnt = 40; } else { if (a) dev.effects++; dev.ust = 0; } }
    dev.ps = a;
  }
}
// ---- independent monitor of the package pins -------------------------------------------
static int mon = 0, lastmon = 0; static u32 mprev = 0; static bool mrun = false; static int own;
static void clk() {
  if (die_at >= 0 && now == die_at && !dead) { dead = true; throw Crash(); }
  d->clk = 0; d->eval();
  bool cut = cut_at >= 0 && now >= cut_at && now < cut_at + 4;
  d->ui_in = (d->ui_in & ~8) | (cut ? 8 : 0);
  d->clk = 1; d->eval(); now++;
  u8 oe = d->uio_oe, o = d->uio_out & oe; wires = (o | (0xFF & ~oe)) & (devdrv | oe & 0); d->uio_in = wires; device(wires);
  u32 cur = (o & own) << 8 | (oe & own); bool run = d->uo_out >> 2 & 1;
  if (run && !mrun) mon = 0;                      // the running flag is used only to delimit transactions
  if (run && cur != mprev) mon++;
  if (!run && mrun) lastmon = mon;
  mrun = run; mprev = cur;
}
static void clks(int n) { while (n--) clk(); }
// ---- host ------------------------------------------------------------------------------
static u16 crc(const u8 *b, int n) { u16 c = 0xFFFF; for (int i = 0; i < n; i++) for (int k = 7; k >= 0; k--) c = (c << 1) ^ (((c >> 15) ^ (b[i] >> k & 1)) ? 0x1021 : 0); return c; }
static void bit(int i, int v) { d->ui_in = (d->ui_in & ~(1 << i)) | v << i; }
static void xfer(const u8 *o, u8 *r) {
  bit(2, 0); clks(8);
  for (int k = 0; k < 80; k++) { bit(1, o[k / 8] >> (7 - k % 8) & 1); clks(4); r[k / 8] = r[k / 8] << 1 | (d->uo_out & 1); bit(0, 1); clks(4); bit(0, 0); }
  clks(4); bit(2, 1); clks(10);
}
enum { NOP, READ, TAKE, LDB, LDW, COM, TXW, SUB, ACK, REV };
struct Host { u16 owner, ep = 0;
  int cmd(int op, int a, u32 v, u32 *rd = 0) { return cmde(op, a, v, ep, rd); }
  int cmde(int op, int a, u32 v, u16 e, u32 *rd) {
    u8 f[10] = {(u8)op, (u8)(e >> 8), (u8)e, (u8)a, (u8)(v >> 24), (u8)(v >> 16), (u8)(v >> 8), (u8)v}, r[10]; u16 c = crc(f, 8); f[8] = c >> 8; f[9] = c;
    u8 n[10] = {0}; c = crc(n, 8); n[8] = c >> 8; n[9] = c;
    for (int t = 0; t < 5; t++) { xfer(f, r); xfer(n, r); if (crc(r, 10) || (r[0] & 15) == 1 || r[0] >> 4 != op || r[3] != a) continue;
      if (rd) *rd = r[4] << 24 | r[5] << 16 | r[6] << 8 | r[7]; return r[0] & 15; }
    fprintf(stderr, "link failed\n"); _exit(9); }
  u32 rd(int a) { u32 v; cmd(READ, a, 0, &v); return v; }
  void take() { u32 v = rd(1); cmde(TAKE, 0, owner, v & 0xFFFF, 0); u32 w = rd(1); if (w >> 16 != owner) _exit(8); ep = w; }
  void load(const vector<u16> &w) { cmd(LDB, 0, 0); for (size_t i = 0; i < w.size(); i++) if (cmd(LDW, i, w[i])) _exit(7); u8 b[256]; for (size_t i = 0; i < w.size(); i++) { b[2 * i] = w[i] >> 8; b[2 * i + 1] = w[i]; } if (cmd(COM, 0, crc(b, 2 * w.size()))) _exit(6); }
  int submit(const vector<u8> &p, int seq) { for (size_t o = 0; o < p.size(); o += 4) { u32 v = 0; for (int k = 0; k < 4 && o + k < p.size(); k++) v |= p[o + k] << 8 * k; cmd(TXW, o / 4, v); } return cmd(SUB, 0, p.size() << 16 | seq); }
  void idle() { while (rd(2) >> 31) ; }
  // state, changes, data of the receipt with this number; -1 if none
  int find(int seq, int *chg, u32 *dat, int *slot) { u32 s = rd(2); for (int i = 0; i < 4; i++) if ((s >> (16 + 3 * i) & 7) > 1) { u32 h = rd(0x40 | i << 2); if ((h & 0xFFFF) == (u32)seq) { *chg = rd(0x41 | i << 2) & 0xFFFF; *dat = rd(0x43 | i << 2); *slot = i; return h >> 29; } } return -1; }
};
static vector<u16> load(const char *f) { std::ifstream i(f); vector<u16> w; std::string s; while (i >> s) w.push_back(strtoul(s.c_str(), 0, 16)); return w; }
static vector<u8> job; static vector<u16> image, clearbus;
struct Out { int st, chg, mon, effR, effBlind, effGive, zombie, dataok, adv; };
// what each recovery policy ends up with, starting from the state after the interruption
static int after(Host &b, int seq, bool send) { b.idle(); if (send) { b.submit(job, seq); b.idle(); } clks(60); return dev.effects; }
template <class F> static Out child(F f) { int p[2]; if (pipe(p)) _exit(5); fflush(stdout); pid_t c = fork(); if (!c) { Out o = f(); if (write(p[1], &o, sizeof o) != sizeof o) _exit(4); _exit(0); } close(p[1]); Out o; memset(&o, 0xEE, sizeof o); if (read(p[0], &o, sizeof o) != sizeof o) o.st = -99; close(p[0]); int s; waitpid(c, &s, 0); return o; }
static Out recover(bool hostdied) {
  Out o; memset(&o, 0, sizeof o); Host b{0xB}; b.take(); b.idle(); clks(60);
  int seq = 1, last = b.rd(2) & 0xFFFF, slot = 0; u32 dat = 0; o.mon = lastmon;
  o.st = last >= seq ? b.find(seq, &o.chg, &dat, &slot) : 0;
  int e0 = dev.effects;
  // Policy 1: resend blindly. Policy 2: assume it happened. Neither looks at the receipt.
  Out x = child([&] { Out q; memset(&q, 0, sizeof q); q.effR = after(b, last + 1, true); return q; }); o.effBlind = x.effR; o.effGive = e0;
  if (o.st == 4 && (proto == 1 || proto == 3)) {     // the receipt says the bus may be mid-transfer: free it BEFORE checking the device, since freeing it can complete a write
    b.load(clearbus); b.submit({}, last + 1); b.idle(); last++; b.load(image); e0 = dev.effects; }
  // Policy 3: follow the receipt; when it says "uncertain", look at the device.
  bool send = last < seq || o.st == 0 || o.st == 3 || (o.st == 4 && e0 == 0 && proto != 3);
  if (proto == 3 && o.st == 4) o.adv = 2;
  o.dataok = proto != 3 || o.st != 2 || (dat & 0xFF) == 0xE7;
  o.effR = after(b, last + 1, send); if (o.adv != 2) o.adv = send;
  if (hostdied) {                                  // the dead host wakes up and finishes its sentence
    Host z{0xA}; z.ep = b.ep - 1; int e = dev.effects; int s1 = z.submit(job, (b.rd(2) & 0xFFFF) + 1), s2 = z.cmd(LDB, 0, 0); clks(3000); o.zombie = (s1 == 2 && s2 == 2 && dev.effects == e);
  } else o.zombie = 1;
  return o;
}
int main(int c, char **v) {
  proto = atoi(v[1]); auto img = load(v[2]); image = img; clearbus = load("build/4.hex"); int mode = atoi(v[3]), step = c > 4 ? atoi(v[4]) : 1, phase = c > 5 ? atoi(v[5]) : 0;
  job = proto == 0 ? vector<u8>{0xA5, 0x5A} : proto == 1 ? vector<u8>{0xA0, 5, 0x77} : proto == 3 ? vector<u8>{0xA0, 0, 0xA1} : vector<u8>{0x33};
  own = img[2] >> 8; d = new Vtt_um_volnlabs_axiomio; d->ena = 1; d->ui_in = 4; d->uio_in = 0xFF; d->rst_n = 0; clks(8); d->rst_n = 1; clks(8);
  Host a{0xA}; a.take(); a.load(img); clks(20); dev = Dev(); if (proto == 1 || proto == 3) dev.ps = 1; if (proto == 2) dev.ps = 1;
  long t0 = now;
  auto script = [&] { a.submit(job, 1); a.idle(); int ch, sl; u32 dt; int s = a.find(1, &ch, &dt, &sl); (void)s; };
  // dry run in a child to learn the length and the transaction window
  Out w = child([&] { Out o; memset(&o, 0, sizeof o); long s = 0; a.submit(job, 1); s = now; (void)s; a.idle(); int ch, sl; u32 dt; a.find(1, &ch, &dt, &sl); o.st = now - t0; o.effR = dev.effects; o.chg = ch; return o; });
  long len = w.st; if (w.effR != 1) { printf("clean run gave %d effects\n", w.effR); return 1; }
  std::map<std::string, long> k; long n = 0, bad = 0;
  for (long t = phase; t < len; t += step) {
    Out o = child([&] {
      if (mode == 0) { die_at = t0 + t; try { script(); } catch (Crash &) {} die_at = -1; d->ui_in = 4; clks(12); return recover(true); }
      cut_at = t0 + t; a.submit(job, 1); while (now < cut_at + 8) clk(); return recover(false); });
    n++;
    static const char *sn[] = {"never started", "?", "done", "not executed", "uncertain"};
    std::string s = o.st >= 0 && o.st < 5 ? sn[o.st] : "missing"; k["receipt: " + s]++;
    bool ok = o.st != -1 && o.st != -99 && o.st != 1;
    if (o.st >= 2) ok = ok && o.chg == o.mon && (o.st != 3 || o.mon == 0) && (o.st != 4 || o.mon > 0);  // truth
    ok = ok && o.zombie && o.dataok;
    if (proto != 3 || o.st != 4) ok = ok && o.effR == 1;       // exactly one effect in the end
    if (!ok) { bad++; if (bad < 6) printf("BAD t=%ld st=%d chg=%d mon=%d eff=%d zombie=%d data=%d\n", t, o.st, o.chg, o.mon, o.effR, o.zombie, o.dataok); }
    k["blind resend: " + std::string(o.effBlind == 1 ? "right" : o.effBlind > 1 ? "duplicated" : "lost")]++;
    k["never resend: " + std::string(o.effGive == 1 ? "right" : o.effGive > 1 ? "duplicated" : "lost")]++;
    k["follow receipt: " + std::string(o.adv == 2 ? "flagged for a person" : o.effR == 1 ? "right" : o.effR > 1 ? "duplicated" : "lost")]++;
  }
  printf("points %ld  wrong %ld\n", n, bad); for (auto &x : k) printf("  %-36s %ld\n", x.first.c_str(), x.second);
  return bad != 0;
}
