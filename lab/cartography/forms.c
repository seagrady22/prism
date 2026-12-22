/* Fixed study inputs: 0..46, neutral flat formulae, positive frequencies,
   masses in kilograms, semimajor axes in AU and dimensionless eccentricity. */
#include <ctype.h>
#include <math.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>

static long long sequence(int n) {
    long long a = 0, b = 1;
    while (n-- > 0) {
        long long tmp = a + b;
        a = b;
        b = tmp;
    }
    return a;
}

static int count_c(const char *p) {
    int total = 0;
    while (*p) {
        int carbon = *p++ == 'C';
        if (islower((unsigned char)*p)) { ++p; carbon = 0; }
        int count = 0;
        while (isdigit((unsigned char)*p)) count = count * 10 + (*p++ - '0');
        if (carbon) total += count ? count : 1;
    }
    return total;
}

static double mc2(double m) {
    return m * 89875517873681764.0;
}

static double note(double hz) {
    return 69.0 + 12.0 * log(hz / 440.0) / log(2.0);
}

static double radius_min(double a, double e) {
    return a * (1.0 - e);
}

static long long pulse_patterns(int n) {
    return sequence(n + 1);
}

static long long arrange(int n, const char *durations) {
    long long ways[31] = {1};
    if (n < 0 || n > 30 || strspn(durations, "123456") != strlen(durations)) return -1;
    for (int i = 1; i <= n; i++)
        for (const char *p = durations; *p; p++) {
            int d = *p - '0';
            if (d <= i) ways[i] += ways[i-d];
        }
    return ways[n];
}

int main(void) {
    char row[512], op[40], x[256], y[48];
    while (fgets(row, sizeof row, stdin)) {
        int fields = sscanf(row, "%39s %255s %47s", op, x, y);
        if (fields < 2) return 2;
        if (!strcmp(op, "sequence")) printf("%lld\n", sequence(atoi(x)));
        else if (!strcmp(op, "count_c")) printf("%d\n", count_c(x));
        else if (!strcmp(op, "mc2")) printf("%.17g\n", mc2(atof(x)));
        else if (!strcmp(op, "note")) printf("%.17g\n", note(atof(x)));
        else if (!strcmp(op, "radius_min") && fields == 3)
            printf("%.17g\n", radius_min(atof(x), atof(y)));
        else if (!strcmp(op, "pulse_patterns")) printf("%lld\n", pulse_patterns(atoi(x)));
        else if (!strcmp(op, "arrange") && fields == 3) printf("%lld\n", arrange(atoi(x), y));
        else return 2;
    }
    return ferror(stdin) ? 1 : 0;
}
