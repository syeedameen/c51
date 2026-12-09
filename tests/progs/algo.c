int data[10] = {42, -7, 19, 0, 88, -30, 5, 61, 13, -1};
char sieve[100];
void sort(int *a, int n) {
    int i, j, t;
    for (i = 0; i < n - 1; i++)
        for (j = 0; j < n - 1 - i; j++)
            if (a[j] > a[j + 1]) { t = a[j]; a[j] = a[j + 1]; a[j + 1] = t; }
}
int find(int *a, int n, int key) {
    int lo = 0, hi = n - 1;
    while (lo <= hi) { int mid = (lo + hi) / 2;
        if (a[mid] == key) return mid; if (a[mid] < key) lo = mid + 1; else hi = mid - 1; }
    return -1;
}
int main(void) {
    int i, j, count = 0;
    sort(data, 10);
    for (i = 0; i < 10; i++) out(data[i]);
    out(find(data, 10, 19)); out(find(data, 10, 4)); out(find(data, 10, -30));
    for (i = 2; i < 100; i++) sieve[i] = 1;
    for (i = 2; i * i < 100; i++) if (sieve[i]) for (j = i * i; j < 100; j += i) sieve[j] = 0;
    for (i = 0; i < 100; i++) if (sieve[i]) { count++; if (i > 80) out(i); }
    out(count);
    outc('\n');
    return 0;
}
