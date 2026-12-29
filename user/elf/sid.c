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
 *                 below). Cases that need a second system's help (a
 *                 traced exec, an attach after a set-ID exec) are not here yet
 *                 (the kernel's traced-exec hook is not done): tests/mpx5-sudo prints their SKIPs.
 *   sid sudo      the sudo rows (user/sudo): each runs /bin/sudo as an
 *                 actor with a small environment, and prints its command
 *                 line, what it wrote and its exit status; then the log
 *   sid sudotext  sudo's rows with words that are not ASCII and words that
 *                 hold a newline, a directory whose name holds one, and a
 *                 policy whose comments are not ASCII; then the log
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

static void sudo_log(void)
{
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

/* Text as people write it: every row's words reach the command and the log. */
static void sudo_text_rows(void)
{
    mkdir("/var", 0755); mkdir("/var/log", 0700); mkdir("/t/a\nb", 0755);
    put_file("/t/caf\303\251.txt", "bonjour\n", 0644, 0, 0);
    static char *t1[] = { "/bin/cat", "/t/caf\303\251.txt", NULL };
    static char *t2[] = { "/bin/sid", "h:\303\251 b", "x\ny", NULL };
    static char *t3[] = { "-s", "/bin/cat", "/t/caf\303\251.txt", NULL };
    static char *t4[] = { "-s", "/bin/sid", "h:a\nforged", NULL };
    static char *t5[] = { "-\303\251", NULL };
    static char *t6[] = { "/bin/sid", "h:cwd", NULL };
    static char *t7[] = { "/bin/sid", "h:comment", NULL };
    sudo_row(1000, 0, t1);
    sudo_row(1000, 0, t2);
    sudo_row(1000, 0, t3);
    sudo_row(1000, 0, t4);
    sudo_row(1000, 0, t5);
    if (chdir("/t/a\nb") != 0) say("! chdir: %d\n", errno);
    sudo_row(1000, 0, t6);
    if (chdir("/") != 0) say("! chdir /: %d\n", errno);
    put_file("/etc/sudoers.d/accents", "# r\303\250gles de Ren\303\251\n#\303\251t\303\251\n", 0440, 0, 0);
    sudo_row(1000, 0, t7);
    /* the same text, given to su and passwd, and as su's PATH */
    static char *t8[] = { "/bin/su", "-\303\251", NULL };
    static char *t9[] = { "/bin/passwd", "-\303\251", NULL };
    static char *t10[] = { "/bin/su", "-", "pax", "-c", "echo $PATH", NULL };
    sudo_row(1000, 0, t8);
    sudo_row(1000, 0, t9);
    sudo_row(1000, 0, t10);
    sudo_log();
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
    sudo_log();
}

int main(int argc, char **argv)
{
    if (argc == 2 && strcmp(argv[1], "sudo") == 0) { sudo_rows(); return 0; }
    if (argc == 2 && strcmp(argv[1], "sudotext") == 0) { sudo_text_rows(); return 0; }
    if (argc >= 2 && strcmp(argv[1], "env") == 0) {
        for (int i = 0; i < argc; i++) say("argv[%d]=%s\n", i, argv[i]);
        for (char **e = environ; *e; e++) say("env %s\n", *e);
        return helper("env");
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
    if (argc != 2) { say("usage: sid DIR | sid h:TAG\n"); return 2; }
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
