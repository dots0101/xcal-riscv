/* SPDX-License-Identifier: MIT
 * Pinned rv32emu internal I/O interface. No instruction decoder is patched.
 * The interpreter executes RV32 code; MMIO accesses clock the real peripheral.
 * Its instruction counter and the device clocks are separate measurements.
 */
#include "riscv_private.h"
#include "log.h"
#include <inttypes.h>
#include <stdio.h>
#include <stdlib.h>
#include <unistd.h>
#if HAVE_MMAP
#include <sys/mman.h>
#endif

#if defined(__MSYS__)
/* MSYS2 MAP_NORESERVE needs its own fault handler, which conflicts with the
 * emulator's guest paging handler. Commit host arenas eagerly. The linker's
 * wrapper leaves every upstream source byte unchanged. */
void *__real_mmap(void *,size_t,int,int,int,off_t);
void *__wrap_mmap(void *,size_t,int,int,int,off_t);
void *__wrap_mmap(void *address,size_t size,int protection,int flags,int fd,off_t offset)
{
    return __real_mmap(address,size,protection,flags & ~MAP_NORESERVE,fd,offset);
}
#endif

void xcal_bus_init(unsigned seed);
uint32_t xcal_bus_read(uint32_t addr);
void xcal_bus_write(uint32_t addr, uint32_t value, unsigned strobe);
void xcal_bus_report(void);
static riscv_io_t original;

static int is_device(uint32_t addr) { return (addr & ~63u) == 0x60000000u; }
static uint32_t read_word(riscv_t *rv, uint32_t addr)
{
    return is_device(addr) ? xcal_bus_read(addr) : original.mem_read_w(rv, addr);
}
static uint16_t read_half(riscv_t *rv, uint32_t addr)
{
    return is_device(addr) ? (uint16_t)(xcal_bus_read(addr & ~3u) >> (8*(addr&3)))
                           : original.mem_read_s(rv, addr);
}
static uint8_t read_byte(riscv_t *rv, uint32_t addr)
{
    return is_device(addr) ? (uint8_t)(xcal_bus_read(addr & ~3u) >> (8*(addr&3)))
                           : original.mem_read_b(rv, addr);
}
static void write_word(riscv_t *rv, uint32_t addr, uint32_t value)
{
    if (is_device(addr)) xcal_bus_write(addr, value, 15);
    else original.mem_write_w(rv, addr, value);
}
static void write_half(riscv_t *rv, uint32_t addr, uint16_t value)
{
    if (is_device(addr)) xcal_bus_write(addr & ~3u, (uint32_t)value << (8*(addr&3)), 3u << (addr&3));
    else original.mem_write_s(rv, addr, value);
}
static void write_byte(riscv_t *rv, uint32_t addr, uint8_t value)
{
    if (is_device(addr)) xcal_bus_write(addr & ~3u, (uint32_t)value << (8*(addr&3)), 1u << (addr&3));
    else original.mem_write_b(rv, addr, value);
}
int main(int argc, char **argv)
{
    if (argc < 2) { fprintf(stderr, "Usage: xcal-rv32 program.elf [guest arguments]\n"); return 2; }
    vm_attr_t attr = {
        .mem_size = 64u*1024u*1024u, .stack_size = 1024u*1024u,
        .args_offset_size = 4096, .argc = argc-1, .argv = argv+1,
        .log_level = LOG_ERROR, .cycle_per_step = 100000,
        .fd_stdin = STDIN_FILENO, .fd_stdout = STDOUT_FILENO, .fd_stderr = STDERR_FILENO,
    };
    attr.data.user.elf_program = argv[1];
    int trace = getenv("XCAL_TRACE") != NULL;
    if (trace) fprintf(stderr, "Loading ELF\n");
    /* Eager guest RAM avoids signal-driven demand paging across the MSYS2
     * runtime and Verilator C++ host. It changes host allocation only, not
     * the guest address space or the instruction/memory implementation.
     */
    attr.mem = memory_new(attr.mem_size);
    if (!attr.mem) return 2;
#if HAVE_MMAP
    if (mprotect(attr.mem->mem_base, attr.mem_size, PROT_READ|PROT_WRITE)) {
        perror("guest RAM mprotect"); memory_delete(attr.mem); return 2;
    }
#endif
    if (trace) fprintf(stderr, "Guest RAM ready\n");
    riscv_t *rv = rv_create(&attr);
    if (!rv) { fprintf(stderr, "Cannot load RV32 ELF\n"); return 2; }
    const char *seed = getenv("XCAL_BUS_SEED");
    if (trace) fprintf(stderr, "Initializing RTL\n");
    xcal_bus_init(seed ? (unsigned)strtoul(seed, NULL, 0) : 0);
    original = rv->io;
    rv->io.mem_read_w = read_word; rv->io.mem_read_s = read_half; rv->io.mem_read_b = read_byte;
    rv->io.mem_write_w = write_word; rv->io.mem_write_s = write_half; rv->io.mem_write_b = write_byte;
    if (trace) fprintf(stderr, "Executing pc=%08x\n", rv->PC);
    while (!rv->halt) {
        rv_step(rv);
        if (trace) fprintf(stderr, "pc=%08x instructions=%" PRIu64 "\n",rv->PC,rv->csr_cycle);
    }
    fprintf(stderr, "XCAL_RV32 exit=%d instructions=%" PRIu64 "\n", attr.exit_code, rv->csr_cycle);
    xcal_bus_report();
    rv_delete(rv);
    return attr.exit_code;
}
