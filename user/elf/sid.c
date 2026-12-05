/* sid.c — px103: set-ID execution, as execve(2) and credentials(7) say
 * it. One static program, run on Linux and on PAX; every line is the
 * answer to one raw call or what one file reads, and the two systems'
 * lines are held byte for byte.
 *
 *   sid DIR       the driver, run as root: makes DIR's files (copies of
 *                 itself with set-ID modes and owners, scripts), then
 *                 runs each case: a child becomes an actor (root, or
 *                 1000:1000 with or without a supplementary group),
 *                 optionally sets no_new_privs, and execs a file; the
 *                 program run prints who it became (the `h:TAG` form
 *                 below).
 *   sid traced DIR  the traced cases, run as root: a set-ID file exec'd by
 *                 a process that called PTRACE_TRACEME, its tracer a user
 *                 (the same user, with and without no_new_privs) or root;
 *                 the tracer reports the exec stop, its PTRACE_CONT and the
 *                 end; the same with PTRACE_SEIZE (and PTRACE_O_TRACEEXEC)
 *                 by a user and by root before the exec; then a user's
 *                 PTRACE_ATTACH to its own child once
 *                 that child has exec'd a set-ID file (the `w:TAG` form)
 *   sid w:TAG GO READY  as `h:TAG`, then a byte to descriptor READY and a
 *                 wait for one on descriptor GO
 *   sid sudo      the sudo rows (user/sudo): each runs /bin/sudo as an
 *                 actor with a small environment, and prints its command
 *                 line, what it wrote and its exit status; then the log
 *   sid env       what a program run through sudo prints: argv and the
 *                 environment, in order, and its ids
 *   sid h:TAG     what a program run by the driver prints: its three
 *                 user ids and three group ids, the file-system ids, the
 *                 supplementary groups, AT_SECURE, dumpable,
 *                 no_new_privs, the capabilities that follow the ids,
 *                 and who owns /proc/self.
 *
 * Written from execve(2), credentials(7), setuid(2), setresuid(2),
 * capabilities(7), prctl(2), PR_SET_NO_NEW_PRIVS(2const),
 * PR_SET_DUMPABLE(2const), proc_pid(5), ptrace(2), getauxval(3),
 * mount(8) and chmod(2); no kernel's or libc's source. */
#include "px38.h"
#include <sys/auxv.h>
#include <sys/mount.h>
#include <sys/ptrace.h>
#include <sys/reboot.h>

#ifndef PR_SET_NO_NEW_PRIVS
#define PR_SET_NO_NEW_PRIVS 38
#endif
#define PR_GET_DUMPABLE_ 3
#define PR_GET_NNP 39

extern char **environ;
static char DIR[256];
static const char *SELF;

/* What the program run by the driver prints. */
static int helper(const char *tag)
{
    unsigned ru, eu, su, rg, eg, sg;
    long a = rc(SYS_getresuid, (long)&ru, (long)&eu, (long)&su, 0, 0);
    long b = rc(SYS_getresgid, (long)&rg, (long)&eg, (long)&sg, 0, 0);
    long fu = rc(SYS_setfsuid, -1, 0, 0, 0, 0), fg = rc(SYS_setfsgid, -1, 0, 0, 0, 0);
    unsigned gl[40];
    long n = rc(SYS_getgroups, 40, (long)gl, 0, 0, 0);
    char list[256] = "";
    int o = 0;
    for (long i = 0; i < n && o < (int)sizeof list - 12; i++) o += snprintf(list + o, sizeof list - o, "%s%u", i ? " " : "", gl[i]);
    struct stat s;
    char own[64] = "?";
    if (stat("/proc/self", &s) == 0) snprintf(own, sizeof own, "%u:%u", s.st_uid, s.st_gid);
    char own2[64] = "?";
    if (stat("/proc/self/status", &s) == 0) snprintf(own2, sizeof own2, "%u:%u", s.st_uid, s.st_gid);
    char capp[64], cape[64], nnp[16];
    snprintf(capp, sizeof capp, "%s", status_line("/proc/self/status", "CapPrm"));
    snprintf(cape, sizeof cape, "%s", status_line("/proc/self/status", "CapEff"));
    snprintf(nnp, sizeof nnp, "%s", status_line("/proc/self/status", "NoNewPrivs"));
    say("h %s: uid %ld %u %u %u fs %ld | gid %ld %u %u %u fs %ld | groups %ld [%s] | secure %lu | dumpable %ld | nnp %ld (%s) | CapPrm %s CapEff %s | /proc/self %s status %s\n",
        tag, a, ru, eu, su, fu, b, rg, eg, sg, fg, n, list, getauxval(AT_SECURE), rc(SYS_prctl, PR_GET_DUMPABLE_, 0, 0, 0, 0),
        rc(SYS_prctl, PR_GET_NNP, 0, 0, 0, 0), nnp, capp, cape, own, own2);
    return 0;
}

