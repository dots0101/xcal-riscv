#!/usr/bin/env python3
"""Render canonical report tables and figures only from completed receipts."""
import argparse
import json
import re
from pathlib import Path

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


def counterdesigns(folder, by_label):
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
    text = table(['Full certificate', 'V5 exact hardware', 'Same exact API in software', 'Scalar intervals',
                  'Initial FMA prototype', 'Coarse-bound ablation', 'Adaptive FMA API', 'Fastest scalar / V5 cycles'], rows)
    text += '\n\nThese are complete verifier CPU cycles, including validation, both sums and outward bounds. '
    text += 'All methods pass `1e-8` against the same full answers and independent rational checks. '
    text += 'The software-API column is not claimed as the strongest practical certificate competitor; '
    text += 'the scalar methods supply that stronger challenge, and the final column selects the fastest for each dataset. The initial FMA prototype falls back '
    text += 'on thermal boundary zeros; the improved API needs no exact fallback on these three datasets. '
    scalar = read(ROOT/'results/optimized/physical_fpu/summary.json')['runs'][0]['utilization']
    device = read(folder/'parallel_physical.json')['runs'][0]['utilization']
    text += f"The scalar competitors require the {scalar['TRELLIS_COMB']['used']:,}-LUT CPU/FPU; V5 requires {device['TRELLIS_COMB']['used']:,} LUTs and {device['MULT18X18D']['used']} rather than {scalar['MULT18X18D']['used']} DSPs. "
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
    replace(DOCS/'REPORT.md','COUNTERDESIGN',text)
    rows = [[name,f"{by_label['certificate_'+name]['cycles']:,}",
             f"{candidates['adaptive'][name]['cycles']:,}",
             f"{candidates['adaptive'][name]['cycles']/by_label['certificate_'+name]['cycles']:.3f} 倍"] for name in NAMES]
    text = table(['完整答案驗證', 'V5 精確硬體週期', '改良的普通 FMA 週期', '普通 FMA／V5'], rows)
    text += '\n\n兩者都能證明這三個答案通過 `1e-8`，普通 FMA 的證明界較寬。這張表的差距很小；'
    text += '比值小於 1 表示普通 FMA 更快。硬體需要更多 LUT 與 DSP，不能隱藏這項成本。只需要通過誤差門檻時，可以直接使用這個 CPU 版 API。'
    replace(DOCS/'CURRENT_GUIDE_ZH_TW.md','GUIDE_COUNTERDESIGN',text)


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
    candidate = read(current/'parallel_applications.json')
    by_label = {r['label']:r for r in candidate['runs']}
    for r in residuals:
        native_row = next(v for v in r['runs'] if v['method']=='native')
        native_row['cycles'] = by_label['residual_'+r['matrix']]['cycles']
        r['speedup_over_fastest_exact'] = next(v['cycles'] for v in r['runs'] if v['method']==r['fastest_exact_comparator'])/native_row['cycles']
    native = by_label['complete_1138']
    best = read(optimized / '1138_bus_lazy_fpe2.json')
    plain = read(optimized / '1138_bus_plain_stream.json')
    physical = read(current / 'parallel_physical.json')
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
    for offset, method, color, label in ((-.23, 'native', '#176c80', 'V5 exact hardware'),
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
    rows = [('V5 exact', native['cycles']/1e6, native_luts, '#176c80'),
            ('Public parallel exact', public['application']['cycles']/1e6, public_luts, '#ae5a39'),
            ('Ordinary FMA', plain['cycles']/1e6,
             scalar['runs'][0]['utilization']['TRELLIS_COMB']['used'], '#939ca5')]
    for label, cycles, luts, color in rows:
        ax.scatter(cycles, luts/1000, color=color, s=85)
        ax.annotate(label, (cycles, luts/1000), xytext=(8, -19 if label=='Ordinary FMA' else 8),
                    textcoords='offset points', fontsize=9)
    capacity = public['routes'][0]['utilization']['TRELLIS_COMB']['available']
    ax.axhline(capacity/1000, color='#ae5a39', linestyle='--', linewidth=1)
    ax.text(332, capacity/1000+2, 'ECP5-85F LUT capacity', fontsize=9, color='#ae5a39')
    ax.set(xlim=(330, 395), ylim=(0, max(public_luts/1000+16, 100)),
           xlabel='Complete 1,138-variable solve: million CPU cycles',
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

    checked = read(OUT / 'checked.json')
    assert checked['passed'], 'Run the independent checker before rendering final claims'
    candidate_check = read(current/'checked.json')
    assert candidate_check['passed'] and candidate_check['complete']
    counterdesigns(current, by_label)
    thermal = read(current / 'ecosystem/thermal_complete.json')
    files = read(current / 'ecosystem/files.json')
    software = read(OUT / 'full_software.json')
    assert thermal['passed'] and software['passed']
    results = [next(r['result'] for r in files['runs'] if r['label'] == name+'_host_solve') for name in NAMES]
    rows = [[f'[{name}](https://sparse.tamu.edu/'+('Schmid/' if name=='thermal1' else 'HB/')+name+')',
             f"{r['n']:,}", f"{r['nnz']:,}", str(r['iterations']), f"{r['backward_error_upper']:.6g}",
             'Original dataset RHS' if name=='thermal1' else 'Explicit benchmark b=ones']
            for name, r in zip(NAMES, results)]
    result_table = table(['Dataset', 'Unknowns', 'Nonzeros', 'PCG iterations incl. repair', 'Backward-error upper bound', 'Load provenance'], rows)
    current = result_table + '\n\nAll three full solutions execute on standard RV32IMFD and match every host binary64 value. '
    current += 'The 1,138-variable and 82,654-variable complete solves also execute through actual Chisel/AXI accumulator RTL. '
    current += 'The structural case is additionally checked through that RTL; its complete solve uses the standard-RV32 software backend. '
    current += 'Every stated bound passes the same `1e-8` threshold and is checked independently using exact rational arithmetic.\n\n'
    current += f"The full original-RHS thermal RTL run retired **{thermal['instructions']:,} RISC-V instructions**, "
    current += f"with **{thermal['device_clocks']:,} device clocks**, **{thermal['reads']:,} MMIO reads** and **{thermal['writes']:,} writes**. "
    current += 'Instruction and device-clock counts are separate measurements, not a summed CPU-cycle score.'
    control = read(OUT / 'thermal_complete.json')
    assert control['result'] == thermal['result']
    assert all(control[k] == thermal[k] for k in ('instructions', 'reads', 'writes'))
    current += f" The completed V4 control used {control['device_clocks']:,} device clocks for the same answer and instruction/read/write counts. "
    current += f"V5 reduces peripheral clocks by **{100*(1-thermal['device_clocks']/control['device_clocks']):.2f}%**; whole-CPU timing is measured separately below."
    replace(DOCS/'REPORT.md', 'CURRENT_RESULTS', current)

    rows = []
    for r in residuals:
        by = {v['method']: v for v in r['runs']}
        rows.append([r['matrix'], f"{by['native']['cycles']:,}", r['fastest_exact_comparator'],
                     f"{by[r['fastest_exact_comparator']]['cycles']:,}", f"{r['speedup_over_fastest_exact']:.2f}×",
                     f"{by['plain']['cycles']:,}", f"{by['plain']['different_rows']:,}"])
    comparison = table(['Complete residual', 'V5 exact cycles', 'Fastest exact software', 'Software cycles',
                        'Speedup', 'Ordinary FMA cycles', 'FMA rows with different bits'], rows)
    comparison += '\n\nThe exact software candidates are the full software accumulator, guarded TwoProduct/xsum and lazy expansion filters of lengths 1, 2, 4 and 8. All exact candidates and V5 also reproduce every rational-reference residual bit.\n\n'
    comparison += table(['Complete power-system solve', 'CPU cycles', 'Numerical result'], [
        ['V5 exact hardware', f"{native['cycles']:,}", 'All 1,138 values bit-identical to exact software'],
        ['Fastest exact software: lazy FPE2', f"{best['cycles']:,}", 'Same exact solution'],
        ['Public parallel exact RTL + same scalar FPU', f"{public['application']['cycles']:,}", 'Same exact solution'],
        ['Optimized ordinary FMA', f"{plain['cycles']:,}", 'Different values; also passes the 1e-8 componentwise threshold'],
    ])
    comparison += f'\n\nV5 is **{exact_speedup:.2f}× faster** than the fastest measured exact software in the complete solve, '
    comparison += f'with **{ordinary_overhead:.2f}% more cycles** than ordinary FMA. '
    comparison += f'The public parallel accumulator uses fewer cycles: V5 takes **{public_extra_cycles:.2f}% more**; its area cost is compared below.\n\n'
    ordinary = candidate_check['ordinary_fma_complete_solution']
    assert ordinary['passes_1e8'] and ordinary['output_sha256'] == plain['stdout_sha256']
    comparison += f"The ordinary-FMA solve's independently evaluated componentwise backward error is approximately {ordinary['backward_error_approximation']:.6g}. "
    comparison += 'It is a valid and cheaper answer for this tolerance; exact output reproducibility is the additional contract being measured.\n\n'
    comparison += '![Complete residual and full-CPU comparison](assets/current_comparison.png)'
    replace(DOCS/'REPORT.md', 'COMPARISON', comparison)

    rows = []
    for label, report in (('Scalar-FPU CPU', scalar),
                          ('V4 serial + same CPU/FPU', read(optimized/'physical_signfill/summary.json')),
                          ('V4 parallel + same CPU/FPU', read(ROOT/'results/v5/v4_parallel_physical.json')),
                          ('V5 serial + same CPU/FPU', read(ROOT/'results/v5/serial_physical.json')),
                          ('V5 parallel + same CPU/FPU', physical)):
        u = report['runs'][0]['utilization']
        f = [min(v['achieved'] for v in r['fmax'].values()) for r in report['runs']]
        rows.append([label, f"{u['TRELLIS_COMB']['used']:,}", f"{u['TRELLIS_FF']['used']:,}",
                     u['MULT18X18D']['used'], u['TRELLIS_RAMW']['used'], ' / '.join(f'{v:.2f}' for v in f)])
    u = public['routes'][0]['utilization']
    rows.append(['Public parallel exact + same CPU/FPU', f"{u['TRELLIS_COMB']['used']:,}",
                 f"{u['TRELLIS_FF']['used']:,}", u['MULT18X18D']['used'], u['TRELLIS_RAMW']['used'],
                 'Does not fit in any of 3 seeds' if all(r['exit_code'] for r in public['routes']) else 'See raw placement results'])
    physical_text = table(['Full hardware boundary', 'LUTs', 'FFs', 'DSPs', 'RAMW', 'Post-route MHz, seeds 1/2/3'], rows)
    physical_text += f'\n\nOn the same LFE5U-85F / CABGA756 / speed-6 target, V5 uses **{area_reduction:.2f}% fewer full-CPU LUTs** '
    physical_text += f'than the reproduced public parallel design while taking {public_extra_cycles:.2f}% more solve cycles. '
    physical_text += f'All three V5 routes meet 25 MHz (minimum **{min(frequencies):.2f} MHz**). '
    physical_text += 'The boundary includes scalar CVFPU, legacy operations and the observable debug mux, with automatically assigned pins; external RAM is excluded. These are routed-design results, without a board or power measurement.'
    replace(DOCS/'REPORT.md', 'PHYSICAL', physical_text)

    zhrows = [[name, f"{r['n']:,}", str(r['iterations']), f"{r['backward_error_upper']:.3g}"] for name,r in zip(NAMES,results)]
    zh = table(['資料', '未知數', '含修正的迭代數', '逐方程式誤差上界'], zhrows)
    zh += '\n\n三個完整解答都已在標準 RISC-V 指令下完成，每個 binary64 值都與主機一致。電力與熱傳的完整求解也真正走過 Chisel／AXI 加速器；結構問題另有硬體殘差與答案驗證。熱傳使用資料集原有的右端向量，另外兩組明列使用測試用的 `b=ones`。'
    zh += '\n\n這三個上界都低於 `1e-8`。其中熱傳有一次修正；這代表程式有檢查失敗後的實際處理流程。'
    replace(DOCS/'CURRENT_GUIDE_ZH_TW.md','GUIDE_RESULTS',zh)
    zh = table(['問題的完整殘差', '相對最快的已測精確軟體'], [[r['matrix'],f"{r['speedup_over_fastest_exact']:.2f} 倍"] for r in residuals])
    zh += f'\n\n完整電力求解是 **{exact_speedup:.2f} 倍**；與普通 FMA 相比，精確版本多花 **{ordinary_overhead:.2f}%** 週期。'
    zh += f'公開平行精確硬體比 V5 更快：V5 多花 **{public_extra_cycles:.2f}%** 週期，卻少用 **{area_reduction:.2f}%** 的完整 CPU LUT。'
    zh += '因此要把速度、精度與硬體成本一起看，不能只截一個勝出的數字。\n\n'
    zh += '![三類工程殘差與完整 CPU 的速度成本比較](assets/current_comparison.png)\n\n'
    zh += '左圖越短越省週期，1 代表最快的已測精確軟體；灰色普通 FMA 的最後位元不同。右圖越左越快、越下硬體越小，虛線是這顆 FPGA 的 LUT 容量。圖中公開平行方案超出容量，V5 的三組布局均通過 25 MHz。'
    replace(DOCS/'CURRENT_GUIDE_ZH_TW.md','GUIDE_COMPARISON',zh)
    headline = f'The complete 1,138-variable power-system solve takes **{native["cycles"]:,} CPU cycles**: '
    headline += f'**{exact_speedup:.2f}× faster** than the fastest measured exact-software alternative, with every solution value bit-identical. '
    headline += f'It costs **{ordinary_overhead:.2f}% more cycles** than optimized ordinary FMA. '
    headline += f'The public parallel exact RTL is faster, while V5 uses **{area_reduction:.2f}% fewer full-CPU LUTs** on the matched FPGA comparison.\n\n'
    headline += 'Three existing engineering datasets cover power, thermal FEM and structural mechanics. '
    headline += 'The complete **82,654-variable thermal solve with its original RHS** runs through official rv32emu and actual AXI RTL, '
    headline += 'including refinement to pass a conservative `1e-8` componentwise error bound. '
    headline += 'All inputs, complete outputs, competitors and measurement conditions are preserved in the report.'
    replace(ROOT.parent/'README.md','README_RESULTS',headline)
    email = f'My RISC-V exact binary64 implementation completes a 1,138-variable engineering solve in {native["cycles"]:,} CPU cycles, '
    email += f'{exact_speedup:.2f}× faster than the fastest measured exact-software alternative with identical scalar floating-point hardware and every solution value bit-identical; '
    email += f'its complete CPU uses {area_reduction:.2f}% fewer LUTs than the reproduced public parallel exact RTL, at {public_extra_cycles:.2f}% more solve cycles.\n\n'
    email += 'The reusable file interface also completes an 82,654-variable original-RHS thermal FEM solve through the current official rv32emu and actual Chisel/AXI RTL. '
    email += f'One refinement reduces its certified componentwise backward-error bound to {thermal["result"]["backward_error_upper"]:.6g}, below 1e-8. '
    email += 'Three engineering domains, ordinary-FMA controls, multiple exact-software alternatives, unfavorable comparator results and three physical seeds are included.'
    replace(DOCS/'INSTRUCTOR_EMAIL_DRAFT.md','EMAIL_RESULT',email)
    print('CANONICAL_REPORTS_RENDERED', exact_speedup, area_reduction)


if __name__ == '__main__':
    main()
