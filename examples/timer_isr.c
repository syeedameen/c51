/* timer_isr.c - timer 0 interrupt every 10 ms drives a seconds counter;
   main shows the count on P2 and toggles P1.0 each second */
#include <reg51.h>

sbit LED = P1^0;

volatile unsigned char ticks;      /* 10 ms ticks */
volatile unsigned char seconds;

void timer0_isr(void) interrupt 1
{
    TH0 = 0xDC;                     /* reload for 10 ms: 65536 - 9216 = 0xDC00 */
    TL0 = 0x00;
    if (++ticks == 100) {
        ticks = 0;
        seconds++;
    }
}

void main(void)
{
    unsigned char last = 0;
    TMOD = 0x01;                    /* timer 0, mode 1 (16-bit) */
    TH0 = 0xDC;
    TL0 = 0x00;
    ET0 = 1;                        /* enable timer 0 interrupt */
    EA = 1;                         /* global interrupt enable */
    TR0 = 1;                        /* start timer 0 */
    while (1) {
        if (seconds != last) {
            last = seconds;
            P2 = seconds;
            LED = !LED;
        }
    }
}
