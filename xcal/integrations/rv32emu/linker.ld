/* The official ELF loader initializes RAM and provides argc/argv on the stack. */
OUTPUT_ARCH(riscv)
ENTRY(_start)
PHDRS { code PT_LOAD FLAGS(5); data PT_LOAD FLAGS(6); }
SECTIONS {
  . = 0x10000;
  .text : { KEEP(*(.text.start)) *(.text .text.*) } :code
  .rodata : { *(.rodata .rodata.*) } :code
  . = ALIGN(4096);
  .data : { *(.data .data.*) } :data
  .sdata : { __global_pointer$ = . + 0x800; *(.sdata .sdata.*) } :data
  .bss : { *(.sbss .sbss.*) *(.bss .bss.*) *(COMMON) } :data
  . = ALIGN(16);
  _end = .;
}
