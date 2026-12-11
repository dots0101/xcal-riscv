#!/usr/bin/env python3
# SPDX-License-Identifier: MIT
import argparse,hashlib,json,math,os,subprocess,time
from pathlib import Path
import mpmath as mp
ROOT=Path(__file__).resolve().parents[1];V=ROOT/'vendor/libbf-2025-06-03'
REUSE_EXECUTIONS=False
def run(cmd,timeout=120):
 t=time.perf_counter();p=subprocess.run([str(x) for x in cmd],stdout=subprocess.PIPE,stderr=subprocess.PIPE,text=True,timeout=timeout)
 if p.returncode:raise RuntimeError(str(cmd)+'\n'+p.stdout+'\n'+p.stderr)
 return p.stdout,time.perf_counter()-t

def build_suite(target,p=128,regression=False):
 host=target=='host';native=target=='rv32-xcal';cc='cc' if host else 'riscv64-unknown-elf-gcc';out=ROOT/'build'/('mp-'+target)/(('mp_regressions_' if regression else 'mp_suite_')+str(p)+('' if host else '.elf'))
 flags=['-O2','-fno-builtin','-ffp-contract=off','-fno-stack-protector','-U__SIZEOF_INT128__','-I'+str(ROOT/'include'),'-I'+str(V),'-DXC_MP_BITS='+str(p)]
 if regression:flags+=['-DXC_MP_REGRESSIONS_ONLY=1']
 if host:cmd=[cc,*flags,ROOT/'tests/mp_suite.c',ROOT/'build/libxc_mp.a','-Wl,--gc-sections','-o',out]
 else:cmd=[cc,*flags,'-march=rv32im','-mabi=ilp32','-ffreestanding','-nostdlib','-static','-Wl,-T,'+str(ROOT/'examples/linker.ld'),'-Wl,--gc-sections',ROOT/'examples/start.S',ROOT/'tests/mp_suite.c',ROOT/'build'/('libxc_mp_rv32_xcal.a' if native else 'libxc_mp_rv32.a'),'-lgcc','-o',out]
 run(cmd);return out

def suite_reference(name,p=128):
 a=mp.mpf('.375');b=mp.mpf('1.25')
 if name in ('acosh','asec','acsc','acoth'):a=mp.mpf('1.375')
 if name=='add':return a+b
 if name=='sub':return a-b
 if name=='mul':return a*b
 if name=='div':return a/b
 if name=='pow':return mp.power(a,b)
 if name=='exp2':return mp.power(2,a)
 if name=='log2':return mp.log(a,2)
 if name=='log10':return mp.log10(a)
 if name=='atan2':return mp.atan2(a,b)
 if name=='acot':return mp.atan2(1,a)
 if name=='sinh_negative_large':return mp.sinh(-1000)
 if name=='expm1_tiny':return mp.expm1(mp.mpf('1e-100'))
 if name=='log1p_tiny':return mp.log1p(mp.mpf('1e-100'))
 if name=='sin_huge':
  # Exact mathematical decimal input requires ~333 bits just to represent.
  # The C test intentionally parses it at p+64 bits. Compare that same value.
  with mp.workprec(p+64):x=+mp.mpf('1e100')
  return mp.sin(x)
 if name=='odd_root':return mp.mpf(-2)
 if name=='exp_tail':return mp.mpf(1)
 if name=='gaussian_whole':return mp.sqrt(mp.pi)
 if name=='cauchy_whole':return mp.pi
 if name=='pv_inverse_x':return mp.log(2)
 if name=='pv_exp_x':return mp.ei(1)-mp.ei(-1)
 if name in ('root_cubic','root_cubic_bisection'):return mp.root(2,3)
 if name=='root_cos_minus_x':return mp.findroot(lambda x:mp.cos(x)-x,(0,1))
 if name=='root_gaussian_integral':return mp.erfinv(1/mp.sqrt(mp.pi))
 if name=='endpoint_log':return mp.mpf(-1)
 if name in ('endpoint_inverse_sqrt','endpoint_inverse_sqrt_right'):return mp.mpf(2)
 if name in ('divergent_odd_whole_rejected','laurent_pv_even_rejected'):return mp.mpf(1)
 if name=='infinity_pv_odd':return mp.mpf(0)
 if name=='laurent_pv_odd':return mp.mpf(3)/8+mp.log(2)
 if name=='li_tiny':return mp.li(mp.mpf('1e-100'))
 return getattr(mp,name)(a)