/* One case: who runs (uid -1: stays root), with which supplementary
 * group (0: none), with no_new_privs (1) or not, and the file. */
struct kase { const char *tag; int uid; unsigned grp; int nnp; const char *file; };

static void run_case(const struct kase *k)
{
    char path[300], tag[64];
    snprintf(path, sizeof path, "%s/%s", DIR, k->file);
    snprintf(tag, sizeof tag, "h:%s", k->tag);
    pid_t p = fork();
    if (p < 0) { say("! fork: %d\n", errno); return; }
    if (p == 0) {
        if (k->uid >= 0) {
            unsigned g = k->grp;
            become(k->uid, k->uid, g ? 1 : 0, &g);
        }
        if (k->nnp && rc(SYS_prctl, PR_SET_NO_NEW_PRIVS, 1, 0, 0, 0) != 0) { say("! nnp: %d\n", errno); _exit(97); }
        char *av[] = { path, tag, NULL };
        char *ev[] = { NULL };
        execve(path, av, ev);
        say("case %s: execve %s: %d\n", k->tag, k->file, -errno);
        _exit(98);
    }
    int st = reap(p);
    if (st != 0) say("case %s: status %d\n", k->tag, st);
}

static void make(const char *name, unsigned mode, unsigned uid, unsigned gid)
{
    char p[300];
    snprintf(p, sizeof p, "%s/%s", DIR, name);
    int r = copy_file(SELF, p, 0700);
    if (r != 0) { say("! copy %s: %d\n", p, r); _exit(98); }
    if (chown(p, uid, gid) != 0) { say("! chown %s: %d\n", p, errno); _exit(98); }
    if (chmod(p, mode) != 0) { say("! chmod %s: %d\n", p, errno); _exit(98); }
}

static void script(const char *name, const char *interp, unsigned mode, unsigned uid, unsigned gid)
{
    char p[300], text[400];
    snprintf(p, sizeof p, "%s/%s", DIR, name);
    snprintf(text, sizeof text, "#!%s/%s\n", DIR, interp);
    put_file(p, text, mode, uid, gid);
}

/* The calls that set no_new_privs, and what each answers. */
static void nnp_calls(void)
{
    pid_t p = fork();
    if (p == 0) {
        become(1000, 1000, 0, NULL);
        long g0 = rc(SYS_prctl, PR_GET_NNP, 0, 0, 0, 0);
        long g1 = rc(SYS_prctl, PR_GET_NNP, 1, 0, 0, 0);
        long s0 = rc(SYS_prctl, PR_SET_NO_NEW_PRIVS, 0, 0, 0, 0);
        long s2 = rc(SYS_prctl, PR_SET_NO_NEW_PRIVS, 2, 0, 0, 0);
        long s3 = rc(SYS_prctl, PR_SET_NO_NEW_PRIVS, 1, 1, 0, 0);
        long g2 = rc(SYS_prctl, PR_GET_NNP, 0, 0, 0, 0);
        long s1 = rc(SYS_prctl, PR_SET_NO_NEW_PRIVS, 1, 0, 0, 0);
        long g3 = rc(SYS_prctl, PR_GET_NNP, 0, 0, 0, 0);
        long u0 = rc(SYS_prctl, PR_SET_NO_NEW_PRIVS, 0, 0, 0, 0);
        long s1b = rc(SYS_prctl, PR_SET_NO_NEW_PRIVS, 1, 0, 0, 0);
        long g4 = rc(SYS_prctl, PR_GET_NNP, 0, 0, 0, 0);
        say("nnp: get %ld get(1) %ld | set(0) %ld set(2) %ld set(1,1) %ld | get %ld | set(1) %ld | get %ld | set(0) %ld set(1) %ld | get %ld\n",
            g0, g1, s0, s2, s3, g2, s1, g3, u0, s1b, g4);
        /* a child of a process that set it has it, and so does what it execs */
        pid_t c = fork();
        if (c == 0) {
            char path[300];
            snprintf(path, sizeof path, "%s/%s", DIR, "u2");
            char *av[] = { path, "h:nnp-child", NULL };
            char *ev[] = { NULL };
            execve(path, av, ev);
            _exit(98);
        }
        int st = reap(c);
        if (st != 0) say("case nnp-child: status %d\n", st);
        _exit(0);
    }
    reap(p);
}

