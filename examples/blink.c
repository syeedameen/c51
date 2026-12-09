/* blink.c - blink an LED on P1.0, about twice a second at 11.0592 MHz */
#include <reg51.h>

sbit LED = P1^0;

void delay_ms(unsigned int ms)
{
    unsigned char i;
    while (ms--)
        for (i = 0; i < 16; i++)    /* inner loop: about 1 ms */
            ;
}

void main(void)
{
    while (1) {
        LED = 0;            /* LED on (active low) */
        delay_ms(250);
        LED = 1;            /* LED off */
        delay_ms(250);
    }
}
