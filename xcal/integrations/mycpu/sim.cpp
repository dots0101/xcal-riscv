// SPDX-License-Identifier: MIT
// Clocked MyCPU T4. The host supplies memory and file/console devices only.
#include "Vcore.h"
#include "verilated.h"
#include <array>
#include <cstdint>
#include <cstdio>
#include <cstring>
#include <deque>
#include <fstream>
#include <fcntl.h>
#ifdef _WIN32
#include <io.h>
#else
#include <unistd.h>
#endif
#include <stdexcept>
#include <string>
#include <vector>

namespace {
constexpr uint32_t ram_bytes = 64u << 20;
constexpr uint32_t stack_top = 0x03f00000;
constexpr uint32_t mailbox_base = 0x10002000;

class Memory {
  public:
    std::vector<uint8_t> bytes = std::vector<uint8_t>(ram_bytes);
    bool contains(uint32_t address, uint32_t count) const {
        return address <= ram_bytes && count <= ram_bytes - address;
    }
    uint32_t word(uint32_t address) const {
        uint32_t value;
        std::memcpy(&value, bytes.data() + address, sizeof(value));
        return value;
    }
    void word(uint32_t address, uint32_t value) {
        std::memcpy(bytes.data() + address, &value, sizeof(value));
    }
    void load(const std::string &path) {
        std::ifstream input(path, std::ios::binary);
        if (!input) throw std::runtime_error("cannot open target image: " + path);
        std::array<uint8_t, 52> header{};
        input.read(reinterpret_cast<char *>(header.data()), header.size());
        if (input.gcount() >= 4 && std::memcmp(header.data(), "\177ELF", 4) == 0) {
            auto u16 = [](const uint8_t *p) { return uint16_t(p[0] | (p[1] << 8)); };
            auto u32 = [](const uint8_t *p) {
                return uint32_t(p[0]) | (uint32_t(p[1]) << 8) |
                       (uint32_t(p[2]) << 16) | (uint32_t(p[3]) << 24);
            };
            if (input.gcount() != 52 || header[4] != 1 || header[5] != 1 ||
                u16(header.data() + 18) != 243 || u32(header.data() + 24) != 0x10000)
                throw std::runtime_error("expected RV32 little-endian ELF with entry 0x10000");
            const uint32_t table = u32(header.data() + 28);
            const uint16_t size = u16(header.data() + 42), count = u16(header.data() + 44);
            if (size < 32) throw std::runtime_error("invalid ELF program header size");
            for (unsigned i = 0; i < count; ++i) {
                std::array<uint8_t, 32> segment{};
                input.seekg(uint64_t(table) + uint64_t(i) * size);
                input.read(reinterpret_cast<char *>(segment.data()), segment.size());
                if (!input) throw std::runtime_error("truncated ELF program headers");
                if (u32(segment.data()) != 1) continue;
                const uint32_t offset = u32(segment.data() + 4);
                const uint32_t address = u32(segment.data() + 8);
                const uint32_t file_size = u32(segment.data() + 16);
                const uint32_t memory_size = u32(segment.data() + 20);
                if (file_size > memory_size || !contains(address, memory_size))
                    throw std::runtime_error("ELF segment exceeds target RAM");
                input.seekg(offset);
                input.read(reinterpret_cast<char *>(bytes.data() + address), file_size);
                if (!input) throw std::runtime_error("truncated ELF segment");
            }
        } else {
            input.clear(); input.seekg(0);
            std::string token;
            uint64_t address = 0;
            while (input >> token) {
                if (token[0] == '@') address = std::stoull(token.substr(1), nullptr, 16) * 4;
                else {
                    if (address + 4 > ram_bytes) throw std::runtime_error("hex image exceeds target RAM");
                    word(uint32_t(address), uint32_t(std::stoull(token, nullptr, 16)));
                    address += 4;
                }
            }
        }
    }
    void arguments(const std::vector<std::string> &args) {
        uint32_t text = stack_top + uint32_t(args.size() + 2) * 4;
        if (text < stack_top || text > ram_bytes) throw std::runtime_error("too many target arguments");
        word(stack_top, uint32_t(args.size()));
        for (size_t i = 0; i < args.size(); ++i) {
            if (args[i].size() >= ram_bytes || !contains(text, uint32_t(args[i].size() + 1)))
                throw std::runtime_error("target arguments exceed RAM");
            word(stack_top + uint32_t(i + 1) * 4, text);
            std::memcpy(bytes.data() + text, args[i].c_str(), args[i].size() + 1);
            text += uint32_t(args[i].size() + 1);
        }
        word(stack_top + uint32_t(args.size() + 1) * 4, 0);
    }
};

class Devices {
    Memory &memory;
    std::vector<FILE *> files;
    std::array<uint32_t, 8> mailbox{};
    uint64_t cycle = 0, interrupt_at = UINT64_MAX;
    bool owns_output;
    uint32_t syscall() {
        const uint32_t a = mailbox[0], b = mailbox[1], c = mailbox[2];
        ++calls;
        switch (mailbox[3]) {
        case 93: exited = true; exit_code = a; return 0;
        case 64:
        case 63: {
            if (a >= files.size() || !files[a] || !memory.contains(b, c)) return uint32_t(-1);
            size_t moved = mailbox[3] == 64 ? std::fwrite(memory.bytes.data() + b, 1, c, files[a])
                                           : std::fread(memory.bytes.data() + b, 1, c, files[a]);
            return std::ferror(files[a]) ? uint32_t(-1) : uint32_t(moved);
        }
        case 1024: {
            if (a >= ram_bytes) return uint32_t(-1);
            const char *name = reinterpret_cast<const char *>(memory.bytes.data() + a);
            if (!std::memchr(name, 0, ram_bytes - a)) return uint32_t(-1);
            // Translate Newlib's flags; their values differ from host POSIX/CRT.
            if ((b & ~0xe0bu) || (b & 3) == 3) return uint32_t(-1);
            int flags = (b & 3) == 0 ? O_RDONLY : (b & 3) == 1 ? O_WRONLY : O_RDWR;
            if (b & 8) flags |= O_APPEND;
            if (b & 0x200) flags |= O_CREAT;
            if (b & 0x400) flags |= O_TRUNC;
            if (b & 0x800) flags |= O_EXCL;
            const char *mode = (b & 3) == 0 ? "rb" : (b & 3) == 1 ? "wb" : "r+b";
#ifdef _WIN32
            int fd = ::_open(name, flags | O_BINARY, 0600);
            FILE *file = fd < 0 ? nullptr : ::_fdopen(fd, mode);
            if (!file && fd >= 0) ::_close(fd);
#else
            int fd = ::open(name, flags, c & 0777);
            FILE *file = fd < 0 ? nullptr : ::fdopen(fd, mode);
            if (!file && fd >= 0) ::close(fd);
#endif
            if (!file) return uint32_t(-1);
            for (size_t fd = 3; fd < files.size(); ++fd)
                if (!files[fd]) { files[fd] = file; return uint32_t(fd); }
            files.push_back(file);
            return uint32_t(files.size() - 1);
        }
        case 57:
            if (a < 3 || a >= files.size() || !files[a]) return uint32_t(-1);
            { const int status = std::fclose(files[a]); files[a] = nullptr; return uint32_t(status); }
        case 62:
            if (a >= files.size() || !files[a] || c > 2 ||
                std::fseek(files[a], int32_t(b), int(c))) return uint32_t(-1);
            return uint32_t(std::ftell(files[a]));
        default: throw std::runtime_error("unsupported target syscall: " + std::to_string(mailbox[3]));
        }
    }
  public:
    bool exited = false;
    uint32_t exit_code = 0;
    uint64_t calls = 0;
    bool interrupt(uint64_t now) {
        cycle = now;
        return now >= interrupt_at;
    }
    Devices(Memory &m, const std::string &output) : memory(m), owns_output(!output.empty()) {
#ifdef _WIN32
        ::_setmode(::_fileno(stdin), O_BINARY);
        ::_setmode(::_fileno(stdout), O_BINARY);
#endif
        FILE *out = owns_output ? std::fopen(output.c_str(), "wb") : stdout;
        if (!out) throw std::runtime_error("cannot open target output");
        files = {stdin, out, stderr};
    }
    ~Devices() {
        for (size_t i = 3; i < files.size(); ++i) if (files[i]) std::fclose(files[i]);
        if (owns_output) std::fclose(files[1]);
    }
    uint32_t access(uint32_t address, uint32_t data, unsigned strobes, bool &error) {
        if (memory.contains(address, 4)) {
            for (unsigned byte = 0; byte < 4; ++byte)
                if (strobes & (1u << byte)) memory.bytes[address + byte] = uint8_t(data >> (byte * 8));
            return memory.word(address);
        }
        if (address >= mailbox_base && address < mailbox_base + 32 && !(address & 3)) {
            const unsigned index = (address - mailbox_base) / 4;
            if (strobes) {
                if (strobes != 15) { error = true; return 0; }
                mailbox[index] = data;
                if (index == 3) mailbox[0] = syscall();
                // Test device: assert MEIP after N cycles; zero acknowledges it.
                if (index == 7) interrupt_at = data ? cycle + data : UINT64_MAX;
                if (index == 6)
                    throw std::runtime_error("target trap cause=" + std::to_string(mailbox[4]) +
                        " pc=" + std::to_string(mailbox[5]) + " tval=" + std::to_string(mailbox[6]));
            }
            return mailbox[index];
        }
        error = true;
        return 0;
    }
};

struct Response { uint64_t at; uint32_t value; bool error; };
struct Request { uint64_t at; uint32_t address, value; unsigned strobes; };
} // namespace

