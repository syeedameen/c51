/* timer 0 interrupt runs while main keeps computing: checks that the
   interrupt routine saves and restores every register it touches */
#ifdef __C51__
#include <reg51.h>
volatile unsigned ticks;
int isr_work;
void timer0(void) interrupt 1 {
    int k;
    TH0 = 0xD8; TL0 = 0xF0;          /* 10000 cycles */
    ticks++;
    for (k = 0; k < 3; k++) isr_work = isr_work * 3 % 1000 + k;
}
void start(void) { TMOD = 0x01; TH0 = 0xD8; TL0 = 0xF0; ET0 = 1; EA = 1; TR0 = 1; }
void stop(void) { TR0 = 0; EA = 0; }
int busy(void) { return ticks < 250; }
#else
unsigned ticks;
int busy(void) { static int n; return ++n < 4000; }
void start(void) {} void stop(void) {}
#endif
int collatz(unsigned n) { int s = 0; while (n != 1) { n = (n % 2) ? 3 * n + 1 : n / 2; s++; } return s; }
int main(void) {
    unsigned i, r, ref = 0, rounds = 0, ok = 1;
    start();
    while (busy()) {
        r = 0;
        for (i = 1; i < 30; i++) r += collatz(i) * (i & 3) - (int)i / 3;
        if (rounds == 0) ref = r;
        else if (r != ref) ok = 0;
        rounds++;
    }
    stop();
    out(ref); out(ok); out(rounds > 2);
    outc('\n');
    return 0;
}
