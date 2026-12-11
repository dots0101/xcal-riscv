#!/usr/bin/env python3
"""Offline demonstration: live Windows MP programs + actual RV32 ELF interpretation.

Python 3.10+ standard library. --full also runs the 180 stored MP suite cases.
This launcher does not claim a new RTL, synthesis, QEMU or Arb run.
"""
import argparse
from datetime import datetime, timedelta, timezone
from fractions import Fraction
import hashlib
import importlib.util
import json
from pathlib import Path
import subprocess
import sys

sys.dont_write_bytecode = True
BASE = Path(__file__).resolve().parent
PROJECT = BASE.parent / 'xcal'
LOG = []

def say(s=''):
    LOG.append(str(s))
    print(s, flush=True)

def require(condition, message):
    if not condition:
        raise RuntimeError(message)

def execute(name):
    p = subprocess.run([str(BASE / 'bin' / name)], capture_output=True,
                       text=True, encoding='utf-8', timeout=120)
    require(p.returncode == 0, name + '\n' + p.stderr + '\n' + p.stdout)
    return [json.loads(line) for line in p.stdout.splitlines() if line.strip()]

def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--full', action='store_true')
    args = parser.parse_args()
    evidence = {'timestamp': datetime.now(timezone(timedelta(hours=8))).isoformat(),
                'scope': 'Live host computation and supplied ELF interpretation. Stored certificates are checked arithmetically, not regenerated.',
                'passed': False}
    try:
        say('Xcal 週二展示：實際執行與既有硬體紀錄分開呈現')
        say('本次執行：Windows 主機 MP 程式、Python 解譯實際 RV32 ELF。')
        say('未在此流程重跑：RTL／Yosys／QEMU／FLINT-Arb。\n')
        count = 0
        for line in (PROJECT / 'MANIFEST.sha256').read_text(encoding='utf-8').splitlines():
            expected, name = line.split('  ', 1)
            path = (PROJECT / name).resolve()
            require(path.is_relative_to(PROJECT.resolve()), 'Invalid manifest path')
            require(hashlib.sha256(path.read_bytes()).hexdigest() == expected,
                    'Source/evidence hash mismatch: ' + name)
            count += 1
        say(f'原封包完整性：{count} 個檔案雜湊全部相符。')
        evidence['archive_manifest_checks'] = count

        say('\n[1] 執行 RISC-V 機器碼：同一工作負載的基準／自訂版本')
        spec = importlib.util.spec_from_file_location('xcal_demo_vm', PROJECT / 'tools/rv32emu.py')
        module = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(module)
        pairs = []
        kinds = list(range(9)) if args.full else [5, 6, 8]
        names = ['MAC', 'DIFF', 'TRAP', 'SQRT restoring', 'SQRT Newton',
                 '多項式與導數', '取樣積分', 'FTC 算式', '無號多字乘加']
        for kind in kinds:
            pair = {}
            for variant in ['baseline', 'custom']:
                vm = module.RV32()
                vm.load_elf(PROJECT / f'build/bench/{kind}_{variant}.elf')
                require(vm.run(max_steps=2_000_000) == 0, 'ELF execution failed')
                pair[variant] = {'retired': vm.retired, 'custom_count': vm.custom_count,
                                 'stdout_hex': bytes(vm.stdout).hex()}
            require(pair['baseline']['stdout_hex'] == pair['custom']['stdout_hex'], 'ELF outputs differ')
            pair['kind'] = kind
            pairs.append(pair)
            say(f"{names[kind]}：{pair['baseline']['retired']:,} → {pair['custom']['retired']:,} 條退休指令；輸出相同；執行 {pair['custom']['custom_count']:,} 條自訂指令。")
        say('上述是剛才解譯 ELF 得到的指令數，不是 RTL 時脈數。')
        evidence['live_elf_pairs'] = pairs

        say('\n[2] 實際計算 li 的根與 Gaussian 積分：128／256／512 位元')
        original = json.loads((PROJECT / 'results/mp_validation.json').read_text(encoding='utf-8'))
        demos = []
        for bits in [128, 256, 512]:
            row = execute(f'demo_{bits}.exe')[0]
            expected = next(r['host'] for r in original['records'] if r['precision_bits'] == bits)
            require(row == expected, f'MP {bits}-bit output differs from recorded output')
            demos.append(row)
            say(f"{bits} bits：li 根 = {row['li_root']}")
            say(f"  Newton {row['root_iterations']} 次；li 積分評估 {row['li_integrand_evaluations']:,} 次；與封包紀錄相符。")
        optimized = demos[-1]
        say('512-bit Gaussian 積分 = ' + optimized['gaussian_integral'])
        say('這部分是在 Windows 主機跑同一套 C 數值層；不是在主機宣稱 RV32 硬體加速。')
        evidence['live_host_mp'] = demos

        say('\n[3] 控制變因：Newton 停滯策略與節點快取')
        old = execute('old_newton.exe')[0]
        no_cache = execute('no_cache.exe')[0]
        numerical = ['precision_bits', 'li_root', 'li_residual', 'gaussian_integral', 'euler_gamma', 'status']
        require(all(all(row[k] == optimized[k] for k in numerical) for row in [old, no_cache]),
                'Ablation changed numerical outputs')
        reduction = 100 * (1 - optimized['li_integrand_evaluations'] / old['li_integrand_evaluations'])
        say(f"Newton 積分評估：{old['li_integrand_evaluations']:,} → {optimized['li_integrand_evaluations']:,}，減少 {reduction:.3f}%；數值相同。")
        say(f"節點生成：{no_cache['generated_nodes']:,} → {optimized['generated_nodes']:,}；重用 {optimized['reused_nodes']:,} 次；數值相同。")
        evidence['live_host_ablations'] = {'old_newton': old, 'no_cache': no_cache,
                                         'optimized': optimized, 'callback_reduction_percent': reduction}

        say('\n[4] 將本次輸出與封包既有的嚴格參考區間比對')
        stored = json.loads((PROJECT / 'results/highprec.json').read_text(encoding='utf-8'))
        checked = 0
        for demo in demos:
            for field, group, case in [('li_root', 'roots', 'li_root_512_digits'),
                                       ('gaussian_integral', 'integrals', 'gaussian_512_digits')]:
                ref = next(r for r in stored[group] if r['case'] == case)
                text = demo[field]
                value = Fraction(text)
                half = Fraction(1, 2 * 10 ** len(text.split('.')[1]))
                lo, hi = Fraction(ref['exact_lower_bound']), Fraction(ref['exact_upper_bound'])
                require(value-half < lo <= hi < value+half, 'Rounding-cell comparison failed')
                checked += 1
        say(f'{checked} 個新算出的字串，其捨入範圍均包含所存參考區間。')
        say('本步沒有重新產生 Arb 證書；證書產生程式與原始區間在 xcal/tools 和 xcal/results。')
        evidence['fresh_strings_vs_stored_intervals'] = checked

        if args.full:
            say('\n[5] 執行三種精度的完整 MP suite，共 180 個案例')
            suites = []
            for bits in [128, 256, 512]:
                rows = execute(f'suite_{bits}.exe')
                expected = next(s['host_results'] for s in original['elementary_and_improper_suites']
                                if s['precision_bits'] == bits)
                require(rows == expected, 'MP suite differs from stored results')
                say(f'{bits} bits：{len(rows)} 個輸出與封包紀錄相符。')
                suites.append({'bits': bits, 'cases': len(rows), 'matched': True})
            evidence['live_mp_suites'] = suites

        say('\n既有硬體紀錄（此處讀檔，不重新模擬）：')
        core = json.loads((PROJECT / 'results/core_benchmarks.json').read_text())
        row = next(r for r in core['benchmarks'] if r['kind'] == 5)
        say(f"多項式／導數 RTL：{row['baseline_cycles']:,} → {row['custom_cycles']:,} cycles。")
        synth = json.loads((PROJECT / 'results/core_synthesis.json').read_text())
        say(f"CPU generic hardware cells：{synth['base']['hardware_cells']:,} → {synth['xcal']['hardware_cells']:,}。")
        say('MP 的完整 RTL 時間、Fmax、功耗仍未量測。')
        evidence['passed'] = True
        say('\n展示全部完成。詳細輸出已保存至 demo-results.json；文字記錄為 demo-transcript.txt。')
        return 0
    except Exception as exc:
        evidence['error'] = str(exc)
        say('展示停止：' + str(exc))
        return 1
    finally:
        (BASE / 'demo-results.json').write_text(json.dumps(evidence, ensure_ascii=False, indent=2), encoding='utf-8')
        (BASE / 'demo-transcript.txt').write_text('\n'.join(LOG) + '\n', encoding='utf-8')

if __name__ == '__main__':
    raise SystemExit(main())