int main(int argc, char **argv) try {
    std::string image, output;
    std::vector<std::string> arguments;
    uint64_t limit = 4000000000ULL;
    unsigned latency = 0;
    for (int i = 1; i < argc; ++i) {
        const std::string arg = argv[i];
        if (arg.rfind("+image=", 0) == 0) image = arg.substr(7);
        else if (arg.rfind("+output=", 0) == 0) output = arg.substr(8);
        else if (arg.rfind("+max_cycles=", 0) == 0) limit = std::stoull(arg.substr(12));
        else if (arg.rfind("+memory_wait=", 0) == 0) latency = std::stoul(arg.substr(13));
        else if (arg.rfind("+arg=", 0) == 0) arguments.push_back(arg.substr(5));
        else if (arg == "+reset_state=-1") {} // RAM is initialized by the image loader.
        else if (image.empty() && !arg.empty() && arg[0] != '+') image = arg;
        else if (!arg.empty() && arg[0] != '+') arguments.push_back(arg);
        else throw std::runtime_error("unsupported simulator option: " + arg);
    }
    if (image.empty()) throw std::runtime_error("provide a target ELF or +image=<hex>");
    arguments.insert(arguments.begin(), image);
    Memory memory;
    memory.load(image); memory.arguments(arguments);
    Devices devices(memory, output);
    VerilatedContext context;
    context.commandArgs(argc, argv);
    Vcore core(&context);
    core.clock = 0; core.reset = 1;
    core.io_irq_msip = core.io_irq_mtip = core.io_irq_meip = 0;
    core.io_irq_time = 0;
    core.io_imem_req_ready = core.io_dmem_req_ready = 0;
    core.io_imem_resp_valid = core.io_dmem_resp_valid = 0;
    core.io_imem_resp_bits_rdata = core.io_dmem_resp_bits_rdata = 0;
    core.io_imem_resp_bits_error = core.io_dmem_resp_bits_error = 0;
    core.eval();
    for (unsigned i = 0; i < 3; ++i) {
        core.clock = 1; core.eval(); core.clock = 0; core.eval();
    }
    core.reset = 0;
    std::deque<Response> instruction;
    std::deque<Request> data;
    uint64_t retired = 0, traps = 0;
    std::array<uint64_t, 8> operations{};
    for (uint64_t cycles = 0; cycles < limit; ++cycles) {
        core.io_irq_time = cycles;
        core.io_irq_meip = devices.interrupt(cycles);
        core.io_imem_resp_valid = core.io_dmem_resp_valid = 0;
        core.io_imem_req_ready = instruction.size() < 4;
        core.io_dmem_req_ready = data.empty();
        core.eval();
        if (core.io_imem_req_valid && core.io_imem_req_ready) {
            const uint32_t address = core.io_imem_req_bits_addr;
            const bool error = (address & 3) || !memory.contains(address, 4);
            instruction.push_back({cycles + latency, error ? 0 : memory.word(address), error});
        }
        if (core.io_dmem_req_valid && core.io_dmem_req_ready)
            data.push_back({cycles + latency, core.io_dmem_req_bits_addr,
                            core.io_dmem_req_bits_wdata, core.io_dmem_req_bits_wstrb});
        if (!instruction.empty() && instruction.front().at <= cycles) {
            const auto r = instruction.front(); instruction.pop_front();
            core.io_imem_resp_valid = 1;
            core.io_imem_resp_bits_rdata = r.value;
            core.io_imem_resp_bits_error = r.error;
        }
        if (!data.empty() && data.front().at <= cycles) {
            const auto r = data.front(); data.pop_front();
            bool error = false;
            core.io_dmem_resp_bits_rdata = devices.access(r.address, r.value, r.strobes, error);
            core.io_dmem_resp_bits_error = error;
            core.io_dmem_resp_valid = 1;
        }
        core.eval();
        if (core.io_retire_valid) {
            if (core.io_retire_bits_trap) ++traps;
            else {
                ++retired;
                const uint32_t inst = core.io_retire_bits_inst;
                if ((inst & 127) == 0x2b) ++operations[(inst >> 12) & 7];
            }
        }
        core.clock = 1; core.eval();
        core.clock = 0; core.eval();
        if (devices.exited) {
            FILE *report = output.empty() ? stderr : stdout;
            std::fprintf(report, "CORE_RESULT exit=%u cycles=%llu instret=%llu ecalls=%llu traps=%llu",
                devices.exit_code, static_cast<unsigned long long>(cycles + 1),
                static_cast<unsigned long long>(retired), static_cast<unsigned long long>(devices.calls),
                static_cast<unsigned long long>(traps));
            for (unsigned i = 0; i < operations.size(); ++i)
                std::fprintf(report, " xacc%u=%llu", i, static_cast<unsigned long long>(operations[i]));
            std::fputc('\n', report);
            core.final();
            return devices.exit_code == 0 ? 0 : 1;
        }
    }
    throw std::runtime_error("target exceeded cycle limit");
} catch (const std::exception &error) {
    std::fprintf(stderr, "MYCPU_ERROR %s\n", error.what());
    return 2;
}
