#!/usr/bin/env python3
"""Recompile review ELFs and bind the executed binaries to packaged inputs.

This recompiles source; it does not run archived executables. Identical ELF
load segments link source inputs to the checked execution trace. GCC gives
assembly temporary objects random names in the non-loaded symbol string table,
so whole-file hashes need not match; every loaded byte and segment property must.
Use the pinned RISC-V compiler and the freshly built target math archive.
"""
import hashlib
import json
import os
from pathlib import Path
import subprocess
import struct
import sys
import zipfile

ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT/'results/review'
LABELS = ('test', 'solve', 'residual_1138_bus', 'residual_thermal1', 'residual_bcsstk18')


def sha(raw):
    return hashlib.sha256(raw).hexdigest()



def load_image(raw):
    """Fingerprint all bytes and metadata the ELF loader can expose to a CPU."""
    assert raw[:7] == b'\x7fELF\x01\x01\x01'
    h = struct.unpack_from('<16sHHIIIIIHHHHHH', raw)
    assert h[2] == 243 and h[9] == 32
    segments = []
    for i in range(h[10]):
        kind, offset, va, pa, size, memory, flags, alignment = struct.unpack_from(
            '<8I', raw, h[5] + i*h[9])
        if kind != 1:
            continue
        assert size <= memory and offset+size <= len(raw)
        segments.append({'address':va, 'physical_address':pa, 'size':size,
                         'memory_size':memory, 'flags':flags, 'alignment':alignment,
                         'sha256':sha(raw[offset:offset+size])})
    assert segments
    return {'entry':h[4], 'machine':h[2], 'flags':h[7], 'segments':segments}


def relocate(value):
    path = value.replace('\\', '/')
    at = path.rfind('/xcal/')
    prefix = '-I' if value.startswith('-I') else '-L' if value.startswith('-L') else ''
    return prefix + str(ROOT/path[at+6:]) if at >= 0 else value