def interpreted_pair(base,custom,label,expected):
 records={}
 for name,exe in [('baseline',base),('xcal',custom)]:
  path=ROOT/'results'/f'mp_instructions_{name}_{label}.json'
  digest=hashlib.sha256(exe.read_bytes()).hexdigest()
  saved=json.loads(path.read_text()) if REUSE_EXECUTIONS and path.exists() else {}
  if saved.get('elf_sha256')==digest and saved.get('program_output')==expected and saved.get('exit_code')==0:
   rows=saved['program_output'];records[name]=saved;records[name]['reused_verified_execution']=True
  else:
   txt,seconds=run([ROOT/'build/rv32fast',exe,'--json',path,'--max-steps','100000000000'],timeout=1800)
   rows=[json.loads(line) for line in txt.splitlines()]
   records[name]=json.loads(path.read_text());records[name]['interpreter_seconds']=seconds
   records[name]['program_output']=rows;records[name]['output_origin']='Actual interpreter stdout.'
  records[name]['elf']=str(exe.relative_to(ROOT));records[name]['elf_sha256']=digest
  records[name]['output_identical']=rows==expected
  path.write_text(json.dumps(records[name],indent=2)+'\n')
  print(json.dumps({'stage':'custom_comparison','case':label,'variant':name,'retired':records[name]['retired_instructions'],'identical':rows==expected}),flush=True)
 baseline=records['baseline']['retired_instructions'];custom_count=records['xcal']['retired_instructions']
 records['retired_reduction_percent']=100*(baseline-custom_count)/baseline
 records['passed']=records['baseline']['output_identical'] and records['xcal']['output_identical'] and records['baseline']['custom_count']==0 and records['xcal']['custom_count']>0 and custom_count<baseline
 return records

def heap_validation():
 exe=ROOT/'build/mp_heap.elf'
 run(['riscv64-unknown-elf-gcc','-O2','-march=rv32im','-mabi=ilp32','-ffreestanding','-fno-builtin','-nostdlib','-static','-I'+str(ROOT/'include'),'-I'+str(V/'target'),'-Wl,-T,'+str(ROOT/'examples/linker.ld'),'-Wl,--gc-sections',ROOT/'examples/start.S',ROOT/'tests/mp_heap.c',V/'target/minilibc.c','-lgcc','-o',exe])
 txt,seconds=run(['qemu-riscv32',exe]);result=json.loads(txt);result['rv32_seconds']=seconds
 (ROOT/'results/mp_heap.json').write_text(json.dumps(result,indent=2)+'\n');return result

