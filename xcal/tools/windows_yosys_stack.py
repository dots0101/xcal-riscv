#!/usr/bin/env python3
"""Create a Yosys PE copy with 64 MiB stack reserve for deep mux recursion.

Windows-only host executable metadata adjustment; no code or RTL is changed.
The original executable is preserved. Linux users can use ulimit -s 65536.
"""
import argparse,hashlib,json,struct
from pathlib import Path
def main():
 p=argparse.ArgumentParser();p.add_argument('yosys',type=Path);a=p.parse_args()
 data=bytearray(a.yosys.read_bytes());assert data[:2]==b'MZ'
 pe=struct.unpack_from('<I',data,0x3c)[0];assert data[pe:pe+4]==b'PE\0\0'
 optional=pe+24;assert struct.unpack_from('<H',data,optional)[0]==0x20b,'Require PE32+'
 offset=optional+72;original=struct.unpack_from('<Q',data,offset)[0]
 struct.pack_into('<Q',data,offset,64*1024*1024)
 target=a.yosys.with_name('yosys-stack64.exe');target.write_bytes(data)
 report={'original':str(a.yosys),'copy':str(target),'original_stack_bytes':original,'new_stack_bytes':64*1024*1024,
  'original_sha256':hashlib.sha256(a.yosys.read_bytes()).hexdigest(),'copy_sha256':hashlib.sha256(data).hexdigest(),
  'changed_field':'PE32+ SizeOfStackReserve only; binary code and RTL unchanged'}
 target.with_suffix('.json').write_text(json.dumps(report,indent=2)+'\n');print(target)
if __name__=='__main__':main()