/* One sudo row: an actor (uid -1: root) runs /bin/sudo with ARGS and a
 * small environment that has what an attacker or a habit adds, in a
 * session of its own with no terminal (px106). */
static void sudo_row(int uid, unsigned grp, char *const *args)
{
    char line[512] = "$";
    for (char *const *a = args; *a; a++) { strncat(line, " ", sizeof line - strlen(line) - 1); strncat(line, *a, sizeof line - strlen(line) - 1); }
    say("=== %s: %s\n", uid < 0 ? "root" : uid == 1000 ? "pax" : uid == 990 ? "lobo" : "other", line);
    pid_t p = fork();
    if (p == 0) {
        /* px106: no controlling terminal, so a row that needs a password says
         * Linux's words for that and never waits at the console */
        setsid();
        if (uid >= 0) { unsigned g = grp; become(uid, uid, g ? 1 : 0, &g); }
        char *av[32] = { "/bin/sudo" };
        int n = 1;
        for (char *const *a = args; *a && n < 30; a++) av[n++] = *a;
        av[n] = NULL;
        char *ev[] = { "TERM=linux", "PATH=/home/pax/evil:/bin", "FOO=bar", "LD_PRELOAD=/home/pax/evil.so", "DISPLAY=:0", "LANG=C", "HOME=/home/pax", "USER=pax", NULL };
        execve("/bin/sudo", av, ev);
        say("execve /bin/sudo: %d\n", -errno);
        _exit(98);
    }
    say("--- status %d\n", reap(p));
}

static void sudo_rows(void)
{
    mkdir("/var", 0755); mkdir("/var/log", 0700);
    static char *r1[] = { "/bin/sid", "h:ran", NULL };
    static char *r2[] = { "-u", "lobo", "/bin/sid", "env", "a b", NULL };
    static char *r3[] = { "-n", "-l", NULL };
    static char *r4[] = { "-g", "pack", "/bin/sid", "h:grp", NULL };
    static char *r5[] = { "-u", "nosuch", "/bin/sid", "h:x", NULL };
    static char *r6[] = { "sid", "h:search", NULL };
    static char *r7[] = { "-E", "/bin/sid", "env", NULL };
    static char *r9[] = { "-u", "pax", "/bin/sid", "h:asself", NULL };
    sudo_row(1000, 0, r1);
    sudo_row(1000, 0, r2);
    sudo_row(1000, 0, r3);
    sudo_row(1000, 0, r4);
    sudo_row(1000, 0, r5);
    sudo_row(1000, 0, r6);
    sudo_row(1000, 0, r7);
    sudo_row(990, 0, r1);
    sudo_row(990, 0, r3);
    sudo_row(-1, 0, r9);
    static char *r10[] = { "-V", NULL };
    sudo_row(1000, 0, r10);
    static char *r11[] = { "--bogus", NULL };
    sudo_row(1000, 0, r11);
    say("=== log (root's, 0600): %o %s\n", mode_of("/var/log/sudo.log"), own_of("/var/log/sudo.log"));
    int f = open("/var/log/sudo.log", O_RDONLY);
    char b[8192];
    long n = f >= 0 ? read(f, b, sizeof b - 1) : 0;
    if (n < 0) n = 0;
    b[n] = 0;
    for (char *l = strtok(b, "\n"); l; l = strtok(NULL, "\n")) {
        /* the time stamp (`Mon DD HH:MM:SS`) is what a clock says */
        say("log: %s\n", strlen(l) > 16 && l[3] == ' ' && l[15] == ' ' ? l + 18 : l);
    }
    say("sid: done\n");
}

