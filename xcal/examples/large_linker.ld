/* SPDX-License-Identifier: MIT
 * Same 16 MiB RAM as the timing harness; reserve its last MiB for the stack.
 */
ENTRY(_start)
SECTIONS {
  . = 0x10000;
  .text : { *(.text.start) *(.text .text.*) }
  . = ALIGN(16);
  .rodata : { *(.rodata .rodata.*) }
  . = ALIGN(16);
  .data : { *(.data .data.*) }
  .sdata : { __global_pointer$ = . + 0x800; *(.sdata .sdata.*) }
  . = ALIGN(16);
  .bss : { *(.sbss .sbss.*) *(.bss .bss.*) *(COMMON) }
  __heap_start = ALIGN(16);
  ASSERT(__heap_start < 0x00f00000, "Data overlaps reserved stack")
  .stack 0x00f00000 (NOLOAD) : { . += 0x00100000; }
  __stack_top = 0x01000000;
  /DISCARD/ : { *(.comment) *(.note*) *(.eh_frame*) }
}
