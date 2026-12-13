# 從一個定積分看懂 Xcal

Xcal 是一套能在桌機和 RISC-V 處理器上執行的 C 函式庫。使用者可以在執行時輸入函數，指定要算的區間與精度。以定積分為例，程式會傳回兩個數，分別是真值的下界與上界。這讓呼叫端能判斷計算精度是否足以支撐下一步決策。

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

如果一開始多乘上 cos(x)，因為 cos(x) sinc(x) = sinc(2x)，起始值變成 π/4。這次要到分母 113，才出現約 1.48 × 10⁻¹³⁸ 的相對差距。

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

```sh
build/host/heat-pipeline 3 1
build/host/heat-pipeline 5 'exp(-x*x)'
```

第一個參數 k 把區間分成 2ᵏ 段。程式對各內點附近的熱源積分，組成負載向量，再解稀疏線性系統。常數熱源的例子有 7 個未知數，中央溫度約 0.125。`discrete_forward_error_upper` 結合負載積分與殘差的誤差，描述離散方程解的可靠程度。網格造成的離散化誤差要另外評估。

[操作範例](EXAMPLES.md)也提供一個二階矩陣，可以匯入 Matrix Market 檔案、求解並重新驗證儲存的向量。

## 為什麼要設計擴充指令

高精度數值以一串 32 位元的字儲存。高精度乘法需要大量部分乘積和進位。稀疏矩陣的每一列也需要把許多乘積加起來。XACC 共用乘法硬體，讓這兩類計算都能在 MyCPU T4 上使用。

以 [0,1] 的 1,024 位元高斯積分為例，標準 T4 做一般數值求積用了 112,044,685 個模擬週期，改用 erf 端點差後降至 8,307,359，軟體改善 13.49 倍。固定演算法再開啟 XACC，降至 6,739,652，硬體額外改善 1.23 倍。低精度工作負載有時會因額外指令開銷而變慢。

* [架構與原始碼導覽](ARCHITECTURE.md)從輸入一路追到處理器。
* [實驗報告](REPORT.md)分開呈現演算法、指令、資源和競爭實作的比較。
* [數值方法](NUMERICS.md)解釋實數定義域、求積餘項及無窮尾端界。
* [重現指南](REPRODUCE.md)說明如何從主機測試走到 T4、rv32emu 與 AXI。
