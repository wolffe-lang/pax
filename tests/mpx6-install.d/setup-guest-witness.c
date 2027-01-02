/* The guest's side of pax-setup's rows (setup-guest.py). Lines of an initramfs's run list start it:
 *
 *   setup-witness run LABEL OPTIONS WORD...   one program, and `LABEL| ` before each line it wrote, then `LABEL exit=N`.
 *       OPTIONS is a string of letters: u as user and group 1000; r the words behind `sudo -n PROGRAM`; p behind PROGRAM
 *       alone; s in a session of its own; g in another's that has no terminal; t with a terminal for it; 0 1 2 that descriptor closed; n a noisy caller (an
 *       environment of its own, descriptor 9 open, umask 0, signals ignored and blocked, in /tmp); w not waited for;
 *       - none of them
 *   setup-witness show FILE                   its owner, mode and lines
 *   setup-witness do OPERATION PATH [WORD]    mkdir, link, file, chmod, chown, rm, sleep (PATH is the seconds)
 *   setup-witness race LABEL N                two installs at the same moment, N times
 *   setup-witness install LABEL DISK          the whole way of the window: review, install, the window killed meanwhile
 *   setup-witness zombie LABEL              an install that ended and was never collected, and another one
 *   setup-witness script FILE SECONDS       each line of FILE as words for this program, one after the other, none longer
 *   setup-witness killed LABEL DISK           the installer killed while a program of its own is stopped
 *
 * Under the name pax-install it stands in for the installer: it says what it was given. */
#define _GNU_SOURCE
#include <ctype.h>
#include <dirent.h>
#include <errno.h>
#include <fcntl.h>
#include <signal.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <sys/file.h>
#include <sys/ioctl.h>
#include <sys/stat.h>
#include <sys/wait.h>
#include <termios.h>
#include <time.h>
#include <unistd.h>

#define PROGRAM "/usr/share/pax-install/stick/pax-setup"
#define DIR_ "/run/pax-setup"
#define LOCK DIR_ "/lock"
#define ID0 "0000000000000000000000000000000000000000000000000000000000000000"

extern char **environ;

static void die(const char *what) { printf("WITNESS-ERROR %s: %s\n", what, strerror(errno)); fflush(stdout); _exit(125); }
static void nap(long ms) { struct timespec t = { ms / 1000, ms % 1000 * 1000000L }; nanosleep(&t, NULL); }

/* ---- the stand-in for the installer ---- */

static int stand_in(int argc, char **argv)
{
    char line[4096], path[64], to[512];
    printf("words");
    for (int i = 0; i < argc; i++) printf(" %s", argv[i]);
    printf("\nenvironment");
    for (char **e = environ; *e; e++) printf(" %s", *e);
    printf("\ndirectory %s\n", getcwd(line, sizeof line) ? line : "?");
    mode_t m = umask(0); umask(m);
    printf("umask %03o\nids %d %d %d %d\n", (unsigned)m, (int)getuid(), (int)geteuid(), (int)getgid(), (int)getegid());
    printf("session %s\n", getsid(0) == getpid() ? "own" : "another's");
    FILE *f = fopen("/proc/self/status", "re");
    while (f && fgets(line, sizeof line, f)) if (!strncmp(line, "SigBlk", 6) || !strncmp(line, "SigIgn", 6)) printf("%s", line);
    if (f) fclose(f);
    for (int n = 0; n < 1024; n++) {
        if (fcntl(n, F_GETFD) < 0) continue;
        snprintf(path, sizeof path, "/proc/self/fd/%d", n);
        ssize_t k = readlink(path, to, sizeof to - 1);
        to[k < 0 ? 0 : k] = 0;
        printf("descriptor %d %s\n", n, strncmp(to, "pipe:", 5) ? to : "pipe");
    }
    const char *user = "";
    for (int i = 1; i + 1 < argc; i++) if (!strcmp(argv[i], "--user")) user = argv[i + 1];
    fflush(stdout);
    if (!strcmp(user, "stays")) nap(4000);
    if (!strcmp(user, "a-moment")) nap(300);
    if (!strcmp(user, "leaves-one")) {
        /* A program of the installer's that goes on after it. The lock is not handed to it, as wolf hands on nothing. */
        if (fork() == 0) { close(3); nap(5000); _exit(0); }
    }
    return 0;
}

/* ---- running things ---- */

static int has(const char *options, char c) { return strchr(options, c) != NULL; }

