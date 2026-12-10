"""Pinned, unmodified minimal upstream FMA dependency set."""
import hashlib,json
def sources(root):
 base=root/'vendor/cvfpu'
 for row in json.loads((base/'manifest.json').read_text())['files']:
  assert hashlib.sha256((base/row['path']).read_bytes()).hexdigest()==row['sha256'],row['path']
 return [base/p for p in ['common_cells/src/cf_math_pkg.sv','cvfpu/src/fpnew_pkg.sv',
   'common_cells/src/lzc.sv','cvfpu/src/fpnew_classifier.sv','cvfpu/src/fpnew_rounding.sv','cvfpu/src/fpnew_fma.sv']]+[root/'rtl/xc_fma_unit.sv']
def options(root):return ['-DXCAL_CVFPU','-I'+str(root/'vendor/cvfpu/common_cells/include')]
