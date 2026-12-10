"""Shared clocked-RTL execution and receipts for scalar-FPU experiments."""
import hashlib,json,re,subprocess,time
from pathlib import Path
from test_core import elf_to_hex
ROOT=Path(__file__).resolve().parents[1]

def sha(path):return hashlib.sha256(path.read_bytes()).hexdigest()

def run_core(mode,elf,output,*,wait=0,limit=20000000000,timeout=2400):
    build=ROOT/f'build/optimized/{mode}'
    exe=build/'core.exe'
    if not exe.exists():exe=build/'core'
    metadata=json.loads((ROOT/f'results/optimized/{mode}_build.json').read_text())
    assert sha(exe)==metadata['sha256'],'Rebuild simulator: executable hash changed'
    for p,want in metadata['sources'].items():assert sha(ROOT/p)==want,('Rebuild simulator',p)
    image=output.with_suffix('.hex');meta=elf_to_hex(elf,image)
    cmd=[str(exe),f'+image={image}',f'+output={output}',f'+max_cycles={limit}',f'+memory_wait={wait}']
    start=time.perf_counter();r=subprocess.run(cmd,capture_output=True,text=True,timeout=timeout)
    elapsed=time.perf_counter()-start
    output.with_suffix('.log').write_text(r.stdout+r.stderr)
    if r.returncode:raise RuntimeError(r.stdout+r.stderr)
    m=re.search(r'CORE_RESULT exit=(\d+) cycles=(\d+) instret=(\d+) ecalls=(\d+)',r.stdout)
    assert m and int(m[1])==0,r.stdout
    return {'passed':True,'mode':mode,**meta,'command':cmd,'cycles':int(m[2]),
      'retired_instructions':int(m[3]),'ecalls':int(m[4]),'memory_wait':wait,
      'simulation_host_seconds':elapsed,'stdout_size_bytes':output.stat().st_size,
      'stdout_sha256':sha(output),'simulator_sha256':sha(exe)}