static void child(const char *options, char **words, int count, int out)
{
    char *args[64];
    int n = 0, far = -1;
    if (has(options, 't')) {
        /* The far end stays open in a process of its own: a terminal without one hangs up. */
        far = posix_openpt(O_RDWR | O_NOCTTY);
        if (far < 0 || grantpt(far) || unlockpt(far)) die("pty");
        pid_t keeper = fork();
        if (keeper < 0) die("fork");
        if (keeper == 0) { close(out); nap(3000); _exit(0); }
    }
    if (has(options, 's') && setsid() < 0) die("setsid");
    if (has(options, 'g')) {
        if (setsid() < 0) die("setsid");
        pid_t member = fork();
        if (member < 0) die("fork");
        if (member) { int s; close(out); while (waitpid(member, &s, 0) < 0 && errno == EINTR) {} _exit(WIFEXITED(s) ? WEXITSTATUS(s) : 125); }
    }
    if (has(options, 't')) {
        int s = open(ptsname(far), O_RDWR | O_NOCTTY);
        if (s < 0 || ioctl(s, TIOCSCTTY, 0)) die("terminal");
        fcntl(s, F_SETFD, FD_CLOEXEC);
        close(far);
    }
    if (dup2(out, 1) < 0 || dup2(out, 2) < 0) die("dup2");
    if (out > 2) close(out);
    if (has(options, 'n')) {
        int nine = open("/etc/passwd", O_RDONLY);
        if (nine < 0 || dup2(nine, 9) < 0) die("descriptor 9");
        if (nine != 9) close(nine);
        umask(0);
        if (chdir("/tmp")) die("/tmp");
        for (int s = 1; s < 32; s++) signal(s, SIG_IGN);
        sigset_t all; sigfillset(&all); sigprocmask(SIG_SETMASK, &all, NULL);
        clearenv();
        setenv("PATH", "/tmp", 1); setenv("HOME", "/tmp", 1); setenv("IFS", "x", 1);
        setenv("LD_PRELOAD", "/tmp/x.so", 1); setenv("TERM", "odd", 1); setenv("PAX_ANY", "1", 1);
    }
    if (has(options, 'u') && (setgid(1000) || setuid(1000))) die("user 1000");
    for (char c = '0'; c < '3'; c++) if (has(options, c)) close(c - '0');
    if (has(options, 'r')) { args[n++] = "/bin/sudo"; args[n++] = "-n"; }
    if (has(options, 'r') || has(options, 'p')) args[n++] = PROGRAM;
    for (int i = 0; i < count && n < 63; i++) args[n++] = words[i];
    args[n] = NULL;
    execv(args[0], args);
    _exit(127);
}

static pid_t start(const char *options, char **words, int count, int *from)
{
    int p[2];
    if (pipe2(p, O_CLOEXEC)) die("pipe");
    fflush(stdout);
    pid_t kid = fork();
    if (kid < 0) die("fork");
    if (kid == 0) child(options, words, count, p[1]);
    close(p[1]);
    *from = p[0];
    return kid;
}

static void relay(const char *label, int from)
{
    FILE *f = fdopen(from, "r");
    char *line = NULL; size_t room = 0; ssize_t n;
    while ((n = getline(&line, &room, f)) > 0) printf("%s| %s%s", label, line, line[n - 1] == '\n' ? "" : "\n");
    free(line); fclose(f);
}

static int finish(pid_t kid)
{
    int s;
    while (waitpid(kid, &s, 0) < 0) if (errno != EINTR) die("wait");
    return WIFEXITED(s) ? WEXITSTATUS(s) : 128 + WTERMSIG(s);
}

static int run_one(const char *label, const char *options, char **words, int count)
{
    int from;
    pid_t kid = start(options, words, count, &from);
    if (has(options, 'w')) { nap(1000); printf("%s started\n", label); close(from); return 0; }
    relay(label, from);
    int code = finish(kid);
    printf("%s exit=%d\n", label, code);
    return code;
}

static int show(const char *path)
{
    struct stat st;
    if (lstat(path, &st)) { printf("SHOW %s: none\n", path); return 0; }
    printf("SHOW %s: %d:%d %04o\n", path, (int)st.st_uid, (int)st.st_gid, (unsigned)st.st_mode & 07777);
    FILE *f = fopen(path, "re");
    char *line = NULL; size_t room = 0;
    while (f && getline(&line, &room, f) > 0) printf("SHOW| %s%s", line, strchr(line, '\n') ? "" : "\n");
    free(line); if (f) fclose(f);
    return 0;
}

