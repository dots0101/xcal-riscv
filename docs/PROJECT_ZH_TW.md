> Historical experiment record. The [current English report](REPORT.md) and [中文入門](CURRENT_GUIDE_ZH_TW.md) provide the unified current result. Numerical tables below preserve their original experiment scope.

> **歷史版本說明（2026-12-06）**：最新擴充、實測與限制請見 [2026-12-10 完整報告](REFINEMENT_REPORT.md)。下文保留當時狀態。

# Xcal：RISC-V 數值運算擴充的實作、驗證與成本效益評估

> 計算機結構專題進度報告｜2026-12-08 討論用版本  
> 更新：2026-12-06｜作者：[dots0101](https://github.com/dots0101)  
> 程式碼：[dots0101/xcal-riscv](https://github.com/dots0101/xcal-riscv)

[TOC]

## 1. 研究問題與目前進度

本專題研究：**對定點與任意精度的數值工作負載，哪些底層算術值得做成 RISC-V 自訂指令？在維持相同結果契約的條件下，軟體優化與指令擴充各能減少多少工作，額外硬體成本是否值得？**

現有原型包含六條自訂指令、多週期 RV32IM CPU、定點數值核心、binary64 數值函式、任意精度積分與求根，以及獨立的高精度區間驗證前端。軟體可產生實際 RV32 ELF，RTL 包含指令解碼、暫存器讀取、等待和寫回流程。

目前已取得特定工作負載的指令數、RTL 週期與 generic cell 統計，也重現了任意精度輸出及兩項軟體優化的對照結果。**完整成本效益仍是待回答的研究問題**：尚需拆分 XUMAC-only 的硬體成本、補足正常數值範圍測試，並建立任意精度核心的 RTL 週期量測。

## 2. 整體系統

```mermaid
flowchart TD
  A[定點多項式、導數、取樣積分] --> B[C wrapper 與 RV32 ELF]
  B --> C[RV32IM + Xcal 多週期 CPU]
  D[任意精度初等函數、積分、求根] --> E[libbf 32-bit limb]
  E --> F[七處無號乘加接點]
  F --> B
  G[binary64 函式、AD、Gauss–Kronrod] --> H[數值功能與測試]
  I[主機端 FLINT / Arb 前端] --> J[有理數區間與誤差證書]
  D --> K[目標程式十進位輸出]
  J --> L[輸出捨入區間核對]
  K --> L
```

| 層次 | 實作內容 | 主要原始碼 |
|---|---|---|
| ISA 與軟體介面 | 六條指令、C reference、內嵌組語 wrapper | [SPEC.md](https://github.com/dots0101/xcal-riscv/blob/main/xcal/SPEC.md)、[xcal.h](https://github.com/dots0101/xcal-riscv/blob/main/xcal/include/xcal.h)、[xcal_ref.c](https://github.com/dots0101/xcal-riscv/blob/main/xcal/src/xcal_ref.c) |
| 硬體 | Xcal 運算單元、ready/valid、flush、多週期 CPU 整合 | [xcal_unit.sv](https://github.com/dots0101/xcal-riscv/blob/main/xcal/rtl/xcal_unit.sv)、[rv32_xcal_core.sv](https://github.com/dots0101/xcal-riscv/blob/main/xcal/rtl/rv32_xcal_core.sv) |
| binary64 數值層 | musl 初等函數、本地穩定複合公式、自動微分、積分、求根 | [src](https://github.com/dots0101/xcal-riscv/tree/main/xcal/src)、[設計說明](https://github.com/dots0101/xcal-riscv/blob/main/xcal/docs/DESIGN_ZH_TW.md) |
| 任意精度數值層 | libbf、tanh–sinh 積分、li、求根、節點快取、RV32 runtime | [xc_mp.c](https://github.com/dots0101/xcal-riscv/blob/main/xcal/src/xc_mp.c)、[build_mp.py](https://github.com/dots0101/xcal-riscv/blob/main/xcal/tools/build_mp.py) |
| 獨立驗證 | 定義域檢查、奇點與主值處理、尾界、區間 Newton、數值證書 | [highprec.py](https://github.com/dots0101/xcal-riscv/blob/main/xcal/tools/highprec.py)、[HIGHPREC.md](https://github.com/dots0101/xcal-riscv/blob/main/xcal/docs/HIGHPREC.md) |

binary64 與 Python/Arb 前端具有功能和驗證價值；目前沒有把這兩層的全部運算宣稱為受到 Xcal 定點指令加速。

## 3. 指令設計與 CPU 整合

使用 CUSTOM-0 opcode `0x0b`，採三個來源暫存器的 R4 編碼。定點格式支援 `F = 8, 16, 24, 30`。下表的 A、B、C 在前三列為有號 32-bit 整數，U 表示無號解讀；RNE 為 round-to-nearest, ties-to-even，SAT 為截斷至有號 32-bit 可表示範圍。

| 指令 | 算術契約 |
|---|---|
| `xmac.qF` | `SAT(RNE((A × B + C × 2^F) / 2^F))` |
| `xdiff.qF` | `SAT(RNE((A − B) × C / 2^F))` |
| `xtrap.qF` | `SAT(RNE((A + B) × C / 2^(F+1)))` |
| `xsqrt.uqF` | `floor(sqrt(U(A) × 2^F))` |
| `xumac.lo` | `U(A) × U(B) + U(C)` 的低 32 位 |
| `xumac.hi` | 同一無號乘加的高 32 位 |

前三條使用寬中間值，只在最後捨入與飽和。例如 Q16 的 `200 × 200 − 10000` 最終結果 30000 可表示；若先把乘法飽和再相加，會得到不同且不符合本指令契約的結果。

飽和的意義是超過端點時截斷，並不代表數學結果仍然精確。Q16 的可表示範圍為 `[-32768, 32767.99998474121]`，量化間距為 `1/65536`。XUMAC 使用精確的無號整數乘加，不走定點飽和路徑。

CPU 是**單發射多週期設計**，狀態包括取指、解碼、執行、記憶體、寫回及乘除法／Xcal 等待；並非五級管線。整合工作包含第三來源讀取、來源與目的暫存器重疊時的正確讀取、`x0`、非法編碼、記憶體介面、取消及等待協定。Xcal 單元內部共用乘法資料路徑；基礎 M 擴充仍有自己的乘法器。

XUMAC 的低／高兩條是兩次獨立指令執行，沒有隱藏的配對累加器。這項設計的硬體與指令成本必須納入後續比較。

## 4. 專題的實作貢獻

### 4.1 把數值語意落實到 ISA 與 CPU

工作涵蓋規格、C reference、指令編碼、可合成運算單元、CPU 整合及測試。可從 C wrapper 追到 ELF 的自訂機器碼，再追到 RTL 的等待與寫回。這建立了一條可以量測和核對的完整實作路徑。

### 4.2 任意精度應用與硬體原語的連接

libbf 提供既有的任意精度算術。本專案使用 32-bit limb，於建置時產生改寫副本，把七處 limb 乘加接到 `xcal_umac64`，涵蓋 schoolbook 乘法、進位／基數轉換及 FFT 結果重建。原始第三方檔案保留。

因此 XUMAC 的工作負載涵蓋初等函數、積分與求根，不只是一個獨立乘加迴圈。對應位置：[七處替換](https://github.com/dots0101/xcal-riscv/blob/main/xcal/tools/build_mp.py#L33)、[64 位 wrapper](https://github.com/dots0101/xcal-riscv/blob/main/xcal/include/xcal.h#L31)。

### 4.3 數值層與可重現的軟體優化

本地任意精度數值層實作穩定複合公式、tanh–sinh 積分、`li` 的積分表示、逐步提高精度的 Newton 求根及節點快取。

兩項控制變因比較如下，數值輸出保持一致：

| 比較 | 對照版本 | 目前版本 | 指標意義 |
|---|---:|---:|---|
| Newton 在中間精度發生捨入停滯時的處理 | 33,249 | 12,823 | li integrand 評估次數，減少 61.433% |
| 關閉／開啟節點快取 | 7,128 | 3,549 | 節點生成次數，另有 3,579 次重用 |

Newton 改動讓在中間工作精度已無法改變的近似值保留下來，待精度增加後繼續，避免不必要地回到二分。節點快取以工作精度與 dyadic 網格為鍵，重用規格化節點及權重；快取預算為 1 MiB。

上述結果已於 2026-12-06 在 Windows 主機重跑。這是本實作內的改善，不是發明 Newton、tanh–sinh 或快取，也不是相對所有成熟函式庫的最優性證明。

### 4.4 捨入資料路徑的縮減

以算術右移的商／餘數關係處理正負數 nearest-even 捨入，取代先取絕對值、計算後恢復符號的結構。封包的同條件 generic synthesis 紀錄為 **10,720 → 10,281 cells，減少 4.095%**。

封包同時保留 SAT 等價檢查；證明範圍是捨入電路的 65-bit 累加值、2-bit 格式與 1-bit half 控制，共 68 個輸入位元。這不等於整顆 CPU 已完成形式證明。來源：[運算單元](https://github.com/dots0101/xcal-riscv/blob/main/xcal/rtl/xcal_unit.sv#L52)、[證明流程](https://github.com/dots0101/xcal-riscv/blob/main/xcal/tools/test_rtl.py#L126)。

### 4.5 把數值正確性納入驗證

主機端前端使用 FLINT/Arb 的區間後端，並加入原式定義域保留、奇點分析、普通瑕積分與柯西主值的區分、無窮尾界、區間 Newton，以及十進位輸出誤差檢查。

這一層的價值是建立可檢查的誤差界與拒絕條件。普通 `1/x` 的瑕積分不應被主值答案取代，偶數階發散極點也不能直接當成有限主值。Arb 的區間算術與積分演算法屬於既有函式庫；本專題的工作在輸入語意、轉換、驗證流程及與目標程式輸出的連接。

## 5. 量測結果與可支持的結論

### 5.1 定點與整數核心

| 工作負載 | RV32IM 退休指令 | Xcal 退休指令 | 封包 RTL cycles：RV32IM → Xcal |
|---|---:|---:|---:|
| 多項式與導數 | 67,564 | 5,686 | 278,625 → 28,908 |
| 取樣積分 | 9,244 | 5,411 | 37,762 → 22,812 |
| 無號 limb 乘加 | 3,871 | 3,487 | 15,756 → 14,732 |

每組基準與自訂版本使用相同輸入，已於本次重跑確認輸出相同、實際執行自訂指令。退休指令由 Python 解譯現有 ELF 重新得到；RTL cycles 引用原封包紀錄，**本次沒有重跑 RTL**。此 RTL 記錄採零額外等待週期的記憶體條件；不同系統的記憶體延遲會改變結果。

原始資料：[退休指令與輸出重跑](https://github.com/dots0101/xcal-riscv/blob/main/demo/demo-results.json)、[RTL benchmarks](https://github.com/dots0101/xcal-riscv/blob/main/xcal/results/core_benchmarks.json)。

### 5.2 任意精度工作負載

封包中 512-bit MP 工作負載的退休指令數：

| 版本 | 退休指令數 |
|---|---:|
| RV32IM，關閉節點快取 | 19,160,340,120 |
| RV32IM，開啟節點快取 | 14,024,607,521 |
| Xcal，開啟節點快取 | 12,453,564,706 |

快取單獨使退休指令減少 **26.804%**；保持快取相同時，XUMAC 再使退休指令減少 **11.202%**；第三組相對第一組合計減少 **35.003%**。百分比有不同分母，不能直接相加。這些是退休指令數，尚不能換稱為實際時間加速。

長程 MP 的 RV32 指令計數取自封包既有紀錄，本次沒有重新執行數十億條指令。主機端 128、256、512-bit 計算及各 60 個測例則已重新編譯和執行，輸出與原紀錄一致。512-bit 精度與高精度前端的 512 位十進位要求是不同概念。

原始資料：[快取消融](https://github.com/dots0101/xcal-riscv/blob/main/xcal/results/mp_cache_ablation.json)、[MP 驗證紀錄](https://github.com/dots0101/xcal-riscv/blob/main/xcal/results/mp_validation.json)。

### 5.3 硬體成本

封包 CPU generic synthesis 的 hardware cell 統計為 **RV32IM 21,086 → 完整 Xcal 33,009，增加 56.545%**。目前沒有實體布局面積、Fmax 或功耗資料。

這個成本包含全部六條指令；MP 應用主要使用 XUMAC。因此不能把完整擴充的成本直接當成 XUMAC-only 的成本，也不能把 11.202% 退休指令減少當成 11.202% 時間加速。後續必須做指令子集的成本拆分。

原始資料：[CPU synthesis](https://github.com/dots0101/xcal-riscv/blob/main/xcal/results/core_synthesis.json)、[單元 synthesis](https://github.com/dots0101/xcal-riscv/blob/main/xcal/results/synthesis.json)。

## 6. 驗證範圍與重現狀態

| 項目 | 2026-12-06 的狀態 |
|---|---|
| 原封包完整性 | 339 個 MANIFEST 項目全部符合，含 manifest 共保留 340 檔 |
| C reference 與獨立有理數／整數平方根對照 | 82,136 個案例，未發現不符 |
| RV32 ELF | 9 組基準／自訂、共 18 個 ELF 重新解譯，輸出與計數相符 |
| MP 主機程式 | 128／256／512-bit 示範及共 180 個 suite 案例重跑，與原紀錄相符 |
| Newton 與快取對照 | 重跑，數值輸出相同，工作量差異重現 |
| 區間紀錄與輸出 | 30 份既有證書做有理數一致性檢查；6 個新產生的 MP 字串通過既有參考區間的捨入核對 |
| RTL、Yosys、QEMU、Arb 證書生成 | 封包有既有紀錄；本次環境未重跑 |

輸出與既有紀錄相符，表示重現了紀錄中的結果；不等同於本次重新使用獨立高精度 oracle 驗證所有案例。既有證書的算術核對也不等同於重新產生 Arb 證書。

程式碼審查涵蓋 45 個第一方來源檔與 12 個本地第三方介接／runtime 檔；上游函式庫本體未全部逐行重新審查。完整證據保留在 [audit](https://github.com/dots0101/xcal-riscv/tree/main/demo/audit) 與 [原始 results](https://github.com/dots0101/xcal-riscv/tree/main/xcal/results)。

## 7. 已知限制與待完成實驗

### 7.1 補正常範圍與邊界輸入

現有 Q16 MAC／DIFF／TRAP 的三個獨立 benchmark，各 128 次操作全部實際飽和，對一般數值運算的代表性不足。多項式／導數的 2,048 次及取樣積分的 384 次已測算術則未飽和。

下一步把輸入分為正常範圍、捨入邊界及飽和區域，讓基準與自訂版本使用相同輸入和契約，分別呈現錯誤、指令數與週期。不能由單一全飽和測試推廣到一般工作負載，也不能由它否定所有未飽和測試。

### 7.2 拆分硬體成本

在相同綜合條件下比較：**基礎 RV32IM／僅 XUMAC／完整 Xcal**。先取得各版本 cell 統計與 kernel cycles，再評估是否需要全套指令。這組消融實驗尚未完成。

### 7.3 建立 MP 的硬體週期證據

先選擇短的 limb 乘加或 MP 核心在 RTL 跑通，確認輸出一致，建立退休指令與 cycles 的對應。完整 MP512 的長程 RTL 執行不作為現場展示的必要起點。

### 7.4 加強先前工作比較

飽和算術、定點平方根、任意精度乘法與數值積分皆有成熟先前工作。目前成立的是系統實作、整合與受控優化；尚沒有足夠比較支持全球首創或普遍優於成熟方案。

平方根已有 restoring 與除法式 Newton 基準，後續需補更強的參考實作，同時統一輸入域、輸出格式與誤差契約。不能直接拿不同規格的 Q31 近似平方根和本指令的精確 floor 結果宣稱勝負。

## 8. 週二可以現場展示的內容

1. 用一分鐘說明研究問題、六條指令及四條數值／驗證路徑。
2. 執行多項式／導數、取樣積分及 limb 乘加的 RV32 ELF 對照，顯示相同輸出、退休指令數與自訂指令執行次數。
3. 執行 128／256／512-bit 主機 MP 程式，展示 li 的根及 Gaussian 積分；標明這部分是主機 C 執行。
4. 展示 Newton 與快取的對照結果，以及新輸出字串對既有區間的核對。
5. 開啟已保存的 RTL 與綜合紀錄，說明目前成本結論與下一組實驗。

這些內容有現成的展示程式與輸出紀錄；待完成的三版本成本拆分不列為已完成成果。

## 9. 重現方式

### Windows 離線展示

需要 Windows x64 與 Python 3.10 以上；展示程式使用 Python 標準函式庫及附帶的主機執行檔。從儲存庫根目錄執行：

```powershell
python -X utf8 demo/demo.py
python -X utf8 demo/demo.py --full
```

第一個指令跑精簡展示；`--full` 增加全部 9 組 ELF 和 180 個 MP suite 案例。也可開啟 `demo/Start-Demo.cmd`。程式將輸出寫入 `demo/demo-results.json` 與 `demo/demo-transcript.txt`。

重新編譯附帶的 Windows 程式，可指定 MinGW-w64 GCC：

```powershell
python demo/rebuild/rebuild_windows.py --cc C:/msys64/ucrt64/bin/gcc.exe
python -X utf8 demo/demo.py --full
```

### 原專案完整工具鏈

完整重建需 RV32 multilib GCC、QEMU、Icarus Verilog、Yosys，以及高精度前端依賴；詳見 [原專案 README](https://github.com/dots0101/xcal-riscv/blob/main/xcal/README.md)。

```sh
cd xcal
python3 -m venv .venv
. .venv/bin/activate
python3 -m pip install -r requirements-highprec.txt
make build
make rtl
make certified
make optimizations
```

完整驗證入口為 `make verify`。原始驗證紀錄中，部分 MP 驗證會沿用既有結果；評估新修改時應檢查各紀錄時間、來源雜湊及實際執行命令，不能只依總入口名稱就認定所有長程實驗在同一次執行重新產生。

## 10. 來源、授權與開發紀錄

- [LibBF](https://bellard.org/libbf/)：任意精度算術與初等函數，使用封包中的 2025-06-03 版本。
- [musl](https://musl.libc.org/)：binary64 初等函數來源，使用封包中的 1.2.5 來源與本地介接。
- [FLINT/Arb 積分介面](https://flintlib.org/doc/acb_calc/integrate.html)：區間數值後端；呼叫端仍須正確處理函數界、解析性、變換和尾界。
- [RISC-V ISA 文件](https://docs.riscv.org/reference/isa/)：基礎 ISA 與既有擴充的參考。
- 本專案採用 [MIT License](https://github.com/dots0101/xcal-riscv/blob/main/LICENSE)；第三方來源保留各自的著作權、授權與來源紀錄，見 [vendor](https://github.com/dots0101/xcal-riscv/tree/main/xcal/vendor)。

現有原型與本報告使用 AI 協助產生、整理及審查。上傳版保留原封包內容及後續重跑證據；此處列出的貢獻指專案的實作內容，不表示全部程式由作者逐行手寫。2026-12-06 的活動為封包審查、重現、展示整理與公開版本準備，不補寫此前不存在的開發歷程。
