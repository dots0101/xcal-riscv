"""Read RV32 load images and create clocked-CPU memory files."""

import hashlib
import struct


def elf_to_hex(elf, out):
    data = elf.read_bytes()
    if data[:7] != b"\x7fELF\x01\x01\x01":
        raise ValueError("Require little-endian ELF32")
    h = struct.unpack_from("<16sHHIIIIIHHHHHH", data)
    if h[2] != 243:
        raise ValueError("Not a RISC-V ELF")
    if h[4] != 0x10000:
        raise ValueError(f"Entry {h[4]:#x} differs from reset PC 0x10000")
    words = {}
    for i in range(h[10]):
        kind, offset, vaddr, paddr, filesz, memsz, flags, align = struct.unpack_from(
            "<IIIIIIII", data, h[5] + i * h[9]
        )
        if kind != 1:
            continue
        if filesz > memsz or vaddr + memsz > 16 * 1024 * 1024 or offset + filesz > len(data):
            raise ValueError("Invalid/out-of-memory ELF segment")
        for j, b in enumerate(data[offset : offset + filesz]):
            address = vaddr + j
            idx = address >> 2
            shift = (address & 3) * 8
            words[idx] = (words.get(idx, 0) & ~(255 << shift)) | (b << shift)
    with out.open("w") as f:
        last = -2
        for address, value in sorted(words.items()):
            if address != last + 1:
                f.write(f"@{address:08x}\n")
            f.write(f"{value:08x}\n")
            last = address
    return {
        "elf_sha256": hashlib.sha256(data).hexdigest(),
        "loaded_words": len(words),
        "entry": h[4],
    }
