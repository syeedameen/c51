/* hello.c - send text and numbers over the serial port (9600 baud, 11.0592 MHz) */
#include <reg51.h>

void uart_init(void)
{
    TMOD = 0x20;        /* timer 1, mode 2: 8-bit auto-reload */
    TH1 = 0xFD;         /* 9600 baud */
    SCON = 0x50;        /* mode 1, receiver enabled */
    TR1 = 1;
}

void putch(char c)
{
    SBUF = c;
    while (!TI)
        ;
    TI = 0;
}

void print(char *s)
{
    while (*s)
        putch(*s++);
}

void print_num(int n)
{
    char digits[6];
    char i = 0;
    unsigned u;
    if (n < 0) { putch('-'); u = -n; } else u = n;
    do {
        digits[i++] = '0' + u % 10;
        u /= 10;
    } while (u);
    while (i)
        putch(digits[--i]);
}

int main(void)
{
    int i;
    uart_init();
    print("Hello from the 8051!\r\n");
    print("Squares: ");
    for (i = 1; i <= 10; i++) {
        print_num(i * i);
        putch(' ');
    }
    print("\r\n");
    return 0;
}
