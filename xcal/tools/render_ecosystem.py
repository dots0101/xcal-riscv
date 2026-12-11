#!/usr/bin/env python3
"""Render canonical report tables and figures only from completed receipts."""
import argparse
from fractions import Fraction
import json
import re
from pathlib import Path
from archive_review import VARIANTS, ROUTED_COURSE_PROFILES

ROOT = Path(__file__).resolve().parents[1]
DOCS = ROOT.parent / 'docs'
OUT = ROOT / 'results/ecosystem'
NAMES = ('1138_bus', 'thermal1', 'bcsstk18')
LABELS = ('Power network', 'Thermal FEM', 'Structural mechanics')


def read(path):
    return json.loads(path.read_text())


def table(headers, rows):
    return '\n'.join(['| ' + ' | '.join(headers) + ' |',
                      '|' + '|'.join(['---'] * len(headers)) + '|'] +
                     ['| ' + ' | '.join(map(str, row)) + ' |' for row in rows])


def replace(path, marker, content):
    text = path.read_text(encoding='utf-8')
    pattern = rf'(<!-- {marker}_BEGIN -->).*?(<!-- {marker}_END -->)'
    assert len(re.findall(pattern, text, flags=re.S)) == 1, (path, marker)
    text = re.sub(pattern, lambda m: m[1] + '\n\n' + content + '\n\n' + m[2], text, flags=re.S)
    path.write_text(text, encoding='utf-8', newline='\n')


