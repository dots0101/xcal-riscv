/* SPDX-License-Identifier: MIT */
/* ELF32 wire layouts; no operating-system library dependency. */
#ifndef XCAL_ELF32_PORTABLE_H
#define XCAL_ELF32_PORTABLE_H
#include <stdint.h>
#define ELFMAG "\177ELF"
#define SELFMAG 4
#define EI_CLASS 4
#define EI_DATA 5
#define ELFCLASS32 1
#define ELFDATA2LSB 1
#define EM_RISCV 243
#define PT_LOAD 1
typedef struct {unsigned char e_ident[16];uint16_t e_type,e_machine;uint32_t e_version,
 e_entry,e_phoff,e_shoff,e_flags;uint16_t e_ehsize,e_phentsize,e_phnum,e_shentsize,e_shnum,e_shstrndx;} Elf32_Ehdr;
typedef struct {uint32_t p_type,p_offset,p_vaddr,p_paddr,p_filesz,p_memsz,p_flags,p_align;} Elf32_Phdr;
_Static_assert(sizeof(Elf32_Ehdr)==52,"ELF header layout");
_Static_assert(sizeof(Elf32_Phdr)==32,"ELF segment layout");
#endif
