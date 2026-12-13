/* SPDX-License-Identifier: MIT */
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
  _end = ALIGN(16);
  __heap_start = _end;
  __stack_top = 0x03f00000;
  ASSERT(_end < 0x03000000, "static data leaves no heap")
  /DISCARD/ : { *(.comment) *(.note*) *(.eh_frame*) }
}