def counterdesigns(folder, by_label, hardware_label):
    candidates = {method: {r['matrix']: r for r in read(folder/(method+'_applications.json'))['runs']}
                  for method in ('interval', 'gamma', 'adaptive_coarse', 'adaptive')}
    exact_software = {r['matrix']: r for r in read(OUT/'certificates.json')['runs'] if r['backend']=='software'}
    rows = []
    for name in NAMES:
        hardware = by_label['certificate_'+name]['cycles']
        rows.append([name, f'{hardware:,}', f"{exact_software[name]['cycles']:,}",
                     f"{candidates['interval'][name]['cycles']:,}", f"{candidates['gamma'][name]['cycles']:,}",
                     f"{candidates['adaptive_coarse'][name]['cycles']:,}",
                     f"{candidates['adaptive'][name]['cycles']:,}",
                     f"{min(c[name]['cycles'] for c in candidates.values())/hardware:.3f}×"])
    text = table(['Full certificate', hardware_label+' exact hardware', 'Same exact API in software', 'Scalar intervals',
                  'Initial FMA prototype', 'Coarse-bound ablation', 'Adaptive FMA API', 'Fastest scalar / '+hardware_label+' cycles'], rows)
    text += '\n\nThese are complete verifier CPU cycles, including validation, both sums and outward bounds. '
    text += 'All methods pass `1e-8` against the same full answers and independent rational checks. '
    text += 'The software-API column is not claimed as the strongest practical certificate competitor; '
    text += 'the scalar methods supply that stronger challenge, and the final column selects the fastest for each dataset. The initial FMA prototype falls back '
    text += 'on thermal boundary zeros; the improved API needs no exact fallback on these three datasets. '
    scalar = read(ROOT/'results/optimized/physical_fpu/summary.json')['runs'][0]['utilization']
    device = read(ROOT/'results/review/selection.json')['resources']
    text += f"The scalar competitors require the {scalar['TRELLIS_COMB']['used']:,}-LUT CPU/FPU; {hardware_label} requires {device['TRELLIS_COMB']['used']:,} LUTs and {device['MULT18X18D']['used']} rather than {scalar['MULT18X18D']['used']} DSPs. "
    text += 'A ratio below one means scalar verification is faster. Thus exact hardware is not necessary merely to certify these answers. '
    text += 'The coarse-bound ablation disables only denominator tightening; the production API avoids an unnecessary exact fallback in the near-threshold regression test.\n\n'
    labels = [('v4_parallel','V4, parallel multiplier'),('serial','V5, serial multiplier'),
              ('parallel','V5, parallel multiplier'),('no_normal_cache','V5, normalization reuse disabled'),
              ('no_trim','V5, product-word omission disabled')]
    rows = []
    for variant, label in labels:
        runs = {r['label']:r for r in read(folder/(variant+'_applications.json'))['runs']}
        rows.append([label, f"{runs['complete_1138']['cycles']:,}",
                     f"{runs['certificate_thermal1']['cycles']:,}"])
    original = read(ROOT/'results/optimized/1138_bus_signfill_wait0.json')
    original_cert = next(r['cycles'] for r in read(OUT/'certificates.json')['runs'] if r['matrix']=='thermal1' and r['backend']=='native')
    rows.insert(0,['V4, serial multiplier',f"{original['cycles']:,}",f'{original_cert:,}'])
    text += table(['Matched implementation control', 'Complete 1,138-variable solve', 'Complete thermal certificate'], rows)
    text += '\n\nAll controls reproduce the same complete output bytes. Parallel multiplication explains most '
    text += 'of the solve improvement; the two V5 shortcuts provide a smaller additional reduction. '
    text += 'The physical controls below retain every seed, including missed timing.'
    text += '\n\nThe independent-review hardware choices are compared in the physical table and review decision below.'
    review = ROOT/'results/review'
    rows, hardware = [], {}
    for variant in VARIANTS:
        apps = read(review/variant/(variant+'_applications.json'))
        physical = read(review/variant/(variant+'_physical.json'))
        u = physical['runs'][0]['utilization']
        solve = next(row['cycles'] for row in apps['runs'] if row['label']=='complete_1138')
        minimum = min(v['achieved'] for row in physical['runs'] for v in row['fmax'].values())
        hardware[variant] = {'cycles':solve, 'resources':u}
        rows.append([variant.upper(), f'{solve:,}', f"{u['TRELLIS_COMB']['used']:,}",
                     u['TRELLIS_RAMW']['used'], f'{minimum:.2f}',
                     f"{sum(row['passed'] for row in physical['runs'])}/3"])
    text += '\n\n'+table(['Independent-review candidate','Complete solve cycles','Full-CPU LUTs',
                            'RAMW cells','Minimum MHz','25 MHz seeds passed'],rows)
    selection = read(review/'selection.json')
    small = hardware[selection['variant']]
    fast = hardware[selection['fastest_eligible']['variant']]
    fast_label = selection['fastest_eligible']['label']
    fast_course = read(review/('rv32im_'+selection['fastest_eligible']['variant'])/'physical.json')
    fast_course_passes = sum(row['passed'] for row in fast_course['runs'])
    cycle_gain = 100*(1-fast['cycles']/small['cycles'])
    lut_growth = 100*(fast['resources']['TRELLIS_COMB']['used']/small['resources']['TRELLIS_COMB']['used']-1)
    ram_growth = fast['resources']['TRELLIS_RAMW']['used']-small['resources']['TRELLIS_RAMW']['used']
    fma_cycles = read(ROOT/'results/optimized/1138_bus_plain_stream.json')['cycles']
    fma_gain = 100*(1-fast['cycles']/fma_cycles)
    saved_luts = hardware['v9']['resources']['TRELLIS_COMB']['used']-fast['resources']['TRELLIS_COMB']['used']
    text += f'\n\n{hardware_label} is the default after requiring three passing 25 MHz seeds at both the full-CPU and actual course AXI-peripheral boundaries. '
    text += 'V8 has six fewer full-CPU LUTs, but its course peripheral misses timing in seed 3. V12 shares one add/subtract datapath and registers the context-word read address; its peripheral passes, but its full CPU misses seed 1. '
    text += 'V13 keeps only the registered read address. It preserves V8 application cycles while repairing course timing, with six more full-CPU LUTs and eight more flip-flops. '
    text += f'{fast_label} is the fastest full-CPU alternative: {cycle_gain:.2f}% fewer solve cycles than {hardware_label}, at {lut_growth:.2f}% more LUTs and {ram_growth} more RAMW cells. '
    text += f'Its complete solve is effectively tied with ordinary FMA ({fma_gain:.2f}% fewer cycles in this deterministic workload). Its actual course AXI peripheral passes {fast_course_passes}/3 physical seeds. '
    text += 'The faster alternative also completes the course applications, full power solve, three-domain verification and API contracts in a fresh Git checkout. The 82,654-variable full AXI solve is measured for the selected default, not inferred for this alternative. '
    text += 'V6 is dominated by V8; V7 and V9 fail at least one full-CPU seed. V9 combines the wider update with shared arithmetic and fused multiplication. Its failing path runs through the request-address mux, accumulator RAM and adder. '
    text += f'V10 registers context-word read addresses, removing that path and {saved_luts} LUTs; all three full-CPU seeds then pass. V11 measures an intermediate two-bank, 64-bit update. '
    text += 'Registered context-word reads gain one peripheral clock; arithmetic and metadata reads keep their timing. These are measured architecture choices, not a claim that wider updates always improve whole applications.'
    replace(DOCS/'REPORT.md','COUNTERDESIGN',text)
    rows = [[name,f"{by_label['certificate_'+name]['cycles']:,}",
             f"{candidates['adaptive'][name]['cycles']:,}",
             f"{candidates['adaptive'][name]['cycles']/by_label['certificate_'+name]['cycles']:.3f} 倍"] for name in NAMES]
    text = table(['完整答案驗證', hardware_label+' 精確硬體週期', '改良的普通 FMA 週期', '普通 FMA／'+hardware_label], rows)
    text += '\n\n兩者都能證明這三個答案通過 `1e-8`，普通 FMA 的證明界較寬。這張表的差距很小；'
    text += '比值小於 1 表示普通 FMA 更快。硬體需要更多 LUT 與 DSP，不能隱藏這項成本。只需要通過誤差門檻時，可以直接使用這個 CPU 版 API。'
    text += f'\n\n預設 {hardware_label} 的完整 CPU 與實際 AXI 周邊都通過三次 25 MHz 布局。V8 的周邊、V12 的完整 CPU 各有一次失敗，不能拿另一套配置的通過結果代替。{hardware_label} 只暫存讀取位址，維持 V8 的應用週期；完整 CPU 多用 6 LUT 與 8 個正反器，周邊則少用 458 LUT。另測的 {fast_label} 四路更新版少用 {cycle_gain:.2f}% 求解週期、多用 {lut_growth:.2f}% 完整 CPU LUT；它的課程周邊已有 {fast_course_passes}/3 次布局通過，公開 API、小型應用、完整電力求解與三組資料的答案驗證也已從乾淨 Git 工作目錄重建通過。82,654 個未知數的完整 AXI 求解仍以預設版本的實測為準。這個速度選項的完整 CPU 求解與普通 FMA 幾乎同速，不能把 {fma_gain:.2f}% 的差距說成大幅領先。'
    replace(DOCS/'CURRENT_GUIDE_ZH_TW.md','GUIDE_COUNTERDESIGN',text)