def main():
 global REUSE_EXECUTIONS
 pa=argparse.ArgumentParser();pa.add_argument('--target',action='store_true');pa.add_argument('--custom',action='store_true',help='Execute baseline and Xcal MP ELFs instruction-by-instruction and compare retirement counts.');pa.add_argument('--reuse-executions',action='store_true',help='Resume completed interpreter stages only when the executable hash and verified output match.');args=pa.parse_args();mp.mp.dps=200;REUSE_EXECUTIONS=args.reuse_executions
 records=[];passed=True;heap=heap_validation() if args.target else None
 root_ref=mp.findroot(mp.li,(mp.mpf('1.4'),mp.mpf('1.5')));gauss_ref=mp.sqrt(mp.pi)*mp.erf(1)/2
 for p in (128,256,512):
  host_text,host_s=run([ROOT/'build/mp-host'/f'mp_demo_{p}']);h=json.loads(host_text);d=p*301//1000-6;tol=mp.power(10,-d+1)
  good=abs(mp.mpf(h['li_root'])-root_ref)<tol and abs(mp.mpf(h['gaussian_integral'])-gauss_ref)<tol and abs(mp.mpf(h['euler_gamma'])-mp.euler)<tol and h['status']==16 and h['li_quadrature_calls']>1 and h['li_integrand_evaluations']>0
  entry={'precision_bits':p,'host':h,'host_seconds':host_s,'independent_reference_passed':bool(good),'printed_significant_digits':d}
  if args.target:
   target_text,target_s=run(['qemu-riscv32',ROOT/'build/mp-rv32'/f'mp_demo_{p}.elf']);r=json.loads(target_text);entry.update({'rv32':r,'rv32_seconds':target_s,'host_target_identical':r==h});good=good and r==h
  if args.custom:
   comparison=interpreted_pair(ROOT/'build/mp-rv32'/f'mp_demo_{p}.elf',ROOT/'build/mp-rv32-xcal'/f'mp_demo_{p}.elf',str(p),[h]);entry['xcal_comparison']=comparison;good=good and comparison['passed']
  passed=passed and good;records.append(entry)
  print(json.dumps({'bits':p,'passed':bool(good),'rv32_seconds':entry.get('rv32_seconds')}),flush=True)
 suites=[]
 for p in (128,256,512):
  host_suite=build_suite('host',p);txt,sec=run([host_suite],timeout=600);suite=[json.loads(l) for l in txt.splitlines()];suite_errors=[]
  digits=p*301//1000-4;tol=mp.power(10,-digits+2)
  for row in suite:
   expected=suite_reference(row['name'],p);actual=mp.mpf(row['result']);rel=abs(actual-expected)/max(mp.mpf('1e-10000'),abs(expected));good=row['ok'] and rel<tol
   if not good:suite_errors.append({'name':row['name'],'value':row['result'],'expected':mp.nstr(expected,digits+4),'relative_error':mp.nstr(rel,8)})
  suite_report={'precision_bits':p,'cases':len(suite),'host_results':suite,'host_seconds':sec,'errors':suite_errors}
  if args.target:
   target_suite=build_suite('rv32',p);txt,tsec=run(['qemu-riscv32',target_suite],timeout=600);rs=[json.loads(l) for l in txt.splitlines()];suite_report.update({'rv32_seconds':tsec,'host_target_identical':rs==suite});passed=passed and rs==suite
  if args.custom and p==128:
   comparison=interpreted_pair(build_suite('rv32',p),build_suite('rv32-xcal',p),'suite_'+str(p),suite);suite_report['xcal_comparison']=comparison;passed=passed and comparison['passed']
  passed=passed and not suite_errors;suites.append(suite_report)
  print(json.dumps({'suite_bits':p,'cases':len(suite),'errors':suite_errors}),flush=True)
 regression_report=None
 if args.custom:
  expected=[row for row in suites[-1]['host_results'][-8:] if row['name']!='divergent_odd_whole_rejected']
  regression_report=interpreted_pair(build_suite('rv32',512,True),build_suite('rv32-xcal',512,True),'regressions_512',expected)
  regression_report['selected_cases']=[row['name'] for row in expected];regression_report['precision_bits']=512
  passed=passed and regression_report['passed']
 report={'passed':bool(passed),'oracle':'mpmath 200 decimal digits; independent comparison is numerical validation, separate Arb interval certificate supplies certification','root_definition':'li(x)=gamma+log(abs(log(x)))+generic_integrate(expm1(t)/t,0,log(x))','records':records,'elementary_and_improper_suite':suites[0],'elementary_and_improper_suites':suites,'heap_validation':heap,'native_512_regressions':regression_report}
 source_names=['src/xc_mp.c','include/xc_mp.h','include/xcal.h','src/xcal_ref.c','vendor/libbf-2025-06-03/target/minilibc.c','tools/build_mp.py','tools/rv32fast.c','examples/mp_demo.c','tests/mp_suite.c','tests/test_mp.py','vendor/libbf-2025-06-03/libbf.c','vendor/libbf-2025-06-03/libbf.h','vendor/libbf-2025-06-03/cutils.c','vendor/libbf-2025-06-03/cutils.h']
 report['source_sha256']={name:hashlib.sha256((ROOT/name).read_bytes()).hexdigest() for name in source_names}
 executables=[ROOT/'build/mp-host'/f'{kind}_{p}' for p in (128,256,512) for kind in ('mp_demo','mp_suite')]
 if args.target or args.custom:executables += [ROOT/'build/mp-rv32'/f'mp_demo_{p}.elf' for p in (128,256,512)]
 if args.target:executables += [ROOT/'build/mp-rv32'/f'mp_suite_{p}.elf' for p in (128,256,512)]+[ROOT/'build/mp_heap.elf']
 if args.custom:executables += [ROOT/'build/mp-rv32-xcal'/f'mp_demo_{p}.elf' for p in (128,256,512)]+[ROOT/'build/mp-rv32/mp_suite_128.elf',ROOT/'build/mp-rv32-xcal/mp_suite_128.elf',ROOT/'build/mp-rv32/mp_regressions_512.elf',ROOT/'build/mp-rv32-xcal/mp_regressions_512.elf']
 report['elf_sha256']={str(path.relative_to(ROOT)):hashlib.sha256(path.read_bytes()).hexdigest() for path in executables}
 (ROOT/'results/mp_validation.json').write_text(json.dumps(report,indent=2)+'\n');print(json.dumps({'passed':bool(passed),'suite_cases':sum(x['cases'] for x in suites)}))
 if not passed:raise SystemExit(1)
if __name__=='__main__':main()