def prepare_hardware_inputs(out):
    """Rebuild seven frozen native workloads from source for hardware comparisons."""
    subprocess.run([sys.executable, 'tools/build_math.py', '--target', 'rv32'],
                   cwd=ROOT, check=True)
    payload, runs = {}, []

    def inputs(relative):
        path = ROOT/relative
        receipt = json.loads(path.with_suffix('.json').read_text())
        expected = receipt.get('archive_sha256', receipt.get('sha256'))
        assert expected and sha(path.read_bytes()) == expected, relative
        with zipfile.ZipFile(path) as z:
            content = {name:z.read(name) for name in z.namelist()}
        entries = receipt.get('artifacts', receipt.get('entries', {}))
        for name, digest in entries.items():
            assert sha(content[name]) == digest, (relative, name)
        return receipt, content

    def restore(name, raw):
        path = (ROOT/name).resolve()
        assert path.is_relative_to((ROOT/'build').resolve()), name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(raw)
        payload[name] = raw

    def compile_one(label, row, content, elf, output):
        prefix = 'build/sparse/' if label == 'complete_1138' else str(Path(elf).parent).replace('\\','/')+'/'
        for name, raw in content.items():
            if name.startswith(prefix) and name.endswith(('.c', '.h')):
                restore(name, raw)
        expected = content[elf]
        assert sha(expected) == row['elf_sha256'], label
        command = [relocate(value) for value in row['build_command']]
        command[0] = os.environ.get('RISCV_CC', command[0])
        command = [str(ROOT/'build/libxc_math_rv32.a')
                   if value.endswith('libxc_math_rv32_current.a') else value
                   for value in command]
        (ROOT/elf).parent.mkdir(parents=True, exist_ok=True)
        result = subprocess.run(command, cwd=ROOT, check=True, capture_output=True)
        actual = (ROOT/elf).read_bytes()
        assert load_image(actual) == load_image(expected), ('Native load image differs', label)
        restore(output, content[output])
        payload[elf] = actual
        log = 'logs/'+label+'.log'
        payload[log] = result.stdout+result.stderr
        runs.append({'label':label, 'elf':elf, 'output':output,
                     'original_elf_sha256':sha(expected), 'elf_sha256':sha(actual),
                     'load_image':load_image(actual), 'command':command, 'log':log})
        print('NATIVE_WORKLOAD_REBUILT', label, flush=True)

    _, content = inputs('results/optimized/artifacts.zip')
    core = 'build/optimized/signfill/rv32_xcal_core.sv'
    restore(core, content[core])
    row = json.loads((ROOT/'results/optimized/1138_bus_signfill_wait0.json').read_text())
    base = 'build/optimized/applications/1138_bus_signfill_wait0'
    compile_one('complete_1138', row, content, base+'.elf', base+'.bin')
    certificates, certificate_content = inputs('results/ecosystem/certificates.zip')
    for matrix in ('1138_bus', 'thermal1', 'bcsstk18'):
        residuals, content = inputs('results/ecosystem/'+matrix+'_residuals.zip')
        row = next(value for value in residuals['runs'] if value['method'] == 'native')
        compile_one('residual_'+matrix, row, content, row['elf'], row['output'])
        row = next(value for value in certificates['runs']
                   if value['matrix'] == matrix and value['backend'] == 'native')
        compile_one('certificate_'+matrix, row, certificate_content, row['elf'], row['output'])
    out.mkdir(parents=True, exist_ok=True)
    paths = list((ROOT/'include').glob('*.h'))
    paths += [p for p in (ROOT/'src').iterdir() if p.suffix in ('.c','.S')]
    paths += [p for p in (ROOT/'vendor/musl-1.2.5').rglob('*') if p.is_file()]
    paths += [ROOT/name for name in ('tools/relink_review.py','tools/build_math.py',
              'build/math-rv32/build.json','build/libxc_math_rv32.a','examples/start.S',
              'examples/linker.ld','examples/large_linker.ld','examples/sparse_target.c',
              'examples/residual_bench.c','examples/certificate_bench.c')]
    source_hashes = {}
    for path in paths:
        name = path.relative_to(ROOT).as_posix()
        payload[name] = path.read_bytes()
        source_hashes[name] = sha(payload[name])
    path = out/'native_inputs.zip'
    with zipfile.ZipFile(path, 'w', zipfile.ZIP_DEFLATED) as z:
        for name, raw in sorted(payload.items()):
            z.writestr(name, raw)
    record = {'passed':True, 'runs':runs, 'sources':source_hashes, 'archive_sha256':sha(path.read_bytes()),
              'artifacts':{name:sha(raw) for name, raw in payload.items()},
              'boundary':'Each workload was compiled from current source and hash-pinned generated inputs. Every ELF load segment matches the measured control; archived programs were not executed.'}
    (out/'native_inputs.json').write_text(json.dumps(record, indent=2)+'\n')
    print('HARDWARE_INPUTS_PREPARED', out, flush=True)