def published_accuracy(review, hardware_label):
    report = read(review/'blas_accuracy.json')
    assert report['passed']
    result = report['accuracy']
    count = result['values_per_backend']
    rows = [['Host public xc_gemm', f'{count:,}', '0'],
            ['RV32IM software public xc_gemm', f'{count:,}', '0'],
            [f'RV32IM + actual {hardware_label} AXI public xc_gemm', f'{count:,}', '0'],
            ['Ordinary FMA host accuracy control', f'{count:,}', f"{result['plain_different_values']:,}"]]
    text = table(['Execution', 'Complete output entries', 'Entries different from correctly rounded exact reference'], rows)
    text += f"\n\nThe experiment uses {result['cases']} matrix products from all four unmodified [upstream input families](https://github.com/Reference-LAPACK/grading-the-BLAS/tree/92cc7c553e4b67f695b013e074feb5b19749ae14): sparse tiny outputs, heavy cancellation, positive wide-range products, and inner permutations. "
    text += 'Dimensions are 32 and 64, the two smallest sizes in the upstream default grid; all six original scaling parameters 0, 100, 200, 300, 400 and 500 are covered. The fourth family includes its unpermuted input and all ten prescribed inner permutations. '
    text += f"Every exact-backend entry equals an independently rounded rational dot product, and all 120 permutation trials preserve every output bit. Ordinary FMA changes at least one output in {result['plain_changed_permutations']} of those trials. "
    text += f"The largest observed exact-result coefficient `abs(error)/(u*(abs(A)*abs(B)))` is {float(Fraction(result['exact_max_error_over_u_absab'])):.6g}, at most one; the ordinary-FMA coefficient is {float(Fraction(result['plain_max_error_over_u_absab'])):.6g}. "
    text += 'A different rounded result does not by itself violate the classical floating-point error bound. This is a published-family accuracy experiment on the stated size subset, not the full upstream 32–1024 grid or a vendor-wide BLAS grade. It makes no GPU or host-runtime speed claim; target speed is measured by the separate matched CPU experiments.'
    replace(DOCS/'REPORT.md', 'BLAS_ACCURACY', text)
    text = f"另用今年 [Grading the BLAS](https://arxiv.org/abs/2609.12307) 的公開資料產生器測試矩陣乘法：32、64 階矩陣，六種數值縮放，四類輸入，共 {result['cases']} 組。主機、純 RV32IM、RV32IM 加 {hardware_label} AXI 三條路徑各輸出 **{count:,} 個值**，全部符合獨立計算的精確捨入答案。120 次加總順序變動也全部逐位一致。"
    text += f"普通 FMA 對照有 {result['plain_different_values']:,} 個值與精確答案不同，但這不等於它違反一般浮點誤差要求。這項測試檢查的是完整精度與可重現性；採用上游最小兩種尺寸，沒有宣稱跑完其最大 1,024 階規模。大型工程使用價值則由前面的完整求解實驗衡量。"
    replace(DOCS/'CURRENT_GUIDE_ZH_TW.md', 'GUIDE_BLAS_ACCURACY', text)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--plots-only', action='store_true')
    args = parser.parse_args()
    residuals = [read(OUT / (name + '_residuals.json')) for name in NAMES]
    assert all(r['passed'] for r in residuals)
    public = read(OUT / 'full_hardware_comparison.json')
    assert public['completed'] and public['application']['passed']
    optimized = ROOT / 'results/optimized'
    current = ROOT / 'results/v5'
    review = ROOT/'results/review'
    selection = read(review/'selection.json')
    hardware_label = selection['label']
    candidate = read(ROOT/selection['applications'])
    for report in residuals:
        corrected = read(review/('residual_'+report['matrix']+'.json'))
        assert corrected['passed']
        prior = read(review/'cancellation_fix'/('residual_'+report['matrix']+'.json'))
        measured = {}
        for variant, record in (('zero-aware guard',corrected),('original guard',prior)):
            for row in record['runs']:
                value = dict(row, guard_variant=variant)
                if row['method'] not in measured or row['cycles'] < measured[row['method']]['cycles']:
                    measured[row['method']] = value
        for row in report['runs']:
            if row['method'] in measured:
                row['cycles'] = measured[row['method']]['cycles']
                row['guard_variant'] = measured[row['method']]['guard_variant']
        eligible = [v for v in report['runs'] if v['method'] not in ('native','native_wait2','plain')]
        report['fastest_exact_comparator'] = min(eligible,key=lambda v:v['cycles'])['method']
    by_label = {r['label']:r for r in candidate['runs']}
    for r in residuals:
        native_row = next(v for v in r['runs'] if v['method']=='native')
        native_row['cycles'] = by_label['residual_'+r['matrix']]['cycles']
        r['speedup_over_fastest_exact'] = next(v['cycles'] for v in r['runs'] if v['method']==r['fastest_exact_comparator'])/native_row['cycles']
    native = by_label['complete_1138']
    corrected_solve = read(review/'solve.json')
    assert corrected_solve['passed']
    prior_solve=read(review/'cancellation_fix/solve.json')
    completed_solve=[dict(row,guard_variant=variant) for variant,record in (('zero-aware guard',corrected_solve),('original guard',prior_solve)) for row in record['runs']]
    best=min(completed_solve,key=lambda row:row['cycles'])
    plain = read(optimized / '1138_bus_plain_stream.json')
    physical = read(ROOT/selection['physical'])
    scalar = read(optimized / 'physical_fpu/summary.json')
    native_luts = physical['runs'][0]['utilization']['TRELLIS_COMB']['used']
    public_luts = public['routes'][0]['utilization']['TRELLIS_COMB']['used']
    frequencies = [min(v['achieved'] for v in r['fmax'].values()) for r in physical['runs']]
    exact_speedup = best['cycles'] / native['cycles']
    ordinary_overhead = (native['cycles'] / plain['cycles'] - 1) * 100
    area_reduction = (1 - native_luts / public_luts) * 100
    public_extra_cycles = (native['cycles'] / public['application']['cycles'] - 1) * 100

    import matplotlib
    matplotlib.use('Agg')
    import matplotlib.pyplot as plt
    plt.rcParams.update({'font.family': 'DejaVu Sans', 'font.size': 11,
                         'axes.spines.top': False, 'axes.spines.right': False,
                         'svg.fonttype': 'none', 'svg.hashsalt': 'xcal-current-comparison',
                         'figure.facecolor': '#ffffff'})
    assets = DOCS / 'assets'
    assets.mkdir(exist_ok=True)
    fig, axes = plt.subplots(1, 2, figsize=(12, 5.3), layout='constrained')
    ax = axes[0]
    methods = ('native', 'plain')
    y = list(range(3))
    for offset, method, color, label in ((-.23, 'native', '#176c80', hardware_label+' exact hardware'),
                                        (0, 'plain', '#939ca5', 'Ordinary FMA (different values)')):
        values = [next(v['cycles'] for v in r['runs'] if v['method'] == method) /
                  min(v['cycles'] for v in r['runs'] if v['method'] not in ('native', 'native_wait2', 'plain'))
                  for r in residuals]
        bars = ax.barh([v + offset for v in y], values, height=.22, color=color, label=label)
        ax.bar_label(bars, labels=[f'{v:.3f}' for v in values], padding=4, fontsize=9)
    ax.barh([v + .23 for v in y], [1]*3, height=.22, color='#c8d7dc', label='Fastest measured exact software')
    ax.set(yticks=y, yticklabels=LABELS, xlim=(0, 1.18),
           xlabel='CPU cycles / fastest exact software (lower is better)',
           title='Complete residual: every matrix row')
    ax.invert_yaxis()
    fig.legend(*ax.get_legend_handles_labels(), loc='outside lower center',
               ncol=3, fontsize=9, frameon=False)
    ax = axes[1]
    rows = [(hardware_label+' exact', native['cycles']/1e6, native_luts, '#176c80'),
            ('Polkadot FP64 control', public['application']['cycles']/1e6, public_luts, '#ae5a39'),
            ('Ordinary FMA', plain['cycles']/1e6,
             scalar['runs'][0]['utilization']['TRELLIS_COMB']['used'], '#939ca5')]
    fast = selection['fastest_eligible']
    fast_apps = read(ROOT/fast['applications'])
    fast_physical = read(ROOT/fast['physical'])
    fast_cycles = next(row['cycles'] for row in fast_apps['runs'] if row['label']=='complete_1138')
    fast_luts = fast_physical['runs'][0]['utilization']['TRELLIS_COMB']['used']
    fast_label = fast['variant'].upper()+' faster exact'
    if fast['variant'] != selection['variant']:
        rows.append((fast_label, fast_cycles/1e6, fast_luts, '#56965b'))
    for label, cycles, luts, color in rows:
        ax.scatter(cycles, luts/1000, color=color, s=85)
        ax.annotate(label, (cycles, luts/1000), xytext=(8, -19 if label=='Ordinary FMA' else 27 if label==fast_label else 8),
                    textcoords='offset points', fontsize=9)
    capacity = public['routes'][0]['utilization']['TRELLIS_COMB']['available']
    ax.axhline(capacity/1000, color='#ae5a39', linestyle='--', linewidth=1)
    ax.text(332, capacity/1000+2, 'ECP5-85F LUT capacity', fontsize=9, color='#ae5a39')
    ax.set(xlim=(330, 395), ylim=(0, max(public_luts/1000+16, 100)),
           xlabel='Complete 1,138-variable solve\nMillion CPU cycles',
           ylabel='Full CPU + scalar FPU: thousand LUTs',
           title='Speed and physical cost together')
    fig.savefig(assets/'current_comparison.png', dpi=180)
    svg = assets/'current_comparison.svg'
    fig.savefig(svg, metadata={'Date': None})
    svg.write_text('\n'.join(line.rstrip() for line in svg.read_text().splitlines())+'\n',
                   encoding='utf-8', newline='\n')
    plt.close(fig)
    if args.plots_only:
        return

    assert read(review/'checked.json')['passed'], 'Run the complete review audit before writing reports'
    checked = read(OUT / 'checked.json')
    assert checked['passed'], 'Run the independent checker before rendering final claims'
    candidate_check = read(current/'checked.json')
    assert candidate_check['passed'] and candidate_check['complete']
    counterdesigns(current, by_label, hardware_label)
    published_accuracy(review, hardware_label)
    course_profile = selection['course_profile']
    thermal = read(review/course_profile/'thermal_complete.json')
    files = read(review/course_profile/'files.json')
    software = read(review/course_profile/'full_software.json')
    assert thermal['passed'] and software['passed']
    results = [next(r['result'] for r in files['runs'] if r['label'] == name+'_host_solve') for name in NAMES]
    rows = [[f'[{name}](https://sparse.tamu.edu/'+('Schmid/' if name=='thermal1' else 'HB/')+name+')',
             f"{r['n']:,}", f"{r['nnz']:,}", str(r['iterations']), f"{r['backward_error_upper']:.6g}",
             'Original dataset RHS' if name=='thermal1' else 'Explicit benchmark b=ones']
            for name, r in zip(NAMES, results)]
    result_table = table(['Dataset', 'Unknowns', 'Nonzeros', 'PCG iterations incl. repair', 'Backward-error upper bound', 'Load provenance'], rows)
    current = result_table + '\n\nAll three full solutions execute on standard RV32IM (no F/D instructions) and match every host binary64 value. '
    current += 'The 1,138-variable and 82,654-variable complete solves also execute through actual Chisel/AXI accumulator RTL. '
    current += 'The structural case is additionally checked through that RTL; its complete solve uses the standard-RV32 software backend. '
    current += 'Every stated bound passes the same `1e-8` threshold and is checked independently using exact rational arithmetic.\n\n'
    current += f"The full original-RHS thermal RTL run retired **{thermal['instructions']:,} RISC-V instructions**, "
    current += f"with **{thermal['device_clocks']:,} device clocks**, **{thermal['reads']:,} MMIO reads** and **{thermal['writes']:,} writes**. "
    current += 'Instruction and device-clock counts are separate measurements, not a summed CPU-cycle score.'
    current += ' The instruction stream is RV32IM; the matched scalar-FPU timing platform below is a separate experiment.'
    replace(DOCS/'REPORT.md', 'CURRENT_RESULTS', current)

    rows = []
    for r in residuals:
        by = {v['method']: v for v in r['runs']}
        rows.append([r['matrix'], f"{by['native']['cycles']:,}", r['fastest_exact_comparator']+(' ('+by[r['fastest_exact_comparator']]['guard_variant']+')' if 'guard_variant' in by[r['fastest_exact_comparator']] else ''),
                     f"{by[r['fastest_exact_comparator']]['cycles']:,}", f"{r['speedup_over_fastest_exact']:.2f}×",
                     f"{by['plain']['cycles']:,}", f"{by['plain']['different_rows']:,}"])
    comparison = table(['Complete residual', hardware_label+' exact cycles', 'Fastest exact software', 'Software cycles',
                        'Speedup', 'Ordinary FMA cycles', 'FMA rows with different bits'], rows)
    comparison += '\n\nThe exact software candidates are the full software accumulator, guarded TwoProduct/xsum and lazy expansion filters of lengths 1, 2, 4 and 8. All exact candidates and the selected hardware also reproduce every rational-reference residual bit.\n\n'
    comparison += table(['Complete power-system solve', 'CPU cycles', 'Numerical result'], [
        [hardware_label+' exact hardware', f"{native['cycles']:,}", 'All 1,138 values bit-identical to exact software'],
        ['Fastest repaired exact software: '+best['method']+' ('+best['guard_variant']+')', f"{best['cycles']:,}", 'Same exact solution'],
        ['Public parallel exact RTL + same scalar FPU', f"{public['application']['cycles']:,}", 'Same exact solution'],
        ['Optimized ordinary FMA', f"{plain['cycles']:,}", 'Different values; also passes the 1e-8 componentwise threshold'],
    ])
    comparison += f'\n\n{hardware_label} is **{exact_speedup:.2f}× faster** than the fastest measured exact software in the complete solve, '
    comparison += f'with **{ordinary_overhead:.2f}% more cycles** than ordinary FMA. '
    comparison += f'The Polkadot control uses fewer cycles: {hardware_label} takes **{public_extra_cycles:.2f}% more**; its area cost is compared below.\n\n'
    ordinary = candidate_check['ordinary_fma_complete_solution']
    assert ordinary['passes_1e8'] and ordinary['output_sha256'] == plain['stdout_sha256']
    comparison += f"The ordinary-FMA solve's independently evaluated componentwise backward error is approximately {ordinary['backward_error_approximation']:.6g}. "
    comparison += 'It is a valid and cheaper answer for this tolerance; exact output reproducibility is the additional contract being measured.\n\n'
    comparison += 'Residual timing uses the same frozen supplied solution for every method: IC(0) solutions for power/thermal and a Jacobi solution for structural mechanics. These inputs predate the final certified/refined file-workflow answers. Complete-certificate timing uses those final answers; its results are shown separately below. Each comparison preserves its own complete input and output vectors.\n\n'
    comparison += 'The independent review repaired cancellation fallbacks in the xsum/expansion adapters, allowed exact zero products through the range guard, and enabled compiler builtins for upstream xsum, matching its optimized complete-solve build. Every repaired candidate passed 640 independent stride/range/cancellation cases on both host and clocked RV32. Both correct guard variants remain eligible: the original guard is slightly cheaper on ordinary nonzero data, while the zero-aware guard avoids unnecessary whole-vector fallback. The table selects the fastest completed execution for each workload; it excludes buggy-adapter and unfinished executions.\n\n'
    comparison += '![Complete residual and full-CPU comparison](assets/current_comparison.png)'
    replace(DOCS/'REPORT.md', 'COMPARISON', comparison)

    rows = []
    for label, report in (('Scalar-FPU CPU', scalar),
                          ('V4 serial + same CPU/FPU', read(optimized/'physical_signfill/summary.json')),
                          ('V4 parallel + same CPU/FPU', read(ROOT/'results/v5/v4_parallel_physical.json')),
                          ('V5 serial + same CPU/FPU', read(ROOT/'results/v5/serial_physical.json')),
                          ('V5 parallel + same CPU/FPU', read(ROOT/'results/v5/parallel_physical.json')),
                          (hardware_label+' selected + same CPU/FPU', physical)):
        u = report['runs'][0]['utilization']
        f = [min(v['achieved'] for v in r['fmax'].values()) for r in report['runs']]
        rows.append([label, f"{u['TRELLIS_COMB']['used']:,}", f"{u['TRELLIS_FF']['used']:,}",
                     u['MULT18X18D']['used'], u['TRELLIS_RAMW']['used'], ' / '.join(f'{v:.2f}' for v in f)])
    for variant in VARIANTS:
        if variant == selection['variant']:
            continue
        trial=read(review/variant/(variant+'_physical.json'));u=trial['runs'][0]['utilization']
        freqs=[min(v['achieved'] for v in row['fmax'].values()) for row in trial['runs']]
        rows.append([variant.upper()+f" experimental ({sum(row['passed'] for row in trial['runs'])}/3 pass)",f"{u['TRELLIS_COMB']['used']:,}",f"{u['TRELLIS_FF']['used']:,}",u['MULT18X18D']['used'],u['TRELLIS_RAMW']['used'],' / '.join(f'{f:.2f}' for f in freqs)])
    u = public['routes'][0]['utilization']
    rows.append(['Public parallel exact + same CPU/FPU', f"{u['TRELLIS_COMB']['used']:,}",
                 f"{u['TRELLIS_FF']['used']:,}", u['MULT18X18D']['used'], u['TRELLIS_RAMW']['used'],
                 'Does not fit in any of 3 seeds' if all(r['exit_code'] for r in public['routes']) else 'See raw placement results'])
    physical_text = table(['Full hardware boundary', 'LUTs', 'FFs', 'DSPs', 'RAMW', 'Post-route MHz, seeds 1/2/3'], rows)
    scalar_luts=scalar['runs'][0]['utilization']['TRELLIS_COMB']['used']
    physical_text += f'\n\nThe selected {hardware_label} adds **{native_luts-scalar_luts:,} LUTs ({100*(native_luts/scalar_luts-1):.2f}%)** and 9 DSPs to the same scalar-FPU CPU. '
    physical_text += f'All three routes meet 25 MHz (minimum **{min(frequencies):.2f} MHz**). '
    physical_text += 'The Polkadot control was designed for FP8/TinyTapeout and deliberately uses simple large registers. Its FP64 area is not an optimized hardware frontier. '
    physical_text += f'The {area_reduction:.2f}% LUT reduction against that control must not be read as a general SOTA result. '
    physical_text += 'The boundary includes scalar CVFPU, legacy operations and the observable debug mux, with automatically assigned pins; external RAM is excluded. These are routed-design results, without a board or power measurement.'
    course = read(review/course_profile/'physical.json')
    assert course['passed']
    resource = course['runs'][0]['utilization']
    mhz = min(value['achieved'] for row in course['runs'] for value in row['fmax'].values())
    course_cost = f"{resource['TRELLIS_COMB']['used']:,} LUTs, {resource['TRELLIS_FF']['used']:,} flip-flops, {resource['MULT18X18D']['used']} DSPs and {resource['TRELLIS_RAMW']['used']} RAMW cells"
    physical_text += f"\n\nAt the separate course-integration boundary, the actual generated Chisel/AXI {hardware_label} peripheral uses **{course_cost}**, and all three seeds meet 25 MHz (minimum {mhz:.2f} MHz). This includes bus control and exact accumulation; it excludes the CPU, scalar FPU and external RAM. These are the same generated RTL bytes used by the official-rv32emu execution, providing an integration cost rather than another full-CPU ranking."
    course_rows = []
    for profile in ROUTED_COURSE_PROFILES:
        record = read(review/profile/'physical.json')
        u = record['runs'][0]['utilization']
        freqs = [min(value['achieved'] for value in row['fmax'].values()) for row in record['runs']]
        course_rows.append([record['accumulator'].upper(), f"{u['TRELLIS_COMB']['used']:,}",
                            f"{u['TRELLIS_FF']['used']:,}", u['MULT18X18D']['used'],
                            ' / '.join(f'{value:.2f}' for value in freqs),
                            f"{sum(row['passed'] for row in record['runs'])}/3"])
    physical_text += '\n\n'+table(['Actual AXI peripheral', 'LUTs', 'FFs', 'DSPs', 'MHz, seeds 1/2/3', '25 MHz seeds passed'], course_rows)
    physical_text += '\n\nEvery failed seed remains visible. The selected configuration must satisfy both boundaries; a passing standalone peripheral does not establish a passing full CPU, or conversely.'
    replace(DOCS/'REPORT.md', 'PHYSICAL', physical_text)

    zhrows = [[name, f"{r['n']:,}", str(r['iterations']), f"{r['backward_error_upper']:.3g}"] for name,r in zip(NAMES,results)]
    zh = table(['資料', '未知數', '含修正的迭代數', '逐方程式誤差上界'], zhrows)
    zh += '\n\n三個完整解答都已在標準 RISC-V 指令下完成，每個 binary64 值都與主機一致。電力與熱傳的完整求解也真正走過 Chisel／AXI 加速器；結構問題另有硬體殘差與答案驗證。熱傳使用資料集原有的右端向量，另外兩組明列使用測試用的 `b=ones`。'
    zh += '\n\n這三個上界都低於 `1e-8`。其中熱傳有一次修正；這代表程式有檢查失敗後的實際處理流程。'
    replace(DOCS/'CURRENT_GUIDE_ZH_TW.md','GUIDE_RESULTS',zh)
    zh = table(['問題的完整殘差', '相對最快的已測精確軟體'], [[r['matrix'],f"{r['speedup_over_fastest_exact']:.2f} 倍"] for r in residuals])
    zh += f'\n\n完整電力求解是 **{exact_speedup:.2f} 倍**；與普通 FMA 相比，精確版本多花 **{ordinary_overhead:.2f}%** 週期。'
    zh += f'Polkadot 對照電路比 {hardware_label} 更快：{hardware_label} 多花 **{public_extra_cycles:.2f}%** 週期，卻少用 **{area_reduction:.2f}%** 的完整 CPU LUT。'
    zh += '但 Polkadot 原本以 FP8 與簡單暫存器為目標，這個百分比不能當作擊敗最佳 FP64 硬體的證明。\n\n'
    zh += '![三類工程殘差與完整 CPU 的速度成本比較](assets/current_comparison.png)\n\n'
    zh += '左圖越短越省週期，1 代表最快的已測精確軟體；灰色普通 FMA 的最後位元不同。右圖越左越快、越下硬體越小，虛線是這顆 FPGA 的 LUT 容量。圖中公開平行方案超出容量，所選硬體的三組布局均通過 25 MHz。'
    replace(DOCS/'CURRENT_GUIDE_ZH_TW.md','GUIDE_COMPARISON',zh)
    headline = f'The complete 1,138-variable power-system solve takes **{native["cycles"]:,} CPU cycles**: '
    headline += f'**{exact_speedup:.2f}× faster** than the fastest measured exact-software alternative, with every solution value bit-identical. '
    headline += f'It costs **{ordinary_overhead:.2f}% more cycles** than optimized ordinary FMA. '
    headline += f'The accelerator adds **{native_luts-scalar_luts:,} LUTs** to the matched scalar-FPU CPU; all three physical seeds meet 25 MHz.\n\n'
    headline += 'Three existing engineering datasets cover power, thermal FEM and structural mechanics. '
    headline += 'The complete **82,654-variable thermal solve with its original RHS** runs through official rv32emu and actual AXI RTL, '
    headline += 'including refinement to pass a conservative `1e-8` componentwise error bound. '
    headline += 'All inputs, complete outputs, competitors and measurement conditions are preserved in the report.'
    replace(ROOT.parent/'README.md','README_RESULTS',headline)
    email = f'My RISC-V exact binary64 implementation completes a 1,138-variable engineering solve in {native["cycles"]:,} CPU cycles, '
    email += f'{exact_speedup:.2f}× faster than the fastest measured exact-software alternative with identical scalar floating-point hardware and every solution value bit-identical. '
    email += f'Compared with optimized ordinary FMA, it costs {ordinary_overhead:.2f}% more cycles and {native_luts-scalar_luts:,} additional full-CPU LUTs; all three physical seeds pass 25 MHz.\n\n'
    email += 'The reusable file interface also completes an 82,654-variable original-RHS thermal FEM solve as standard RV32IM through the current official rv32emu and actual Chisel/AXI RTL. '
    email += f'One refinement reduces its certified componentwise backward-error bound to {thermal["result"]["backward_error_upper"]:.6g}, below 1e-8. '
    email += 'Three engineering domains, ordinary-FMA controls, multiple exact-software alternatives, unfavorable comparator results and three physical seeds are included.'
    replace(DOCS/'INSTRUCTOR_EMAIL_DRAFT.md','EMAIL_RESULT',email)
    print('CANONICAL_REPORTS_RENDERED', exact_speedup, area_reduction)


if __name__ == '__main__':
    main()