static int operate(int argc, char **argv)
{
    const char *op = argv[2], *path = argv[3], *word = argc > 4 ? argv[4] : "";
    int bad = 1;
    if (!strcmp(op, "mkdir")) { umask(0); bad = mkdir(path, strtol(word, NULL, 8)); }
    else if (!strcmp(op, "link")) bad = symlink(word, path);
    else if (!strcmp(op, "file")) { int f = open(path, O_WRONLY | O_CREAT | O_TRUNC, 0644); bad = f < 0 || dprintf(f, "%s\n", word) < 0 || close(f); }
    else if (!strcmp(op, "chmod")) bad = chmod(path, strtol(word, NULL, 8));
    else if (!strcmp(op, "chown")) bad = lchown(path, atoi(word), atoi(word));
    else if (!strcmp(op, "rm")) { bad = remove(path); }
    else if (!strcmp(op, "sleep")) { sleep(atoi(path)); bad = 0; }
    printf("DO %s %s %s: %s\n", op, path, word, bad ? strerror(errno) : "done");
    return bad ? 1 : 0;
}

static char *numbered(const char *form, long n) { char *s; if (asprintf(&s, form, n) < 0) die("memory"); return s; }

static void install_words(char **w, const char *disk, const char *user, const char *id, char *report)
{
    char *all[] = {"--install", "--target", (char *)disk, "--user", (char *)user, "--games", "no", "--reviewed", (char *)id,
                   "--person-agreed", (char *)id, "--report", report};
    memcpy(w, all, sizeof all);
}

static int race(const char *label, int times)
{
    int one = 0, other = 0;
    for (int i = 0; i < times; i++) {
        char *a[13], *b[13]; int fa, fb;
        install_words(a, "vda", "a-moment", ID0, numbered("install-7-%ld", 2 * i));
        install_words(b, "vda", "a-moment", ID0, numbered("install-7-%ld", 2 * i + 1));
        pid_t x = start("usr", a, 13, &fa), y = start("usr", b, 13, &fb);
        int cx = finish(x), cy = finish(y);
        close(fa); close(fb);
        if ((cx == 0) != (cy == 0) && cx + cy == 1) one++; else { other++; printf("%s round %d: %d and %d\n", label, i, cx, cy); }
    }
    printf("%s one=%d other=%d\n", label, one, other);
    return 0;
}

static int zombie(const char *label)
{
    char *a[13], *b[13]; int from;
    install_words(a, "vda", "pax", ID0, "install-8-1");
    install_words(b, "vda", "pax", ID0, "install-8-2");
    pid_t first = start("usr", a, 13, &from);
    siginfo_t what;
    if (waitid(P_PID, (id_t)first, &what, WEXITED | WNOWAIT)) die("waitid");
    printf("%s the first one ended with %d and is not collected\n", label, what.si_status);
    run_one(label, "usr", b, 13);
    finish(first); close(from);
    return 0;
}

/* ---- a real install, watched ---- */

struct seen { char name[32]; char state; int pid, parent, session; };

static int look(int pid, struct seen *s)
{
    char path[64], text[1024];
    snprintf(path, sizeof path, "/proc/%d/stat", pid);
    int f = open(path, O_RDONLY | O_CLOEXEC);
    if (f < 0) return 0;
    ssize_t n = read(f, text, sizeof text - 1);
    close(f);
    if (n <= 0) return 0;
    text[n] = 0;
    char *a = strchr(text, '('), *b = strrchr(text, ')');
    int group;
    if (!a || !b || sscanf(b + 1, " %c %d %d %d", &s->state, &s->parent, &group, &s->session) != 4) return 0;
    *b = 0; snprintf(s->name, sizeof s->name, "%.31s", a + 1); s->pid = pid;
    return 1;
}

/* Whether PID has the lock's file open, by its descriptors. */
static int holds(int pid)
{
    char path[300], to[256]; int yes = 0;
    snprintf(path, sizeof path, "/proc/%d/fd", pid);
    DIR *d = opendir(path);
    for (struct dirent *e; d && (e = readdir(d)); ) {
        snprintf(path, sizeof path, "/proc/%d/fd/%.20s", pid, e->d_name);
        ssize_t n = readlink(path, to, sizeof to - 1);
        if (n > 0) { to[n] = 0; if (!strcmp(to, LOCK)) yes = 1; }
    }
    if (d) closedir(d);
    return yes;
}

