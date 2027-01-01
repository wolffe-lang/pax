/* waits.c: what pid 1 does while it waits for something else, seen from a process of its own.
 *
 *   waits stay                  ignore SIGHUP and sleep: a job that outlives its session's hangup
 *   waits hangup FILE ALPHA     the session's end with such a job in it: kill process ALPHA as the session's leader ends
 *   waits pause FILE ALPHA      logins that end at once: kill the next two as they start, and ALPHA with the second
 *
 * hangup and pause leave the session first and look at /proc every 5 ms. An orphan is handed to pid 1 every 100 ms.
 * FILE gets a line an event, `MS WHAT PID`, MS since the leader's end by CLOCK_MONOTONIC; then `MS orphans N unreaped U
 * longest L`, L being the longest an ended orphan was seen unreaped, in ms; then `over`, or `cut` when 30 s were not
 * enough. Written from proc_pid_stat(5), setsid(2), kill(2) and clock_gettime(2). */
#define _GNU_SOURCE
#include <dirent.h>
#include <fcntl.h>
#include <signal.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <sys/wait.h>
#include <time.h>
#include <unistd.h>

enum { LOOK = 5000, ORPHAN = 100, LAST = 30000, AFTER = 500 };

static long long now(void) {
    struct timespec t;
    clock_gettime(CLOCK_MONOTONIC, &t);
    return t.tv_sec * 1000LL + t.tv_nsec / 1000000;
}

/* 1 and the process's name, state, parent and session; 0 when it is gone. */
static int look(int pid, char *name, char *state, int *parent, int *session) {
    char path[40], b[512];
    snprintf(path, sizeof path, "/proc/%d/stat", pid);
    int fd = open(path, O_RDONLY);
    if (fd < 0) return 0;
    ssize_t n = read(fd, b, sizeof b - 1);
    close(fd);
    if (n <= 0) return 0;
    b[n] = 0;
    char *open_ = strchr(b, '('), *shut = strrchr(b, ')');
    if (!open_ || !shut || shut - open_ > 16) return 0;
    *shut = 0;
    strcpy(name, open_ + 1);
    return sscanf(shut + 2, "%c %d %*d %d", state, parent, session) == 3;
}

int main(int argc, char **argv) {
    if (argc == 2 && !strcmp(argv[1], "stay")) {
        signal(SIGHUP, SIG_IGN);
        for (;;) pause();
    }
    if (argc != 4 || (strcmp(argv[1], "hangup") && strcmp(argv[1], "pause"))) return 2;
    int hangup = !strcmp(argv[1], "hangup"), alpha = atoi(argv[3]), leader = getsid(0);
    FILE *f = fopen(argv[2], "w");
    if (!f || alpha < 2 || leader < 2) return 1;
    pid_t me = fork();
    if (me) { printf("WATCHING\n"); return me < 0; }
    if (setsid() < 0) return 1;
    int null = open("/dev/null", O_RDWR), mine = getpid();
    for (int i = 0; i < 3; i++) dup2(null, i);

    int stay = 0, login = 0, shot = 0, next = 0, killed = 0, over = 0, made = 0;
    long long zero = 0, begun = now(), orphan = 0, done = 0, longest = 0;
    struct { int pid; long long since; } dead[64] = {{0, 0}};
    while (!over) {
        long long t = now();
        char name[20], state;
        int parent, session;
        if (!zero) { /* until the leader ends, its jobs are only found */
            if (!look(leader, name, &state, &parent, &session) || state == 'Z') {
                zero = t;
                fprintf(f, "0 leader %d\n", leader);
                if (hangup) { kill(alpha, SIGKILL); fprintf(f, "%lld killed-alpha %d\n", now() - zero, alpha); }
            }
        }
        DIR *d = opendir("/proc");
        struct dirent *e;
        int stays = 0;
        char seen[64] = {0};
        while (d && (e = readdir(d))) {
            int pid = atoi(e->d_name);
            if (pid < 2 || pid == mine || !look(pid, name, &state, &parent, &session)) continue;
            if (!strcmp(name, "waits") && session == leader && state != 'Z') { stays = pid; stay = stay ? stay : pid; }
            if (!strcmp(name, "waits") && session == mine && parent == 1 && state == 'Z') {
                int k = 0, at = -1;
                for (; k < 64; k++) { if (dead[k].pid == pid) break; if (!dead[k].pid) at = k; }
                if (k == 64 && at >= 0) { k = at; dead[k].pid = pid; dead[k].since = t; }
                if (k < 64) { seen[k] = 1; if (t - dead[k].since > longest) longest = t - dead[k].since; }
            }
            if (!zero || parent != 1 || state == 'Z') continue;
            if (!strcmp(name, "alpha") && pid != alpha && !next) { next = pid; fprintf(f, "%lld alpha %d\n", t - zero, pid); }
            if (!strcmp(name, "login") && pid != login && pid != shot) {
                login = pid;
                fprintf(f, "%lld login %d\n", t - zero, pid);
                if (!hangup && killed < 2) {
                    kill(pid, SIGKILL);
                    fprintf(f, "%lld killed-login %d\n", now() - zero, pid);
                    if (++killed == 2) { kill(alpha, SIGKILL); fprintf(f, "%lld killed-alpha %d\n", now() - zero, alpha); }
                    shot = pid;
                    login = 0;
                }
            }
        }
        if (d) closedir(d);
        for (int k = 0; k < 64; k++) if (!seen[k]) dead[k].pid = 0;
        if (zero && stay > 0 && !stays) { fprintf(f, "%lld stay-gone %d\n", t - zero, stay); stay = -1; }
        if (zero && t - orphan >= ORPHAN) { /* its parent ends first, it 20 ms later */
            orphan = t;
            pid_t p = fork();
            if (!p) { if (!fork()) usleep(20000); _exit(0); }
            waitpid(p, 0, 0);
            made++;
        }
        if (!done && zero && next && login && (hangup ? stay < 0 : killed == 2)) done = t;
        if (done && t - done >= AFTER) over = 1;
        if (t - begun >= LAST) over = 2;
        usleep(LOOK);
    }
    usleep(200000);
    int left = 0;
    for (int k = 0; k < 64; k++) {
        char name[20], state;
        int parent, session;
        if (dead[k].pid && look(dead[k].pid, name, &state, &parent, &session) && state == 'Z') left++;
    }
    fprintf(f, "%lld orphans %d unreaped %d longest %lld\n%s\n", now() - zero, made, left, longest, over == 1 ? "over" : "cut");
    return fclose(f) != 0;
}
