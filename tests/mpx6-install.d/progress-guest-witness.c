/* Disposable guest harness for the apply-progress row: take the plan's
 * token from a dry run, then hand it to the row's program. */
#define _POSIX_C_SOURCE 200809L
#include <fcntl.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <sys/wait.h>
#include <unistd.h>

static int invoke(char *const args[], int capture)
{
    pid_t kid = fork();
    if (kid < 0) { perror("fork"); return 125; }
    if (kid == 0) {
        if (capture >= 0 && dup2(capture, STDOUT_FILENO) < 0) _exit(125);
        execv(args[0], args);
        perror("execv");
        _exit(127);
    }
    int status;
    if (waitpid(kid, &status, 0) != kid || !WIFEXITED(status)) return 125;
    return WEXITSTATUS(status);
}

int main(void)
{
    const char path[] = "/tmp/progress-plan";
    const char prefix[] = "confirmation ";
    int fd = open(path, O_WRONLY | O_CREAT | O_EXCL | O_CLOEXEC, 0600);
    if (fd < 0) { perror(path); return 125; }
    char *dry[] = {"/bin/pax-install", "--dry-run", "--target", "vda", "--seed", "transcript",
                   "--user", "pax", "--games", "no", "--source", "/source", "--payload", "/payload", NULL};
    int planned = invoke(dry, fd);
    close(fd);
    printf("PROGRESS-DRYRUN-EXIT-%d\n", planned);
    if (planned != 0) return planned;
    FILE *f = fopen(path, "r");
    if (!f) { perror(path); return 125; }
    char *line = NULL, *token = NULL;
    size_t capacity = 0;
    ssize_t n;
    while ((n = getline(&line, &capacity, f)) > 0) {
        if (strncmp(line, prefix, sizeof(prefix)-1) == 0) {
            if (token || n < 2 || line[n-1] != '\n') return 125;
            line[n-1] = 0;
            token = strdup(line + sizeof(prefix)-1);
            if (!token) return 125;
        }
    }
    free(line);
    if (ferror(f) || fclose(f) != 0 || fflush(stdout) != 0 || !token) return 125;
    /* One process an apply: what a run holds is given back before the next. */
    static const char *const cases[] = {"prior", "quiet", "whole", "cut", "broken"};
    int result = 0;
    for (size_t i = 0; i < sizeof(cases) / sizeof(*cases) && result == 0; i++) {
        char *args[] = {"/bin/pax-progress", "--case", (char *)cases[i], "--confirm", token, NULL};
        if (fflush(stdout) != 0) return 125;
        result = invoke(args, -1);
    }
    printf("PROGRESS-EXIT-%d\n", result);
    free(token);
    return result;
}