/* Every process below ENGINE: a line for each name the first time it is seen so. Gives the last one's number. */
static int below(const char *label, int engine, int quiet)
{
    static char known[64][80]; static int many;
    struct seen all[512]; int n = 0, last = 0, in[512] = {0};
    DIR *d = opendir("/proc");
    for (struct dirent *e; d && (e = readdir(d)) && n < 512; ) if (isdigit((unsigned char)e->d_name[0]) && look(atoi(e->d_name), &all[n])) n++;
    if (d) closedir(d);
    for (int again = 1; again; ) {
        again = 0;
        for (int i = 0; i < n; i++) if (!in[i]) for (int j = 0; j < n; j++)
            if (all[i].parent == engine || (in[j] && all[j].pid == all[i].parent)) { in[i] = 1; again = 1; break; }
    }
    for (int i = 0; i < n; i++) if (in[i] && all[i].state != 'Z') {
        last = all[i].pid;
        if (quiet) continue;
        char what[80]; int k;
        snprintf(what, sizeof what, "%.31s session=%s lock=%s", all[i].name, all[i].session == engine ? "same" : "another", holds(all[i].pid) ? "open" : "no");
        for (k = 0; k < many && strcmp(known[k], what); k++) {}
        if (k == many && many < 64) { strcpy(known[many++], what); printf("%s program %s\n", label, what); }
    }
    return last;
}

static int free_lock(void)
{
    int f = open(LOCK, O_RDWR | O_CLOEXEC);
    if (f < 0) return -1;
    int got = flock(f, LOCK_EX | LOCK_NB) == 0;
    close(f);
    return got;
}

static char *reviewed(const char *label, const char *disk)
{
    char *w[] = {"--review", "--target", (char *)disk, "--user", "pax", "--games", "no"};
    int from; pid_t kid = start("ur", w, 7, &from);
    FILE *f = fdopen(from, "r"); char *line = NULL, *id = NULL; size_t room = 0;
    while (getline(&line, &room, f) > 0) {
        char *at = strstr(line, "\"id\":\"");
        if (!id && strstr(line, "\"record\":\"review\"") && at && strlen(at) > 70) { at[70] = 0; id = strdup(at + 6); }
        if (!id) printf("%s-review| %s", label, line);
    }
    fclose(f); free(line);
    printf("%s-review exit=%d id=%s\n", label, finish(kid), id ? id : "none");
    return id;
}

/* The window: user 1000, which starts the install in a session of its own and then only sits there. */
static pid_t window(const char *disk, const char *id, char *report, pid_t *engine)
{
    int p[2]; char *w[13];
    if (pipe2(p, O_CLOEXEC)) die("pipe");
    fflush(stdout);
    pid_t win = fork();
    if (win == 0) {
        int from;
        install_words(w, disk, "pax", id, report);
        pid_t kid = start("usr", w, 13, &from);
        if (write(p[1], &kid, sizeof kid) != sizeof kid) _exit(125);
        if (setgid(1000) || setuid(1000)) _exit(125);
        for (;;) pause();
    }
    close(p[1]);
    if (read(p[0], engine, sizeof *engine) != sizeof *engine) die("the window");
    close(p[0]);
    return win;
}

static int alive(int pid) { struct seen s; return look(pid, &s) && s.state != 'Z'; }

static int whole(const char *label, const char *disk)
{
    char *id = reviewed(label, disk), *second[13]; pid_t engine; int s, twice = 0, loose = 0, polls = 0; struct seen e;
    if (!id) return 1;
    pid_t win = window(disk, id, "install-1-1", &engine);
    while (alive(engine) && access(DIR_ "/install-1-1.progress", F_OK)) nap(5);
    if (look(engine, &e)) printf("%s the installer is %s, session %s, lock %s\n", label, e.name, e.session == engine ? "own" : "another's", holds(engine) ? "open" : "no");
    while (alive(engine)) {
        below(label, engine, 0);
        if (++polls == 40) {
            kill(win, SIGKILL); waitpid(win, &s, 0);
            printf("%s the window is gone, the installer is %s\n", label, alive(engine) ? "alive" : "gone");
            install_words(second, disk, "pax", id, "install-1-2");
            twice = run_one("second", "usr", second, 13);
        }
        if (polls % 50 == 0 && free_lock() == 1 && alive(engine)) loose++;
        nap(2);
    }
    printf("%s polls=%d second=%d lock-free-while-it-ran=%d lock-free-after=%d\n", label, polls, twice, loose, free_lock());
    show(DIR_ "/install-1-1.out"); show(DIR_ "/install-1-1.progress"); show(LOCK);
    return 0;
}

