/* SPDX-License-Identifier: MIT
 * Newlib file/console allocation glue for the pinned official rv32emu ABI.
 * Numerical operations remain in Xcal, not host callbacks. rv32emu does not
 * implement fstat: return ENOSYS so newlib uses its normal stdio fallback.
 */
#include <errno.h>
#include <stddef.h>
#include <stdint.h>
#include <sys/stat.h>
#include <sys/types.h>

static long call3(long number, long x, long y, long z) {
    register long a0 __asm__("a0") = x, a1 __asm__("a1") = y, a2 __asm__("a2") = z;
    register long a7 __asm__("a7") = number;
    __asm__ volatile("ecall" : "+r"(a0) : "r"(a1), "r"(a2), "r"(a7) : "memory");
    /* This emulator returns -1, not Linux negative errno values. */
    if (a0 < 0)
        errno = EIO;
    return a0;
}
int _open(const char *name, int flags, int mode) {
    return (int)call3(1024, (long)name, flags, mode);
}
int _close(int fd) { return (int)call3(57, fd, 0, 0); }
ssize_t _read(int fd, void *buffer, size_t count) { return call3(63, fd, (long)buffer, count); }
ssize_t _write(int fd, const void *buffer, size_t count) {
    return call3(64, fd, (long)buffer, count);
}
off_t _lseek(int fd, off_t offset, int whence) { return call3(62, fd, offset, whence); }
int _fstat(int fd, struct stat *result) {
    (void)fd;
    (void)result;
    errno = ENOSYS;
    return -1;
}
int _isatty(int fd) {
    if (fd >= 0 && fd <= 2)
        return 1;
    errno = ENOTTY;
    return 0;
}
#ifdef XCAL_TRACK_HEAP
static size_t heap_high_water;
size_t xcal_heap_high_water(void) { return heap_high_water; }
#endif
void *_sbrk(ptrdiff_t increment) {
    extern char _end[];
    static uintptr_t current;
    if (!current)
        current = (uintptr_t)_end;
    const uintptr_t limit = 48u * 1024u * 1024u;
    uintptr_t previous = current;
    if (current > limit || (increment >= 0 && ((uintptr_t)increment > limit - current)) ||
        (increment < 0 && ((uintptr_t)(-(increment + 1)) + 1 > current - (uintptr_t)_end))) {
        errno = ENOMEM;
        return (void *)-1;
    }
    current += (uintptr_t)increment;
#ifdef XCAL_TRACK_HEAP
    size_t used = current - (uintptr_t)_end;
    if (used > heap_high_water)
        heap_high_water = used;
#endif
    return (void *)previous;
}
void _exit(int status) {
    call3(93, status, 0, 0);
    for (;;) {
    }
}
int _getpid(void) { return 1; }
int _kill(int pid, int signal) {
    (void)pid;
    (void)signal;
    errno = ENOSYS;
    return -1;
}
