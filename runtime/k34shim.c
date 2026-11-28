/*
 * Minimal syscall shim for running modern musl/Alpine binaries on Linux < 3.17.
 * Tries real SYS_getrandom first; falls back to /dev/urandom only on ENOSYS.
 *
 * Build inside Alpine:
 *   gcc -shared -fPIC -O2 k34shim.c -o /lib/libk34shim.so
 */
#define _GNU_SOURCE
#include <errno.h>
#include <fcntl.h>
#include <sys/syscall.h>
#include <sys/types.h>
#include <unistd.h>

#ifndef SYS_getrandom
#if defined(__arm__)
#define SYS_getrandom 384
#elif defined(__aarch64__)
#define SYS_getrandom 278
#endif
#endif

ssize_t getrandom(void *buf, size_t buflen, unsigned int flags) {
#ifdef SYS_getrandom
    long ret = syscall(SYS_getrandom, buf, buflen, flags);
    if (ret >= 0 || errno != ENOSYS)
        return ret;
#endif
    int fd = open("/dev/urandom", O_RDONLY | O_CLOEXEC);
    if (fd < 0)
        return -1;
    size_t done = 0;
    while (done < buflen) {
        ssize_t n = read(fd, (char *)buf + done, buflen - done);
        if (n < 0) {
            if (errno == EINTR)
                continue;
            close(fd);
            return -1;
        }
        if (n == 0)
            break;
        done += (size_t)n;
    }
    close(fd);
    return (ssize_t)done;
}
