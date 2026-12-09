int arr[8];
char text[] = "embedded";
char *msg = "pointer";
void swap(int *p, int *q) { int t = *p; *p = *q; *q = t; }
int length(char *s) { char *p = s; while (*p) p++; return p - s; }
void reverse(char *s) { char *e = s + length(s) - 1; while (s < e) { char t = *s; *s++ = *e; *e-- = t; } }
int sum(int *p, int n) { int s = 0; while (n--) s += *p++; return s; }
void copy(char *d, char *s) { while ((*d++ = *s++) != 0) ; }
int main(void) {
    int i, x = 5, y = 9, *pi;
    char buf[12];
    for (i = 0; i < 8; i++) arr[i] = i * i - 10;
    out(sum(arr, 8)); out(arr[3]); out(*(arr + 5)); out(3[arr]);
    pi = &arr[2]; out(*pi); pi++; out(*pi); pi += 3; out(*pi); out(pi - arr); out(pi[-1]);
    swap(&x, &y); out(x); out(y);
    out(length(text)); out(length(msg)); outs(msg); outc(' ');
    copy(buf, text); reverse(buf); outs(buf); outc(' ');
    outs(text + 4); outc(' ');
    buf[0] = 'A'; buf[1] = 0; outs(buf); outc(' ');
    pi = arr; *pi = 77; out(arr[0]); *(pi + 7) += 3; out(arr[7]);
    out(&arr[5] - &arr[1]); out(&arr[3] > &arr[1]); out(pi == arr);
    { char *p = buf; *p++ = 'x'; *p++ = 'y'; *p = 0; outs(buf); outc(' '); }
    i = 0; arr[i++] = 5; out(i); out(arr[0]); arr[++i] = 6; out(arr[2]);
    outc('\n');
    return 0;
}
