/* Installed only on disposable test disks. This is an order observer, not pxg. */
#include <sys/stat.h>
#include <sys/types.h>
#include <unistd.h>
#include <signal.h>
#include <stdio.h>
#include <string.h>
#include <errno.h>
#include <fcntl.h>

static int valid(const char *phase) {
    struct stat root, run, dir, file;
    char got[128], expected[128];
    if (stat("/", &root) || stat("/run", &run) || root.st_dev == run.st_dev ||
        lstat("/run/pxg", &dir) || !S_ISDIR(dir.st_mode) || dir.st_uid ||
        dir.st_dev != run.st_dev || (dir.st_mode & 07777) != 0700 ||
        lstat("/run/pxg/phase", &file) || !S_ISREG(file.st_mode) || file.st_uid ||
        file.st_dev != run.st_dev || (file.st_mode & 07777) != 0600) return 0;
    snprintf(expected, sizeof expected, "%s %llu %llu\n", phase,
             (unsigned long long)root.st_dev, (unsigned long long)root.st_ino);
    FILE *in = fopen("/run/pxg/phase", "r");
    if (!in) return 0;
    int ok = fgets(got, sizeof got, in) && !strcmp(got, expected) && fgetc(in) == EOF;
    fclose(in);
    return ok;
}

int main(int argc, char **argv) {
    if (argc == 1) {
        struct stat st;
        int clean = lstat("/run/pxg/phase", &st) && errno == ENOENT &&
                    lstat("/var/lib/paxage/pending", &st) && errno == ENOENT;
        puts(clean ? "PROBE service clean" : "PROBE service dirty");
        return !clean;
    }
    if (argc == 5 && !strcmp(argv[1], "upgrade") && !strcmp(argv[2], "--root") && !strcmp(argv[3], "/") &&
        valid("maintenance-v1")) {
        printf("PROBE upgrade %s\n", argv[4]);
        return 0;
    }
    if (argc != 4 || strcmp(argv[2], "--root") || strcmp(argv[3], "/")) return 31;
    if (!strcmp(argv[1], "status") && valid("maintenance-v1")) {
        puts("PROBE maintenance");
        return 0;
    }
    if (strcmp(argv[1], "rescue") || !valid("recovering-v1")) return 32;
    if (!access("/stall", F_OK)) {
        /* A recovery program that never ends and does not leave when asked. */
        signal(SIGTERM, SIG_IGN);
        puts("PROBE stall");
        fflush(stdout);
        for (;;) pause();
    }
    int told = open("/answer", O_RDONLY);
    if (told >= 0) {
        /* `CODE\n`, then what the recovery program says on its standard error before it ends with CODE. */
        char part[4096];
        ssize_t n;
        int code = 0;
        /* PID 1 waits 300 s. This one begins to talk after that, and still has its work to finish. */
        int late = !access("/late", F_OK);
        if (late) sleep(315);
        while (read(told, part, 1) == 1 && part[0] != '\n') code = code * 10 + part[0] - '0';
        while ((n = read(told, part, sizeof part)) > 0)
            for (ssize_t at = 0, w; at < n; at += w)
                if ((w = write(2, part + at, n - at)) <= 0) return 34;
        if (code == 137) raise(SIGKILL);
        if ((code == 0 || code == 10) && unlink("/var/lib/paxage/pending") && errno != ENOENT) return 33;
        if (late) sleep(2); /* so that this line of ours is not in the middle of one that PID 1 passes on */
        puts("PROBE rescue");
        fflush(stdout);
        return code;
    }
    if (!access("/refuse", F_OK)) {
        puts("PROBE refuse");
        return 9;
    }
    if (unlink("/var/lib/paxage/pending") && errno != ENOENT) return 33;
    puts("PROBE rescue");
    return 0;
}
