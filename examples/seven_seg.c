/* seven_seg.c - count 0-9 on a common-cathode 7-segment display on P2,
   using a lookup table stored in program memory */
#include <reg51.h>

code unsigned char SEGMENTS[10] = {
    0x3F, 0x06, 0x5B, 0x4F, 0x66, 0x6D, 0x7D, 0x07, 0x7F, 0x6F
};

void delay(unsigned int n)
{
    while (n--)
        ;
}

void main(void)
{
    unsigned char digit;
    while (1) {
        for (digit = 0; digit < 10; digit++) {
            P2 = SEGMENTS[digit];
            delay(20000);
        }
    }
}
