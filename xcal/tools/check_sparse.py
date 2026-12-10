#!/usr/bin/env python3
"""Verify full target solutions and archive/source consistency without SciPy."""
import hashlib,json,math,struct,zipfile
from fractions import Fraction
from pathlib import Path
ROOT=Path(__file__).resolve().parents[1]


def sha(data):return hashlib.sha256(data).hexdigest()


def check_sources(j):
    for p,want in j.get('sources',{}).items():assert sha((ROOT/p).read_bytes())==want,p


def main():
    out=ROOT/'results/sparse';build=ROOT/'build/sparse'
    validation=json.loads((out/'validation.json').read_text());assert validation['passed'];check_sources(validation)
    engineering=json.loads((out/'engineering.json').read_text());assert engineering['evaluation_completed'];check_sources(engineering)
    archive=out/engineering['archive']['file'];assert sha(archive.read_bytes())==engineering['archive']['sha256']
    with zipfile.ZipFile(archive) as z:
        for p,want in engineering['archive']['entries'].items():assert sha(z.read(p))==want,p
        host=z.read('1138_bus_xcal_ic0.mtx').decode().splitlines()
    host_values=[float(v) for line in host if not line.startswith('%') for v in line.split()][2:]
    for case in engineering['cases']:
        exact=[r for r in case['runs'] if r['method'].startswith('Xcal') and r['status']==0]
        assert exact and all(r['meets_rtol'] for r in exact)
    target_build=json.loads((out/'target_build.json').read_text());check_sources(target_build)
    fma_build=json.loads((out/'fma_build.json').read_text());check_sources(fma_build)
    target=json.loads((out/'target_execution.json').read_text());fma=json.loads((out/'fma_execution.json').read_text())
    raw=bytes.fromhex(target['stdout_hex']);other=bytes.fromhex(fma['stdout_hex'])
    n,status,iterations,reserved=struct.unpack_from('<4I',raw)
    residual=struct.unpack_from('<d',raw,16)[0];values=struct.unpack_from(f'<{n}d',raw,24)
    assert n==1138 and status==0 and iterations==151 and reserved==0 and len(raw)==24+8*n
    assert raw==other and raw[24:]==struct.pack(f'<{n}d',*host_values)
    for j,b in [(target,target_build),(fma,fma_build)]:
        assert j['passed'] and j['exit_code']==0 and j['elf_sha256']==b['elf_sha256']
        assert sha(bytes.fromhex(j['stdout_hex']))==j['stdout_sha256']
    # A compact, lossless artifact keeps the actual inputs, ELFs and complete
    # outputs. Source-only verification also works after local build cleanup.
    target_archive=out/'target_artifacts.zip'
    if (build/'1138_bus.xcsr').exists():
        files=['1138_bus.xcsr','sparse_data.h','xc_sparse_fma.c','1138_bus_ic0_native.elf',
               '1138_bus_ic0_fma_xsum.elf','target_solution.bin','fma_solution.bin']
        with zipfile.ZipFile(target_archive,'w',zipfile.ZIP_DEFLATED,compresslevel=9) as z:
            for p in files:z.write(build/p,p)
    with zipfile.ZipFile(target_archive) as z:
        data=z.read('1138_bus.xcsr');assert sha(data)==target_build['input']['data_sha256']==fma_build['input_sha256']
        assert sha(z.read('1138_bus_ic0_native.elf'))==target_build['elf_sha256']
        assert sha(z.read('1138_bus_ic0_fma_xsum.elf'))==fma_build['elf_sha256']
        assert sha(z.read('xc_sparse_fma.c'))==fma_build['generated_source_sha256']
        assert z.read('target_solution.bin')==z.read('fma_solution.bin')==raw
        entries={p:sha(z.read(p)) for p in z.namelist()}
    dim,nnz=struct.unpack_from('<II',data,8);assert dim==n
    ptr=struct.unpack_from(f'<{n+1}I',data,16);offset=16+4*(n+1)
    col=struct.unpack_from(f'<{nnz}I',data,offset);offset+=4*nnz
    val=struct.unpack_from(f'<{nnz}d',data,offset);offset+=8*nnz
    b=struct.unpack_from(f'<{n}d',data,offset);fx=[Fraction(v) for v in values]
    true_r=[float(Fraction(b[i])-sum((Fraction(val[k])*fx[col[k]] for k in range(ptr[i],ptr[i+1])),Fraction())) for i in range(n)]
    relative=math.hypot(*true_r)/math.hypot(*b);assert relative<=1e-8
    result={'passed':True,'complete_solution_values':n,'iterations':iterations,'host_and_target_solution_bit_match':True,
            'xacc_and_fma_complete_output_bit_match':True,'relative_true_residual_exact':relative,'reported_residual':residual,
            'xacc_cycles':target['cycles'],'fma_xsum_cycles':fma['cycles'],
            'archive':{'file':target_archive.name,'sha256':sha(target_archive.read_bytes()),'entries':entries},
            'sources':{'tools/check_sparse.py':sha(Path(__file__).read_bytes())},
            'boundary':'1138_bus uses benchmark b=ones; the 82654-dimensional thermal1 original RHS runs on the host, not the RTL processor.'}
    (out/'checked.json').write_text(json.dumps(result,indent=2)+'\n');print(json.dumps({k:v for k,v in result.items() if k!='archive'}))


if __name__=='__main__':main()
