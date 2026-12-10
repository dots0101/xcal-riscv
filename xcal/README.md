> **歷史版本說明（2026-12-06）**：目前版本請由[專案首頁](../README.md)進入[中文講解](../docs/CURRENT_GUIDE_ZH_TW.md)或[英文報告](../docs/REPORT.md)。下文保留原始封裝的狀態。`make build/test/verify` 已改用目前流程；原始流程使用 `legacy-build/legacy-test/legacy-verify/legacy-package`。

# Xcal：RISC-V 微積分指令擴充與數值運算系統

本專案包含 **RV32IM 處理器、六條 Xcal 擴充指令、初等函數原始碼、
自動微分、定積分、瑕積分、柯西主值、任意精度求根，以及區間數值證書**。
所有硬體功能都有可合成 SystemVerilog；軟體會編譯成真正的 RV32 ELF。
`li(x)` 的計算與求根使用共用積分器。

## 閱讀入口

| 文件 | 內容 |
|---|---|
| [設計與數學說明](docs/DESIGN_ZH_TW.md) | 題目對應、數值方法、主值定義、最佳化證明與架構選擇 |
| [可重現實測結果](docs/RESULTS_ZH_TW.md) | 實際 RTL 時脈數、精度驗證、形式證明及原始紀錄對應 |
| [ISA 規格](SPEC.md) | 逐位編碼、完整算術語意、非法指令與暫存器規則 |
| [CPU 實作](rtl/CORE.md) | IF/ID/EX/MEM/WB、多週期控制、記憶體、例外、乘除法 |
| [運算單元](rtl/README.md) | 資料路徑、握手、延遲、吞吐量、平方根與捨入證明 |
| [高精度證書介面](docs/HIGHPREC.md) | 表達式、分段、主值、無窮界、精度、求根與證書 |

## 立即計算

Python 3.10 以上，安裝固定版本的驗證套件：

```sh
python3 -m venv .venv
. .venv/bin/activate
python3 -m pip install -r requirements-highprec.txt
```

Gaussian 積分定義的函數：

```sh
python3 tools/highprec.py integrate --expr 'exp(-x*x)' --a 0 --b 1 --digits 100
```

直接從對數積分的主值定義計算：

```sh
python3 tools/highprec.py integrate --expr '1/log(x)' --a 0 --b 2 --pv 1 --digits 100
```

透過共用積分器，求 `li(x)` 的非平凡實根：

```sh
python3 tools/highprec.py root --expr 'li(x)' --lo 1.1 --hi 2 --digits 512 \
  --json results/my_li_root.json
```

多個極點、較高階奇數極點與無窮遠主值：

```sh
python3 tools/highprec.py integrate --expr '1/(x*x-1)' --a=-2 --b 2 --pv=-1,1 --digits 100
python3 tools/highprec.py integrate --expr '1/x^3+1/x' --a=-1 --b 2 --pv 0 --digits 100
python3 tools/highprec.py integrate --expr 'x/(1+x*x)' --a=-inf --b inf --pv-infinity --digits 100
```

以積分定義的函數也能直接求根，例如 \(\int_0^x e^{-t^2}\,dt=1/2\)：

```sh
python3 tools/highprec.py root --expr 'exp(-x*x)' --integral-a 0 --target '1/2' \
  --lo 0 --hi 1 --digits 100
```

這些命令輸出數值、誤差上界、精確有理數上下界、工作精度與實際積分次數。
`--digits N` 要求輸出十進位數的絕對誤差至多 \(10^{-N}\)；
區間不含零時，另外要求相對誤差至多 \(10^{-N}\)。
普通瑕積分與柯西主值是不同 API 語意；例如普通 `1/x` 積分與 `1/x^2` 的主值
不會被填上有限答案。

## 編譯與執行真正的 RISC-V 程式

建置需要 C 編譯器、GNU Make、`riscv64-unknown-elf-gcc`（含 RV32 multilib）、
`qemu-riscv32`、Icarus Verilog 與 Yosys。實測工具版本列在結果文件。
Debian/Ubuntu 可使用套件 `build-essential gcc-riscv64-unknown-elf qemu-user iverilog yosys`。

```sh
make build
make verify
```

`make verify` 重新執行軟體參考、QEMU、Xcal 指令模擬、RTL、SAT 等價證明、
綜合及高精度證書驗證，會將命令和結果寫入 `results/verification_run.json`。
任意精度的逐條指令執行會處理數十億條指令；進度記錄在 `results/reproduce/`。
`make optimizations` 另外重跑相同程式的 Newton 與節點快取消融比較；
`make package` 核對證據與原始碼雜湊後建立含逐檔校驗清單的 ZIP。

也可分別執行：

```sh
qemu-riscv32 build/mp-rv32/mp_demo_512.elf
build/rv32fast build/mp-rv32-xcal/mp_demo_512.elf --max-steps 100000000000
python3 tools/test_core.py build/bench/5_custom.elf --json results/my_core.json
python3 tools/test_rtl.py --formal --synth
python3 tools/test_core.py --selftest
python3 tools/test_core.py --benchmarks
python3 tools/test_core.py --synth
```

QEMU 執行 RV32IM 軟體基準；包含自訂編碼的 ELF 由 Xcal 指令模擬器或實際 RTL
處理器執行。兩者均從 ELF 的機器碼取指，計算函數不會被替換成主機數學呼叫。

## 六條指令

`CUSTOM-0 = 0x0b`，32 位 R4 編碼，三個明確來源與一個目的暫存器。

| 指令 | 工作 |
|---|---|
| `xmac.qF` | 融合定點乘加、一次 nearest-even 捨入及飽和 |
| `xdiff.qF` | 差值乘縮放因子；支援差分與更新 |
| `xtrap.qF` | 一個梯形面積，保留完整加法進位後才捨入 |
| `xsqrt.uqF` | 整個可表示非負輸入域的精確向下平方根 |
| `xumac.lo` | 無號 32 位 limb 乘加的低 32 位 |
| `xumac.hi` | 同一無號乘加的高 32 位 |

前四條的 \(F\) 為 8、16、24、30。後兩條用於任意精度尾數的乘法與進位，
實際加速初等函數、積分與求根所共用的 libbf 運算。

## 原始碼與授權

本專案的 ISA、RTL、積分、主值、AD、求根、測試與工具採 MIT 授權。
binary64 初等函數收錄 **musl 1.2.5** 的原始實作；任意精度收錄
**libbf 2025-06-03** 的原始實作，並附上原作者授權、來源與 SHA-256 清單。
穩定複合公式、RV32 移植、記憶體配置器與 Xcal 加速接點在專案中可直接檢查。
建置不連結系統 `libm`，也不需要 target libc。

`MANIFEST.sha256` 記錄交付封包內每個檔案的雜湊；解壓後可用
`sha256sum -c MANIFEST.sha256` 核對。