/* One traced case: a tracer (uid -1: root) forks a tracee, which becomes
 * user 1000 (under a root tracer), optionally sets no_new_privs, calls
 * PTRACE_TRACEME and execs FILE; the exec'd program says who it became
 * (`h:TAG`); the tracer says the exec stop's wait status, what PTRACE_CONT
 * answered and the tracee's end. */
static void traced(const char *tag, int tracer, int nnp, const char *file)
{
    char path[300], htag[64];
    snprintf(path, sizeof path, "%s/%s", DIR, file);
    snprintf(htag, sizeof htag, "h:%s", tag);
    pid_t a = fork();
    if (a < 0) { say("! fork: %d\n", errno); return; }
    if (a == 0) {
        if (tracer >= 0) become(tracer, tracer, 0, NULL);
        pid_t t = fork();
        if (t < 0) { say("! fork: %d\n", errno); _exit(97); }
        if (t == 0) {
            if (tracer < 0) become(1000, 1000, 0, NULL);
            if (nnp && rc(SYS_prctl, PR_SET_NO_NEW_PRIVS, 1, 0, 0, 0) != 0) { say("! nnp: %d\n", errno); _exit(97); }
            long r = rc(SYS_ptrace, PTRACE_TRACEME, 0, 0, 0, 0);
            if (r != 0) { say("trace %s: traceme %ld\n", tag, r); _exit(97); }
            char *av[] = { path, htag, NULL };
            char *ev[] = { NULL };
            execve(path, av, ev);
            say("trace %s: execve %s: %d\n", tag, file, -errno);
            _exit(98);
        }
        int stop = 0, end = 0;
        if (waitpid(t, &stop, 0) != t) { say("! waitpid: %d\n", errno); _exit(97); }
        long cont = rc(SYS_ptrace, PTRACE_CONT, t, 0, 0, 0);
        if (waitpid(t, &end, 0) != t) { say("! waitpid: %d\n", errno); _exit(97); }
        say("trace %s: stop %d cont %ld end %d\n", tag, stop, cont, end);
        _exit(0);
    }
    int st = reap(a);
    if (st != 0) say("trace %s: status %d\n", tag, st);
}

/* One seized case: a tracer (uid -1: root) forks a tracee, which becomes
 * user 1000 (under a root tracer) and says so on a pipe; the tracer then
 * attaches with PTRACE_SEIZE and PTRACE_O_TRACEEXEC and lets it exec FILE;
 * the exec'd program says who it became (`h:TAG`); the tracer says the exec
 * event stop's wait status, what PTRACE_CONT answered and the end. */
