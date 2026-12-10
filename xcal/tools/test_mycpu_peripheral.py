#!/usr/bin/env python3
"""Compile the course-compatible Chisel peripheral and test its generated RTL.

Requires JDK 21, sbt 1.13.1 (or SBT_LAUNCH pointing to its launcher), and
firtool 1.160.0. Only the public AXI bundle is vendored from ca2026-mycpu.
"""
import hashlib,json,os,subprocess,sys,zipfile
from pathlib import Path
ROOT=Path(__file__).resolve().parents[1]
PROJECT=ROOT/'integrations/mycpu'
def main():
 report=ROOT/'results/axi';report.mkdir(exist_ok=True)
 bundle=PROJECT/'vendor/Axi4Lite.scala';data=bundle.read_bytes()
 assert hashlib.sha1(b'blob '+str(len(data)).encode()+b'\0'+data).hexdigest()=='76f3dcd11f3dfa3f608e65fcad7af84d41ea120c'
 java=os.environ.get('JAVA','java');launcher=os.environ.get('SBT_LAUNCH')
 cmd=[java,'-Xmx2G','-XX:ActiveProcessorCount=4','-Dsbt.server.autostart=false','-Dsbt.supershell=false']
 if os.environ.get('SBT_REPOSITORIES'):cmd+=['-Dsbt.override.build.repos=true','-Dsbt.repository.config='+os.environ['SBT_REPOSITORIES']]
 for var,prop in [('SBT_GLOBAL','sbt.global.base'),('SBT_BOOT','sbt.boot.directory'),('SBT_IVY','sbt.ivy.home')]:
  if os.environ.get(var):cmd+=['-D'+prop+'='+os.environ[var]]
 cmd=cmd+['-jar',launcher] if launcher else ['sbt']
 with (report/'chisel_build.log').open('w') as log:subprocess.run(cmd+['runMain xcal.Elaborate'],cwd=PROJECT,check=True,stdout=log,stderr=subprocess.STDOUT)
 firtool=os.environ.get('FIRTOOL','firtool');version=subprocess.check_output([firtool,'--version'],text=True)
 assert 'firtool-1.160.0' in version,version
 with (report/'firtool.log').open('w') as log:subprocess.run([firtool,'build/XaccPeripheral.fir','--split-verilog','-o','build/generated'],cwd=PROJECT,check=True,stdout=log,stderr=subprocess.STDOUT)
 subprocess.run([sys.executable,str(ROOT/'tools/test_acc_axi.py'),'--chisel'],check=True)
 files=[bundle,PROJECT/'src/main/scala/xcal/XaccPeripheral.scala',PROJECT/'build.sbt',PROJECT/'project/build.properties',
  ROOT/'rtl/xc_acc_axi.sv',ROOT/'rtl/xc_acc_unit.sv',Path(__file__)]
 generated=[PROJECT/'build/XaccPeripheral.fir',*sorted((PROJECT/'build/generated').rglob('*'))]
 generated=[p for p in generated if p.is_file()]
 archive=report/'chisel_generated.zip'
 with zipfile.ZipFile(archive,'w',zipfile.ZIP_DEFLATED,compresslevel=9) as z:
  for p in generated:z.write(p,p.relative_to(ROOT).as_posix())
 receipt={'passed':True,'upstream_commit':'cac8a96ce4a35c8754f85b6d3858fe428bfb78c3',
  'scope':'Compiled and simulated peripheral using the unmodified public course AXI bundle; no completed graded course CPU is included',
  'scala':'2.13.18','chisel':'7.16.0','sbt':'1.13.1','firtool':version.strip(),
  'source_sha256':{p.relative_to(ROOT).as_posix():hashlib.sha256(p.read_bytes()).hexdigest() for p in files},
  'generated_sha256':{p.relative_to(ROOT).as_posix():hashlib.sha256(p.read_bytes()).hexdigest() for p in generated},
  'archive_sha256':hashlib.sha256(archive.read_bytes()).hexdigest()}
 (report/'mycpu_build.json').write_text(json.dumps(receipt,indent=2)+'\n')
 print('MYCPU_PERIPHERAL_RTL_PASS',flush=True)
if __name__=='__main__':main()
