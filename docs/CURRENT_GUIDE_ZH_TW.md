# 從一個定積分看懂 Xcal

假設熱源分布是 $q(x)=e^{-x^2}$，要怎麼算出一根兩端溫度固定的細棒在各處的穩態溫度？先對每一小段的熱源積分，再解一組稀疏線性方程。這兩步正好用到 Xcal 的兩種運算。高精度積分需要長整數乘法，解方程組則要反覆計算內積。

Xcal 提供 C 函式庫和命令列工具。以下範例在桌機上就能執行。在課程的 MyCPU T4 上，兩種運算還能透過 [XACC 擴充指令](ARCHITECTURE.md#3-how-the-multiplier-is-shared)共用一個 53 × 53 位元乘法器。

## 先算第一題

需要 CMake 3.20 以上與 GCC 或 Clang。從專案根目錄執行以下指令。Windows 可用 MinGW，執行檔加上 `.exe`。

```sh
cmake -S xcal -B xcal/build/host -DCMAKE_BUILD_TYPE=Release -DXCAL_BUILD_TESTS=ON
cmake --build xcal/build/host --parallel 4
ctest --test-dir xcal/build/host --output-on-failure
cd xcal
build/host/xcal integrate 'exp(-x*x)' 0 1 128 --both
```

最後一行求的是高斯函數在 [0,1] 的面積。兩個端點的前幾位都是 `0.74682413281242702539`。JSON 中的 `lower`、`upper` 是十進位字串，讀取時保留字串或使用任意精度數值型別，才能保留兩個端點之間的差異。

`128` 是要求的二進位精度。`--both` 要求區間全寬同時滿足絕對與相對誤差條件。`working_bits` 是內部實際用到的工作精度。若答案很接近零，`--absolute` 通常較合適。嚴格相對精度遇到包含零的區間，只有上下界都恰好為零時才會通過。

## 換個函數，看看計算路徑怎麼變

```sh
build/host/xcal integrate 'exp(sin(x)+x*x/3)' 0 1 128 --both
build/host/xcal integrate 'log(x)/sqrt(x)' 0 1 128 --both
build/host/xcal integrate-weighted '1' -1 2 -1 2 128 --both
build/host/xcal integrate 'cos(x*x)' 0 inf 128 --both
```

第一題約為 1.87655012962。程式找不到支援的原函數，便用數值求積，這次用了 1 個子區間和 35 次函數求值。回頭看高斯函數的輸出，`panels` 為 0，因為可以透過誤差函數 erf 計算兩端之差。

第二題的被積函數在零點發散，積分仍收斂至 −4。第三題把左右端點的權重都設為 −1/2，實際積的是 `1/sqrt(x*(1-x))`，答案為 π。第四題的相位隨 x² 增長，積分上限延伸到無窮遠，結果約為 0.626657068658。

### 一個需要看得很深的反例

先算 `build/host/xcal integrate 'sin(x)/x' 0 inf 128 --both`，結果是 π/2。接著依序乘上 sinc(x/3)、sinc(x/5) 等因子，其中 sinc(x) = sin(x)/x，且 sinc(0) = 1。分母加到 13，答案仍是 π/2。加到 15 才出現第一次差異。

如果一開始多乘上 cos(x)，因為 cos(x) sinc(x) = sinc(2x)，起始值變成 π/4。這次要到分母 113，才出現約 1.48 × 10⁻¹³⁸ 的相對差距。這個積分值和 π/4 的小數點後前 137 位相同，第 138 位才不同。

```sh
python examples/borwein.py --exe build/host/xcal --csv build/borwein.csv
python tests/test_borwein.py --csv build/borwein.csv
```

[實驗說明](BORWEIN.md)從傅立葉轉換推導出等價的有限積分。範例把長乘積轉成多項式截面交給 Xcal 積分，並用整數差分驗算。兩組各算到第一個反例之後三項，完整上下界收在 [71 筆結果](BORWEIN.csv)。

## 微分、求根與主值

```sh
build/host/xcal differentiate 'exp(sin(x))' 0.125 128 4 --both
build/host/xcal root 'cos(x)-x' 0 1 128 --both
build/host/xcal pv 'exp(x)' -1 1 0 128 --both
build/host/xcal pv-infinity 'x/(1+x*x)' 128 --absolute
```

第一行要求四階導數，程式傳播 Taylor 係數，再將第四個次方的係數乘上 4!，結果約 −4.00300143752。第二行求餘弦函數的不動點，約 0.739085133215。輸出中的 `unique_root` 表示程式是否已證明該區間只有一個根。

第三行的 `exp(x)` 是分子，極點在 0，因此求的是 exp(x)/x 在 [−1,1] 的柯西主值。第四行先配對正負兩側的函數值，再取對稱極限，得到一個包含零的窄區間。一般瑕積分要求兩側各自收斂，使用時要依問題選擇正確的定義。

## 把積分結果拿去解方程組

回到細棒的問題。把棒長設為 1，兩端溫度設為 0，穩態方程就是 $-u''(x)=q(x)$。令網格間距為 $h$，每個內點 $x_i$ 的離散方程為

$$
-u_{i-1}+2u_i-u_{i+1}=h\int_{x_i-h/2}^{x_i+h/2} q(x)\,dx .
$$

```sh
build/host/heat-pipeline 3 1
build/host/heat-pipeline 5 'exp(-x*x)'
```

第一個參數 k 把區間分成 2ᵏ 段。程式對各內點附近的熱源積分，組成負載向量，再解稀疏線性系統。常數熱源的例子有 7 個未知數，解析解為 $u(x)=x(1-x)/2$，中央溫度恰為 $1/8$。第二個例子改用開頭的高斯熱源，31 個未知數的離散解在中央約為 0.0953448920。`discrete_forward_error_upper` 結合負載積分與殘差的誤差，描述離散方程解的可靠程度。網格造成的離散化誤差要另外評估。

[操作範例](EXAMPLES.md)也提供一個二階矩陣，可以匯入 Matrix Market 檔案、求解並重新驗證儲存的向量。

## 哪一步省下了週期？

高精度運算可用 `IMAC` 逐字相乘並傳遞進位，也可將長整數分成 53 位元的區塊，把部分乘積累加後逐字讀回。同一個 4,288 位元累加器在處理 binary64 內積時會保留每一項乘積，只在讀出總和時捨入一次。

以下比較都用 T4 模擬週期。先在標準 T4 上換演算法，再固定演算法、啟用 XACC。

| 問題 | 軟體改動 | 演算法加速比 | XACC 額外加速比 |
|---|---|---:|---:|
| [高斯積分](REPORT.md#5-separating-algorithm-and-isa-gains)，1,024 位元 | 一般求積改用 erf 端點差 | 13.49× | 1.23× |
| [154 題求根](ROOTS.md)，128 位元 | 二分法改用區間牛頓法，必要時退回二分法 | 2.074× | 1.014× |

高斯積分的週期從 112,044,685 降至 8,307,359，再降至 6,739,652。求根表列的是逐題加速比的幾何平均。對照[兩個剛度矩陣](REPORT.md#sparse-systems)，固定求解器並將額外記憶體等待設為零時，XACC 分別帶來 3.19× 與 4.14× 的加速。

## 和其他實作相比

* **積分軟體**　在記憶體限為 1 MiB 的標準 T4 上，Xcal 在 512 位元的 [54 題 Genz 積分](REPORT.md#2-software-under-a-hard-memory-limit)中有 30 題比採用 MPFR/GMP 的專用程式快，幾何平均加速比為 1.250×。128 位元時由對方領先。
* **通用求積**　[16 題混合函數](REPORT.md#3-general-integration-and-the-cost-of-building-rules)在 512 位元首次呼叫時，標準 FLINT 的 RV32IM 指令數與 Xcal 之比為 2.320×。給 FLINT 預先算好的節點和權重後，比值降為 0.430×，由 FLINT 領先。
* **硬體取捨**　[先前的電網實驗](REPORT.md#power-network-comparison)在同一個 T4 架構下比較兩種精確累加器。解 `1138_bus` 時，XACC 版整顆 CPU 比並行 Polkadot 版少用 85.38% 的 ECP5 組合邏輯，模擬週期多 1.74%。並行版超出裝置容量，無法比較上板耗時。

## 延伸閱讀

* [架構與原始碼導覽](ARCHITECTURE.md)從輸入一路追到處理器。
* [實驗報告](REPORT.md)分開呈現演算法、指令、資源和競爭實作的比較。
* [數值方法](NUMERICS.md)解釋實數定義域、求積餘項及無窮尾端界。
* [重現指南](REPRODUCE.md)說明如何從主機測試走到 T4、rv32emu 與 AXI。
