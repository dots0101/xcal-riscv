#!/usr/bin/env python3
"""Run the unchanged public exact-dot RTL on exactly the same residual ELFs."""
import hashlib,json,re,subprocess,time,zipfile
from pathlib import Path
from optimized_common import ROOT,sha

def main():
    build=ROOT/'build/ecosystem/residual_hardware';build.mkdir(parents=True,exist_ok=True)
    out=ROOT/'results/ecosystem';old=json.loads((ROOT/'results/polkadot/applications.json').read_text())
    for p,digest in old['sources'].items():assert sha(ROOT/p)==digest,('changed hardware comparator source',p)
    exe=ROOT/'build/polkadot_core/polka_core.exe'
    if not exe.exists():exe=exe.with_name('polka_core')
    rows=[];files=[]
    for name in ('1138_bus','thermal1','bcsstk18'):
        source=ROOT/f'build/ecosystem/residuals/{name}';elf=source/'native.elf';image=source/'native.hex'
        expected=(source/'oracle.bin').read_bytes();output=build/(name+'.bin');log=build/(name+'.log')
        cmd=[str(exe),f'+image={image}',f'+output={output}','+max_cycles=2000000000','+memory_wait=0']
        start=time.monotonic();r=subprocess.run(cmd,capture_output=True,text=True,timeout=3600)
        elapsed=time.monotonic()-start;log.write_text(r.stdout+r.stderr)
        assert r.returncode==0,(r.returncode,r.stdout,r.stderr)
        m=re.search(r'CORE_RESULT exit=(\d+) cycles=(\d+) instret=(\d+)',r.stdout)
        assert m and int(m[1])==0 and output.read_bytes()==expected
        rows.append({'matrix':name,'cycles':int(m[2]),'instructions':int(m[3]),'host_seconds':elapsed,
                     'elf_sha256':sha(elf),'output_sha256':sha(output),'all_values_match':True,'command':cmd})
        files.extend([output,log]);print('PUBLIC_HARDWARE_RESIDUAL_PASS',name,m[2],flush=True)
    archive=out/'residual_hardware.zip'
    with zipfile.ZipFile(archive,'w',zipfile.ZIP_DEFLATED,compresslevel=9) as z:
        for p in files:z.write(p,p.relative_to(ROOT).as_posix())
    result={'passed':True,'upstream':'fommil/polkadot','commit':'bc1fe724b2130e1dadb89dc9f3bf921e083f235f',
            'runs':rows,'sources':{**old['sources'],'tools/compare_residual_hardware.py':sha(Path(__file__))},
            'executable_sha256':sha(exe),'artifacts':{p.relative_to(ROOT).as_posix():sha(p) for p in files},'archive_sha256':sha(archive),
            'scope':'Identical native ELF, same original RV32IM core and memory. This residual kernel uses integer operations and CUSTOM-1 only; no scalar floating-point helper is executed.',
            'physical_evidence':'results/polkadot/physical.json; full CPU already exceeds ECP5-85F LUT capacity before adding scalar CVFPU',
            'special_value_evidence':'results/polkadot/oracle.json; finite-value comparison does not erase its recorded signaling-NaN flag discrepancies'}
    (out/'residual_hardware.json').write_text(json.dumps(result,indent=2)+'\n')
if __name__=='__main__':main()