def main():
    # Rebuild target math from its pinned vendored source as well.
    math_run = subprocess.run([sys.executable, 'tools/build_math.py', '--target', 'rv32'],
                              cwd=ROOT, check=True, capture_output=True)
    payload, rows = {'logs/math_build.log':math_run.stdout+math_run.stderr}, []
    for label in LABELS:
        report = json.loads((OUT/(label+'.json')).read_text())
        assert report['passed'], label
        base = ROOT/'build/review/competitors'/label
        base.mkdir(parents=True, exist_ok=True)
        archive = OUT/(label+'.zip')
        assert sha(archive.read_bytes()) == report['archive_sha256']
        originals = {}
        with zipfile.ZipFile(archive) as z:
            for row in report['runs']:
                member = f'build/review/competitors/{label}/{row["method"]}.elf'
                originals[row['method']] = z.read(member)
                assert sha(originals[row['method']]) == row['elf_sha256']
            for member in z.namelist():
                if member.startswith('build/review/competitors/'+label+'/') and member.endswith(('.c','.h')):
                    raw = z.read(member)
                    target = (ROOT/member).resolve()
                    assert target.is_relative_to(base.resolve()), member
                    target.write_bytes(raw)
                    payload[member] = raw
        command = [relocate(value) for value in report['runs'][0]['build_command']]
        command[0] = os.environ.get('RISCV_CC', command[0])
        flags = command[1:command.index('-DXCAL_BENCH_REDUCTION=6')]
        object_command = [command[0], *flags, '-fbuiltin', '-c', 'vendor/xsum/xsum.c', '-o', str(base/'xsum.o')]
        subprocess.run(object_command, cwd=ROOT, check=True, capture_output=True)
        for row in report['runs']:
            command = [relocate(value) for value in row['build_command']]
            command[0] = os.environ.get('RISCV_CC', command[0])
            run = subprocess.run(command, cwd=ROOT, check=True, capture_output=True)
            elf = Path(command[command.index('-o')+1])
            rebuilt = elf.read_bytes()
            identity = load_image(originals[row['method']])
            assert load_image(rebuilt) == identity, ('Recompiled load image differs', label, row['method'])
            rebuilt_key = f'rebuilt/{label}/{row["method"]}.elf'
            payload[rebuilt_key] = rebuilt
            key = f'logs/{label}_{row["method"]}.log'
            payload[key] = run.stdout + run.stderr
            rows.append({'label':label, 'method':row['method'], 'elf_sha256':row['elf_sha256'],
                         'relinked_sha256':sha(rebuilt), 'load_image':identity,
                         'rebuilt_elf':rebuilt_key, 'command':command, 'log':key})
            print('RELINK_MATCH', label, row['method'], flush=True)
    # Capture the numerical source/header set plus all generated numerical
    # inputs. Keeping this small superset also exposes later API changes.
    paths = list((ROOT/'include').glob('*.h'))
    paths += [p for p in (ROOT/'src').iterdir() if p.suffix in ('.c','.S')]
    paths += [p for p in (ROOT/'vendor/musl-1.2.5').rglob('*') if p.is_file()]
    paths += [ROOT/p for p in ('tools/build_math.py','build/math-rv32/build.json','examples/start.S','examples/large_linker.ld',
              'examples/sparse_target.c','examples/residual_bench.c',
              'vendor/xsum/xsum.c','vendor/xsum/xsum.h','build/libxc_math_rv32.a',
              'tools/fma_adapter.c','tools/fpe_adapter.c','tools/fpe_lazy_adapter.c',
              'tools/review_competitors.py','tools/relink_review.py')]
    for path in paths:
        payload[path.relative_to(ROOT).as_posix()] = path.read_bytes()
    archive = OUT/'relinked.zip'
    with zipfile.ZipFile(archive,'w',zipfile.ZIP_DEFLATED) as z:
        for path, raw in sorted(payload.items()):z.writestr(path,raw)
    compiler = Path(os.environ.get('RISCV_CC',rows[0]['command'][0]))
    record = {'passed':True,'runs':rows,'compiler_sha256':sha(compiler.read_bytes()),
              'compiler_version':subprocess.check_output([str(compiler),'--version'],text=True),
              'sources':{p:sha(raw) for p,raw in payload.items() if not p.startswith(('logs/','rebuilt/'))},
              'archive_sha256':sha(archive.read_bytes()),'artifacts':{p:sha(raw) for p,raw in payload.items()},
              'boundary':'Every rebuilt ELF has identical load segments, entry point and ELF flags to the executed artifact. Non-loaded symbol strings may contain different random GCC temporary filenames. Archived original and rebuilt ELFs allow independent comparison of every loaded byte.'}
    (OUT/'relinked.json').write_text(json.dumps(record,indent=2)+'\n')
    print('REVIEW_BINARIES_RELINKED',len(rows))


if __name__ == '__main__':
    main()