static void seized(const char *tag, int tracer, const char *file)
{
    char path[300], htag[64];
    snprintf(path, sizeof path, "%s/%s", DIR, file);
    snprintf(htag, sizeof htag, "h:%s", tag);
    pid_t a = fork();
    if (a < 0) { say("! fork: %d\n", errno); return; }
    if (a == 0) {
        if (tracer >= 0) become(tracer, tracer, 0, NULL);
        int go[2], ready[2];
        if (pipe(go) != 0 || pipe(ready) != 0) { say("! pipe: %d\n", errno); _exit(97); }
        pid_t t = fork();
        if (t < 0) { say("! fork: %d\n", errno); _exit(97); }
        if (t == 0) {
            close(go[1]);
            close(ready[0]);
            if (tracer < 0) become(1000, 1000, 0, NULL);
            char b = 0;
            if (write(ready[1], "x", 1) != 1 || read(go[0], &b, 1) != 1) _exit(97);
            char *av[] = { path, htag, NULL };
            char *ev[] = { NULL };
            execve(path, av, ev);
            say("seize %s: execve %s: %d\n", tag, file, -errno);
            _exit(98);
        }
        close(go[0]);
        close(ready[1]);
        char b = 0;
        if (read(ready[0], &b, 1) != 1) { say("seize %s: the child said nothing\n", tag); _exit(97); }
        long r = rc(SYS_ptrace, PTRACE_SEIZE, t, 0, PTRACE_O_TRACEEXEC, 0);
        if (write(go[1], "x", 1) != 1) { say("! write: %d\n", errno); _exit(97); }
        if (r != 0) {
            say("seize %s: %ld\n", tag, r);
            say("seize %s: end %d\n", tag, reap(t));
            _exit(0);
        }
        int stop = 0, end = 0;
        if (waitpid(t, &stop, 0) != t) { say("! waitpid: %d\n", errno); _exit(97); }
        long cont = rc(SYS_ptrace, PTRACE_CONT, t, 0, 0, 0);
        if (waitpid(t, &end, 0) != t) { say("! waitpid: %d\n", errno); _exit(97); }
        say("seize %s: stop %d cont %ld end %d\n", tag, stop, cont, end);
        _exit(0);
    }
    int st = reap(a);
    if (st != 0) say("seize %s: status %d\n", tag, st);
}

/* A user's PTRACE_ATTACH to its own child once the child has exec'd the
 * set-ID FILE and said who it became (`w:TAG`, which then waits for a
 * byte). */
static void attach_after(const char *tag, const char *file)
{
    char path[300], wtag[64];
    snprintf(path, sizeof path, "%s/%s", DIR, file);
    snprintf(wtag, sizeof wtag, "w:%s", tag);
    pid_t a = fork();
    if (a < 0) { say("! fork: %d\n", errno); return; }
    if (a == 0) {
        become(1000, 1000, 0, NULL);
        int go[2], ready[2];
        if (pipe(go) != 0 || pipe(ready) != 0) { say("! pipe: %d\n", errno); _exit(97); }
        pid_t t = fork();
        if (t < 0) { say("! fork: %d\n", errno); _exit(97); }
        if (t == 0) {
            close(go[1]);
            close(ready[0]);
            char g[16], r[16];
            snprintf(g, sizeof g, "%d", go[0]);
            snprintf(r, sizeof r, "%d", ready[1]);
            char *av[] = { path, wtag, g, r, NULL };
            char *ev[] = { NULL };
            execve(path, av, ev);
            say("attach %s: execve %s: %d\n", tag, file, -errno);
            _exit(98);
        }
        close(go[0]);
        close(ready[1]);
        char b = 0;
        if (read(ready[0], &b, 1) != 1) { say("attach %s: the child said nothing\n", tag); _exit(97); }
        long r = rc(SYS_ptrace, PTRACE_ATTACH, t, 0, 0, 0);
        say("attach %s: %ld\n", tag, r);
        if (r == 0) {
            int st = 0;
            waitpid(t, &st, 0);
            rc(SYS_ptrace, PTRACE_DETACH, t, 0, 0, 0);
        }
        if (write(go[1], "x", 1) != 1) { say("! write: %d\n", errno); _exit(97); }
        say("attach %s: end %d\n", tag, reap(t));
        _exit(0);
    }
    int st = reap(a);
    if (st != 0) say("attach %s: status %d\n", tag, st);
}

static int traced_cases(void)
{
    say("sid traced: start\n");
    make("u0", 04755, 0, 0);
    make("ug", 06755, 2000, 3000);
    static const char *const NAMES[] = { "u0", "ug" };
    for (unsigned i = 0; i < sizeof NAMES / sizeof *NAMES; i++) {
        char q[300];
        snprintf(q, sizeof q, "%s/%s", DIR, NAMES[i]);
        say("file %s: %o %s\n", NAMES[i], mode_of(q), own_of(q));
    }
    traced("traced-user-u0", 1000, 0, "u0");
    traced("traced-user-ug", 1000, 0, "ug");
    traced("traced-user-nnp-u0", 1000, 1, "u0");
    traced("traced-root-u0", -1, 0, "u0");
    traced("traced-root-ug", -1, 0, "ug");
    seized("seized-user-u0", 1000, "u0");
    seized("seized-root-u0", -1, "u0");
    attach_after("attach-after-setid", "u0");
    say("sid: done\n");
    return 0;
}

