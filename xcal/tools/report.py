#!/usr/bin/env python3
# SPDX-License-Identifier: MIT
"""Build the Chinese results document directly from checked evidence files."""
import hashlib,json
from pathlib import Path
ROOT=Path(__file__).resolve().parents[1]
NAMES=['定點 MAC','縮放差分','梯形面積','平方根：restoring 軟體基準','平方根：Newton 軟體基準',
       '多項式值與自動微分','取樣資料積分','截圖 FTC 算式','無號 limb MAC']
def read(name):return json.loads((ROOT/'results'/name).read_text())
def main():
    math=read('math_accuracy.json');rv=read('math_rv32.json');cal=read('calculus.json')
    ad=read('automatic_differentiation.json');modes=read('integral_modes.json');mp=read('mp_validation.json')
    rtl=read('rtl_test.json');sat=read('rounding_formal.json');syn=read('synthesis.json')
    core=read('core_benchmarks.json');isa=read('core_selftest.json');cs=read('core_synthesis.json')
    hp=read('highprec.json');fast=read('fast_interpreter.json')
    for name,r in [('math',math),('rv32 math',rv),('calculus',cal),('AD',ad),('integral modes',modes),
        ('MP',mp),('RTL',rtl),('SAT',sat),('core',core),('core ISA',isa),('fast interpreter',fast)]:
        if not r.get('passed',r.get('all_passed',False)):raise SystemExit('Evidence not passed: '+name)
    if hp['tests']['status']!='all_passed':raise SystemExit('Certified frontend tests did not pass')
    lines=['# Xcal 實際驗證與性能結果','',
        '此文件由 `python3 tools/report.py` 直接讀取 `results/*.json` 產生。數字對應實際執行，原始紀錄一併交付。','',
        '## 1. 功能驗證','',
        '| 項目 | 已通過的驗證 | 原始紀錄 |','|---|---|---|',
        f'| binary64 初等函數 | {math["total_cases"]:,} 個高精度比對及 signed-zero 案例，56 個 API；本測試集最大 {max(x["max_ulp"] for x in math["functions"].values())} ULP | `math_accuracy.json` |',
        f'| 真實 RV32 初等函數 | {rv["cases"]:,} 個案例，與已驗證 host 結果位元一致 | `math_rv32.json` |',
        f'| 定點原語 | {cal["fixed_point_arithmetic_checks"]:,} 個獨立整數 oracle 比對 | `calculus.json` |',
        f'| 軟體平方根 | {cal["sqrt_checks"]:,} 個案例，兩種實作皆與 `isqrt` 一致 | `calculus.json` |',
        f'| 前向 AD | {ad["checks"]:,} 個案例，包含 active singularity | `automatic_differentiation.json` |',
        '| 普通積分與主值分離 | 無窮遠奇函數、三階極點、偶階極點、極小輸入 li；host/QEMU 一致 | `integral_modes.json` |',
        f'| Xcal RTL | {rtl["cases"]:,} 個案例、{rtl["backpressure_checks"]:,} 次協定檢查、{rtl["cancellations"]} 次取消 | `rtl_test.json` |',
        f'| 完整 CPU | {isa["program_runs"]} 次測試程式；{isa["standard_expected_words"]:,} 個標準 ISA 結果、{isa["custom_expected_words"]} 個自訂結果 | `core_selftest.json` |',
        '| 捨入形式證明 | 全部 2^68 組輸入等價 | `rounding_formal.json` |',
        f'| 任意精度 C | {mp["elementary_and_improper_suite"]["cases"]} 個初等函數、積分、主值與一般求根案例，128/256/512位元合計 {sum(s["cases"] for s in mp.get("elementary_and_improper_suites",[mp["elementary_and_improper_suite"]]))} 次比對；各精度根另測 | `mp_validation.json` |',
        f'| 區間證書前端 | {hp["tests"]["groups"]} 組回歸測試 | `highprec.json` |','',
        'ULP 數字是此高精度測試集的觀測最大值；bit-exact、形式證明與嚴格區間界各自有不同證據，未混用。','',
        '## 2. 實際 clocked RTL 性能','',
        '每個 benchmark 執行 128 次核心工作；兩版使用同一編譯器、最佳化旗標、輸入與 CPU。初始化、迴圈、函數計算、取樣、輸出都計入。記憶體為單一32位埠，零額外 wait cycle；CPU 的 IF/MEM 週期本身仍計入。18 個 ELF 執行的結果逐位元相同。','',
        '| 工作 | RV32IM 基準週期 | Xcal 週期 | 週期比 | 基準 instret | Xcal instret |',
        '|---|---:|---:|---:|---:|---:|']
    for row in core['benchmarks']:
        lines.append(f'| {NAMES[row["kind"]]} | {row["baseline_cycles"]:,} | {row["custom_cycles"]:,} | {row["cycle_speedup"]:.3f}× | {row["baseline_instret"]:,} | {row["custom_instret"]:,} |')
    lines+=['','來源：`results/core_benchmarks.json` 與 `results/core/`。這是 RTL 時脈數比；ECALL 例外不增加 instret。','',
        '## 3. 電路最佳化與成本','',
        f'- 六指令單元：{syn["magnitude"]["generic_cells"]:,} → {syn["optimized"]["generic_cells"]:,} generic cells，減少 {syn["removed_cells"]:,}（{syn["reduction_percent"]:.3f}%）。',
        f'- 等價證明：{sat["method"]}；{sat["unconstrained_input_bits"]} 個無約束輸入位元，{sat["combinations"]} 組輸入。',
        '- 平方根以迭代不變量證明向下平方根語意；RTL 的獨立整數 oracle 另外驗證實作。',
        f'- 基本 CPU 硬體 cell 計數：{cs["base"].get("hardware_cells",cs["base"]["generic_cells"]):,}；加入 Xcal：{cs["xcal"].get("hardware_cells",cs["xcal"]["generic_cells"]):,}；差額 {cs.get("added_hardware_cells",cs["added_generic_cells"]):,}。',
        '- 基本 M 的33×33乘法器及 Xcal 的33×32乘法器都納入成本；綜合後沒有行為式除法、模數或冪次原語。','',
        '完整分類及 metadata 計數見 `core_synthesis.json`。cell 數是 Yosys/ABC 相同 generic mapping 的輸出；RTL 週期、instruction retirement 與此電路成本分別報告。','',
        '## 4. 真正 RV32 任意精度程式','',
        '下表程式包含 li 求根、Gaussian 積分、Euler 常數計算及輸出。baseline 與 Xcal 均從 ELF 逐條執行；Xcal 版透過多字尾數乘加執行新增指令。','',
        '| 尾數精度 | 根輸出有效數字 | 求根迭代 | 基準 instret | Xcal instret | 指令減少 |',
        '|---|---:|---:|---:|---:|---:|']
    for row in mp['records']:
        comp=row.get('xcal_comparison');host=row['host']
        if comp:
            a=comp['baseline']['retired_instructions'];b=comp['xcal']['retired_instructions']
            lines.append(f'| {row["precision_bits"]} bits | {row["printed_significant_digits"]} | {host["root_iterations"]} | {a:,} | {b:,} | {(1-b/a)*100:.3f}% |')
        else:
            lines.append(f'| {row["precision_bits"]} bits | {row["printed_significant_digits"]} | {host["root_iterations"]} | 未在此紀錄執行 | 未在此紀錄執行 | — |')
    r512=max(mp['records'],key=lambda item:item['precision_bits'])
    h=r512['host']
    lines+=['','512-bit 程式輸出的根：','','```text',h['li_root'],'```','',
        f'同一程式 li 函數共呼叫積分器 {h["li_quadrature_calls"]} 次，積分函數實際求值 {h["li_integrand_evaluations"]:,} 次。',
        f'整個 demo 共產生 {h.get("generated_nodes",0):,} 個節點、重用 {h.get("reused_nodes",0):,} 次。',
        '浮點狀態的 `BF_ST_INEXACT=16` 表示結果經有限精度捨入，是正常狀態；失敗位元與未收斂狀態另行檢查。','']
    if (ROOT/'results/mp_newton_ablation.json').exists():
        ab=read('mp_newton_ablation.json')
        if not ab['passed'] or ab['source_sha256']!=hashlib.sha256((ROOT/'src/xc_mp.c').read_bytes()).hexdigest():
            raise SystemExit('Refresh tools/bench_mp_newton.py for the current source')
        lines+=['### Newton 精度排程消融','',
            f'相同最終程式、快取、算術及精度排程下，保留只因中間捨入而停滯的 Newton 近似，將 li 積分的 callback 評估從 {ab["baseline"]["li_integrand_evaluations"]:,} 減到 {ab["optimized"]["li_integrand_evaluations"]:,}（少 {ab["li_callback_reduction_percent"]:.3f}%），全部數值輸出相同。',
            '來源：`results/mp_newton_ablation.json`；命令：`python3 tools/bench_mp_newton.py`。','']
    if (ROOT/'results/mp_cache_ablation.json').exists():
        ab=read('mp_cache_ablation.json')
        if not ab['passed']:raise SystemExit('Cache ablation did not pass')
        for name,digest in ab['source_sha256'].items():
            if hashlib.sha256((ROOT/name).read_bytes()).hexdigest()!=digest:
                raise SystemExit('Cache ablation source is stale: '+name)
        lines+=['### 快取與 ISA 分別比較','',
            '三版使用相同最終來源與 allocator；每次從空 context 開始，首次建表、快取管理及釋放成本均計入。','',
            '| 512-bit demo | 實際 instret |','|---|---:|',
            f'| RV32IM、節點快取關閉 | {ab["uncached_rv32"]["retired_instructions"]:,} |',
            f'| RV32IM、節點快取開啟 | {ab["cached_rv32"]["retired_instructions"]:,} |',
            f'| Xcal、節點快取開啟 | {ab["cached_xcal"]["retired_instructions"]:,} |','',
            f'只開快取減少 {ab["cache_only_reduction_percent"]:.3f}% 指令；在相同快取設定下使用 XUMAC 再減少 {ab["xumac_only_reduction_percent"]:.3f}%；兩者合計相對第一版減少 {ab["combined_reduction_percent"]:.3f}%。',
            '來源：`results/mp_cache_ablation.json`；命令：`python3 tools/bench_mp_cache.py --bits 512`。','']
    lines+=['## 5. 嚴格誤差證書','',
        '| 根案例 | 要求十進位精度 | 工作位元 | 共用積分呼叫 | 唯一性 |',
        '|---|---:|---:|---:|---|']
    for row in hp['roots']:
        if row.get('status')!='certified':raise SystemExit('Uncertified root evidence')
        lines.append(f'| {row.get("case",row.get("expression","root"))} | {row["requested_digits"]} | {row["working_precision_bits"]} | {row.get("quadrature_calls",0)} | {"已證明" if row.get("unique_on_initial_bracket") else "未主張"} |')
    native=hp.get('native_mp_string_certificates',{})
    if native.get('passed'):
        lines+=['',f'另外以嚴格參考區間檢查了 {len(native["checks"])} 個 native MP 根與Gaussian輸出字串：整段真值區間均落在各字串的最近捨入範圍內，確認輸出的全部十進位字串正確捨入。']
    lines+=['','主值與瑕積分的全部 exact rational bounds、十進位數值、誤差上界與演算法紀錄保存在 `results/highprec.json`。證書產生器可重新執行。',
        '求根測試包含跨極點、跨 atan/tan 跳躍、原始函數定義域，以及真實端點位於根外側但有限精度 ball 重疊根的反例。','',
        '## 6. 輸出可信度與可重現性','',
        '原始測試在各層使用不同 oracle：Python 任意整數、mpmath、QEMU、clocked RTL 與 Arb 區間。C 與硬體間的位元一致性、形式邏輯的全輸入等價性，以及積分真值的嚴格誤差界各有相應檔案。',
        '使用 `make build` 與 `make verify` 重新產生結果；`make report` 重建本文件。每個完整驗證命令、退出碼與原始碼雜湊見 `results/verification_run.json`。','']
    (ROOT/'docs/RESULTS_ZH_TW.md').write_text('\n'.join(lines))
    print('Generated docs/RESULTS_ZH_TW.md from passed evidence')
if __name__=='__main__':main()