static int killed(const char *label, const char *disk)
{
    char *id = reviewed(label, disk), *again[13]; pid_t engine; int tool = 0;
    if (!id) return 1;
    pid_t win = window(disk, id, "install-2-1", &engine);
    /* Only a program that runs under its own name is stopped, never the installer's copy of itself just before, and it is
     * stopped once. */
    struct seen s;
    for (int ms = 0; alive(engine) && !tool && ms < 60000; ms++) {
        int next = access(DIR_ "/install-2-1.progress", F_OK) ? 0 : below(label, engine, 1);
        if (!next || !look(next, &s) || !strcmp(s.name, "pax-install") || kill(next, SIGSTOP)) { nap(1); continue; }
        for (int i = 0; i < 100 && look(next, &s) && s.state != 'T' && s.state != 'Z'; i++) nap(5);
        if (look(next, &s) && s.state == 'T') tool = next; else kill(next, SIGCONT);
    }
    if (!tool) { kill(win, SIGKILL); printf("%s no program of the installer's was caught, the installer is %s\n", label, alive(engine) ? "alive" : "gone"); return 1; }
    printf("%s stopped %s\n", label, s.name);
    kill(engine, SIGKILL);
    for (int i = 0; i < 500 && alive(engine); i++) nap(10);
    printf("%s the installer is %s, the lock is %s\n", label, alive(engine) ? "alive" : "gone", free_lock() == 1 ? "free" : "held by the stopped one");
    install_words(again, disk, "pax", id, "install-2-2");
    run_one("while-stopped", "usr", again, 13);
    kill(tool, SIGKILL);
    for (int i = 0; i < 500 && alive(tool); i++) nap(10);
    install_words(again, disk, "pax", id, "install-2-3");
    run_one("after", "usr", again, 13);
    show(DIR_ "/install-2-3.out");
    kill(win, SIGKILL); finish(win);
    return 0;
}

static int command(int argc, char **argv);

/* A line that stands still ends the start with what there was to see, and not with somebody's patience. */
static int patience(pid_t kid, const char *what, long most)
{
    int s;
    for (long ms = 0; ms < most * 1000; ms += 10) {
        pid_t got = waitpid(kid, &s, WNOHANG);
        if (got == kid) return WIFEXITED(s) ? WEXITSTATUS(s) : 128 + WTERMSIG(s);
        if (got < 0 && errno != EINTR) die("wait");
        nap(10);
    }
    printf("WITNESS-ERROR the line %s stands still; the processes are:\n", what);
    DIR *d = opendir("/proc");
    for (struct dirent *e; d && (e = readdir(d)); ) {
        struct seen p;
        if (isdigit((unsigned char)e->d_name[0]) && look(atoi(e->d_name), &p)) printf("PROCESS %d %s %c parent %d session %d\n", p.pid, p.name, p.state, p.parent, p.session);
    }
    if (d) closedir(d);
    fflush(stdout);
    kill(-1, SIGKILL);
    return 125;
}

static int script(const char *path, long most)
{
    FILE *f = fopen(path, "re"); char *line = NULL, *words[64]; size_t room = 0;
    if (!f) die(path);
    while (getline(&line, &room, f) > 0) {
        int n = 1;
        words[0] = "setup-witness";
        for (char *w = strtok(line, " \n"); w && n < 63; w = strtok(NULL, " \n")) words[n++] = w;
        words[n] = NULL;
        if (n == 1) continue;
        fflush(stdout);
        pid_t kid = fork();
        if (kid < 0) die("fork");
        if (kid == 0) { int code = command(n, words); fflush(stdout); _exit(code); }
        if (patience(kid, n > 2 ? words[2] : words[1], most) == 125) { printf("WITNESS-ERROR line %s\n", words[1]); break; }
    }
    free(line); fclose(f);
    printf("WITNESS-SCRIPT-DONE\n");
    return 0;
}

int main(int argc, char **argv)
{
    setvbuf(stdout, NULL, _IOLBF, 0);
    const char *name = strrchr(argv[0], '/');
    if (name && !strcmp(name, "/pax-install")) return stand_in(argc, argv);
    return command(argc, argv);
}

static int command(int argc, char **argv)
{
    if (argc == 4 && !strcmp(argv[1], "script")) return script(argv[2], atol(argv[3]));
    if (argc == 3 && !strcmp(argv[1], "zombie")) return zombie(argv[2]);
    if (argc >= 5 && !strcmp(argv[1], "run")) { run_one(argv[2], argv[3], argv + 4, argc - 4); return 0; }
    if (argc == 3 && !strcmp(argv[1], "show")) return show(argv[2]);
    if (argc >= 4 && !strcmp(argv[1], "do")) return operate(argc, argv);
    if (argc == 4 && !strcmp(argv[1], "race")) return race(argv[2], atoi(argv[3]));
    if (argc == 4 && !strcmp(argv[1], "install")) return whole(argv[2], argv[3]);
    if (argc == 4 && !strcmp(argv[1], "killed")) return killed(argv[2], argv[3]);
    printf("WITNESS-ERROR words\n");
    return 2;
}