int main(int argc, char **argv)
{
    if (argc == 2 && strcmp(argv[1], "sudo") == 0) { sudo_rows(); return 0; }
    if (argc >= 2 && strcmp(argv[1], "env") == 0) {
        for (int i = 0; i < argc; i++) say("argv[%d]=%s\n", i, argv[i]);
        for (char **e = environ; *e; e++) say("env %s\n", *e);
        return helper("env");
    }
    if (argc == 4 && strncmp(argv[1], "w:", 2) == 0) {
        helper(argv[1] + 2);
        char b = 0;
        if (write(atoi(argv[3]), "x", 1) != 1 || read(atoi(argv[2]), &b, 1) != 1) return 97;
        return 0;
    }
    for (int i = 1; i < argc; i++)
        if (strncmp(argv[i], "h:", 2) == 0) return helper(argv[i] + 2);
    if (getpid() == 1 && argc == 1) { /* a real Linux's init (the recording): /proc, the console, the driver, power off */
        mkdir("/proc", 0755);
        mkdir("/dev", 0755);
        mount("proc", "/proc", "proc", 0, "");
        mount("devtmpfs", "/dev", "devtmpfs", 0, "");
        int c = open("/dev/console", O_RDWR);
        if (c >= 0) { dup2(c, 0); dup2(c, 1); dup2(c, 2); }
        {
            char b[16] = "?";
            int f = open("/proc/sys/fs/suid_dumpable", O_RDONLY);
            if (f >= 0) { long k = read(f, b, 15); b[k > 0 ? k : 0] = 0; close(f); }
            say("suid_dumpable %s", b);
        }
        char *iv[] = { "/bin/sid", "/t/sid", NULL };
        pid_t d = fork();
        if (d == 0) { mkdir("/t", 0777); execve("/bin/sid", iv, NULL); _exit(98); }
        int st = reap(d);
        say("sid: exit %d\n", st);
        sync();
        reboot(RB_POWER_OFF);
        return 0;
    }
    if (argc == 3 && strcmp(argv[1], "traced") == 0) {
        SELF = argv[0];
        snprintf(DIR, sizeof DIR, "%s", argv[2]);
        umask(022);
        mkdir(DIR, 0755);
        chmod(DIR, 0755);
        return traced_cases();
    }
    if (argc != 2) { say("usage: sid DIR | sid traced DIR | sid h:TAG\n"); return 2; }
    SELF = argv[0];
    snprintf(DIR, sizeof DIR, "%s", argv[1]);
    umask(022);
    mkdir(DIR, 0755);
    chmod(DIR, 0755);
    /* the files: owner 0 or 2000:3000, mode by the case */
    make("plain", 0755, 0, 0);
    make("u0", 04755, 0, 0);
    make("u2", 04755, 2000, 3000);
    make("g0", 02755, 0, 0);
    make("g2", 02755, 2000, 3000);
    make("gn", 02705, 2000, 3000);   /* set-group-ID without group-execute: no effect */
    make("ug", 06755, 2000, 3000);
    make("own", 04755, 1000, 1000);  /* a set-ID file owned by the actor: no change */
    make("c0", 00755, 0, 0);         /* chmod'ed to 4755 below, before it is run */
    make("ro", 04711, 2000, 3000);
    script("su", "plain", 04755, 2000, 3000); /* a script's own bits are ignored */
    script("ints", "u2", 00755, 0, 0);        /* its interpreter's bits are honoured */
    script("ints0", "u0", 00755, 0, 0);
    /* a nosuid mount: the same file there is not set-ID */
    char n[300], np[300];
    snprintf(n, sizeof n, "%s/n", DIR);
    mkdir(n, 0755);
    long m = rc(SYS_mount, (long)"tmpfs", (long)n, (long)"tmpfs", MS_NOSUID, (long)"mode=755");
    say("mount nosuid tmpfs: %ld\n", m);
    if (m == 0) {
        snprintf(np, sizeof np, "%s/n/u2", DIR);
        int r = copy_file(SELF, np, 0700);
        if (r == 0) { if (chown(np, 2000, 3000) != 0 || chmod(np, 04755) != 0) say("! nosuid copy: %d\n", errno); }
        else say("! nosuid copy: %d\n", r);
        snprintf(np, sizeof np, "%s/n/u0", DIR);
        r = copy_file(SELF, np, 0700);
        if (r == 0) { if (chown(np, 0, 0) != 0 || chmod(np, 04755) != 0) say("! nosuid copy: %d\n", errno); }
    }
    static const char *const NAMES[] = { "plain", "u0", "u2", "g0", "g2", "gn", "ug", "own", "ro", "su", "ints", "n/u2", "n/u0" };
    for (unsigned i = 0; i < sizeof NAMES / sizeof *NAMES; i++) {
        char q[300];
        snprintf(q, sizeof q, "%s/%s", DIR, NAMES[i]);
        say("file %s: %o %s\n", NAMES[i], mode_of(q), own_of(q));
    }
    static const struct kase cases[] = {
        /* tag            uid   grp  nnp  file */
        { "plain-root",   -1,   0,   0,  "plain" },
        { "plain-user",   1000, 0,   0,  "plain" },
        { "u0-root",      -1,   0,   0,  "u0" },
        { "u0-user",      1000, 0,   0,  "u0" },
        { "u2-root",      -1,   0,   0,  "u2" },
        { "u2-user",      1000, 0,   0,  "u2" },
        { "u2-user-nnp",  1000, 0,   1,  "u2" },
        { "u0-user-nnp",  1000, 0,   1,  "u0" },
        { "g0-user",      1000, 0,   0,  "g0" },
        { "g0-root",      -1,   0,   0,  "g0" },
        { "g2-user",      1000, 0,   0,  "g2" },
        { "g2-user-sup",  1000, 3000, 0, "g2" },
        { "g2-user-nnp",  1000, 0,   1,  "g2" },
        { "gn-user",      1000, 0,   0,  "gn" },
        { "gn-root",      -1,   0,   0,  "gn" },
        { "ug-user",      1000, 0,   0,  "ug" },
        { "ug-user-sup",  1000, 3000, 0, "ug" },
        { "ug-root",      -1,   0,   0,  "ug" },
        { "own-user",     1000, 0,   0,  "own" },
        { "ro-user",      1000, 0,   0,  "ro" },
        { "su-user",      1000, 0,   0,  "su" },
        { "ints-user",    1000, 0,   0,  "ints" },
        { "ints0-user",   1000, 0,   0,  "ints0" },
        { "ints-user-nnp", 1000, 0,  1,  "ints" },
        { "nosuid-u2",    1000, 0,   0,  "n/u2" },
        { "nosuid-u0",    1000, 0,   0,  "n/u0" },
        { "nosuid-u2-root", -1, 0,   0,  "n/u2" },
    };
    for (unsigned i = 0; i < sizeof cases / sizeof *cases; i++) run_case(&cases[i]);
    /* chmod then exec: the mode is read at the exec */
    {
        char p[300];
        snprintf(p, sizeof p, "%s/c0", DIR);
        static const struct kase c0 = { "c0-plain", 1000, 0, 0, "c0" };
        run_case(&c0);
        say("chown c0 2000:3000 %ld, chmod c0 4755 %ld\n", (long)chown(p, 2000, 3000), (long)chmod(p, 04755));
        static const struct kase c1 = { "c0-set", 1000, 0, 0, "c0" };
        run_case(&c1);
        say("chown c0 1000:1000 (clears the bit) %ld\n", (long)chown(p, 1000, 1000));
        static const struct kase c2 = { "c0-chowned", 1000, 0, 0, "c0" };
        run_case(&c2);
    }
    nnp_calls();
    say("sid: done\n");
    return 0;
}
