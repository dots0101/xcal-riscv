# Xcal 設計、數值方法與證明

版本：1.0。日期：2026-11-25。

## 1. 題目與實作對應

使用者提供的 Jim Huang 貼文截圖提出：考慮將微積分帶入計算機結構課堂，
要求設計並實作 RISC-V 擴充；並以平方根、微積分基本定理及牛頓更新說明。
截圖的數式是

\[
\frac{\sqrt{144}+3^2-\sqrt{36}}3
=\frac13\left(\int_{36}^{144}\frac{dx}{2\sqrt{x}}+\int_0^3 2x\,dx\right)=5.
\]

本實作將這個算式保留為回歸案例，另外提供任意輸入的原語、初等函數、
自動微分、數值積分、主值與求根。常數 144、36、3 都不是指令的隱含行為。

貼文的兩個平方根敘述應分開理解：在 \(x\ge0\) 最小化 \((x^2-a)^2\)，
與對殘差 \(f(x)=x^2-a\) 使用牛頓法，具有相同的正平方根目標；
公式 \(x_{n+1}=(x_n+a/x_n)/2\) 來自後者。直接對四次目標函數作牛頓最小化，
更新分母與行為不同。程式保留 division-based Newton 與 restoring square root
兩種軟體基準，避免把容易擊敗的單一基準當成全部結果。

## 2. 架構分工

### 2.1 真正的指令與處理器

Xcal 使用官方指定給自訂擴充的 `CUSTOM-0` 編碼空間。每條指令為 32 位 R4：

| 位元 | 欄位 |
|---|---|
| 31:27 | rs3 |
| 26:25 | format |
| 24:20 | rs2 |
| 19:15 | rs1 |
| 14:12 | operation |
| 11:7 | rd |
| 6:0 | 0001011 |

GNU assembler 的 `.insn r4` 直接產生上述機器碼。編碼定義、C reference、
inline assembly、Python decoder、C decoder、RTL decoder 與獨立測試 oracle
互相核對。`rd=x0`、來源與目的別名、保留編碼、非法 sqrt 來源欄位都有測試。

CPU 採單發射、多週期控制，包含 IF、ID、EX、MEM、WB，以及乘法、除法、
Xcal 等待與例外狀態。暫存器檔有三個明確來源讀取，新增硬體成本已納入綜合。
記憶體介面使用 ready/valid、32 位資料與四個 byte enable；停等期間保留請求。
基礎 M 擴充以一個 33×33 乘法器與迭代除法器實作；Xcal 有另外一個 33×32
乘法器與 restoring sqrt 資料路徑。完整 CPU 共兩個乘法資料路徑。

無效編碼、未對齊指令或資料位址、存取錯誤及 EBREAK 產生例外。
ECALL 進入執行環境介面，由測試環境提供 write/exit；它不執行數學運算。
ECALL 不增加 architectural `instret`。模擬器另外記錄含 ECALL 的執行步數，
以免把兩種計數混在一起。

```mermaid
flowchart TD
    F["IF：記憶體取指"] --> D["ID：解碼與三來源讀取"]
    D --> E["EX：運算與派送"]
    E -->|整數運算或分支| W["WB：結果與退休"]
    E --> M["MEM：load / store"]
    E --> X["Xcal：多週期運算與握手"]
    E --> B["M：乘法或迭代除法"]
    M --> W
    X --> W
    B --> W
    W --> F
```

### 2.2 為何採可組合的數值原語

初等函數的有限組合可以產生任意長度的表達式；自適應積分又需要依精度
及函數局部行為選點。Xcal 定義固定暫存器操作數、確定結果與明確延遲，
程式負責表達式、區間、迭代及記憶體。如此每條指令都能解碼、停等、取消、
寫回與驗證，處理器不需要隱藏的函數指標、無界記憶體操作或特殊題目常數。

六條指令中，MAC、DIFF、TRAP、SQRT 服務定點核心；UMAC 的低高兩半支援
多字尾數運算，使高精度初等函數、積分與求根實際執行新增編碼。
完整定義見 `SPEC.md`。

## 3. 可證明的算術與最佳化

### 3.1 一次捨入

對 MAC、DIFF、TRAP，先在足夠寬的整數資料路徑完成所有運算，再作一次
round-to-nearest, ties-to-even，最後飽和到 signed 32 位。
DIFF/TRAP 的前置加減保留第 33 位；乘積與累加保留 65 位。
例如 TRAP 的三個輸入均為 `INT32_MIN` 時，中間乘積是正的 \(2^{63}\)，
使用 signed 64 位中間值會出錯。

給定任意有號整數 \(X\) 與移位量 \(s\)，唯一存在

\[
X=q2^s+r,\qquad q=\lfloor X/2^s\rfloor,\quad 0\le r<2^s.
\]

最近偶數捨入為

\[
\operatorname{RNE}(X/2^s)=q+
\begin{cases}
1,&r>2^{s-1},\\
1,&r=2^{s-1}\text{ 且 }q\text{ 為奇數},\\
0,&\text{其餘情形}.
\end{cases}
\]

算術右移直接得到 \(q\)，低位得到 \(r\)。這個恆等式同時適用正、負數，
因此可以移除「取絕對值、捨入、恢復符號」的兩組條件取負網路。
例如 \(-1/2\mapsto0\)，\(-3/2\mapsto-2\)。

`tools/test_rtl.py --formal` 從兩份實際 RTL 擷取捨入電路，建立 SAT miter。
證明覆蓋全部 65 位累加器、四種格式與半分旗標，即 \(2^{68}\) 組輸入。
相同 Yosys/ABC 設定下，六指令單元從 10,720 個 generic cells 減到 10,281，
少 439 個，減幅 4.095%，對外時序相同。

這裡的證明命題是「此結構簡化在全部輸入上等價」，成本結果是相同綜合流程
下的電路比較。整個設計的最佳化品質由明確語意、等價證明及同平台量測建立；
沒有將某個局部證明擴大成所有可能 ISA 或微架構的全域最小性結論。

### 3.2 平方根不變量

令已處理的 radicand 前綴為 \(P\)，目前根與餘數為 \(R,E\)。每一輪維持

\[
P=R^2+E,\qquad 0\le E<2R+1.
\]

加入下一對二進位位元後，比較 \(4E+\text{next pair}\) 與 \(4R+1\)，
決定下一個根位元。終止時

\[
R^2\le U(A)2^F<(R+1)^2,
\]

所以輸出恰為 ISA 指定的向下平方根。\(F\) 均為偶數，迭代數分別為
20、24、28、31；輸入左對齊後恆為 `{A,32'b0}`，省去輸入可變移位器。
資料路徑只含比較、減法、位移與暫存器。

### 3.3 無號 limb 乘加

對任意 \(0\le a,b,c<2^{32}\)，

\[
0\le ab+c\le(2^{32}-1)^2+(2^{32}-1)=2^{64}-2^{32}.
\]

因此高低兩半完全描述結果。兩條指令都顯式讀取三個來源，無隱含 carry
或成對暫存狀態。libbf 內七個乘加位置替換為 `xcal_umac64`；上游原始檔保持
原雜湊，替換只發生在可重建的 target 副本。兩次乘法的硬體週期都算入測量。

### 3.4 軟體最佳化

Dense Horner 在同一次掃描計算多項式及導數：

\[
d\leftarrow dx+p,\qquad p\leftarrow px+a_i.
\]

兩個更新均使用舊的 \(p\)。每個係數兩個 MAC，資料讀取與整個迴圈均納入
benchmark。積分使用 Gauss/Kronrod 共用取樣點、誤差最大區間優先細分與
補償加總。任意精度採逐步增加工作精度的 safeguarded Newton，迭代因目前
精度捨入而停滯時提高精度，不丟棄已有近似。

Tanh–sinh 節點與權重僅依工作精度及 dyadic 網格決定。以這些完整鍵值快取
規格化節點，與區間縮放、使用者函數和迭代值分開；重用相同位元數值，保持
運算語意。快取有容量限制、失敗回退與 context teardown；首次建立節點的
成本算入端到端比較。`--no-node-cache` 建立同一程式的消融版本。

## 4. 初等函數與微分

涵蓋四則、有理式、整數次方、一般冪與根、指數與對數、三角與反三角、
雙曲與反雙曲函數，以及這些函數的有限複合。實數定義域、分支及特異點是
運算語意的一部分；例如偶次實根的負輸入、對數非正輸入及三角極點都明確處理。
`acot` 使用 `atan2(1,x)` 的 \((0,\pi)\) 分支，各介面保持一致。

binary64 的 56 個 `xc_*` API 收錄完整函數本體與 range reduction、係數表，
不連結外部 libm。任意精度由 libbf 基本運算及本專案穩定複合公式構成。
例如小量採 `expm1`、`log1p`，接近反函數端點時避免先做精度損失嚴重的
倒數或相近數相減。上游來源、原作者與授權見各 vendor 目錄。

前向自動微分以 `(value,tangent,active)` 傳播鏈鎖律。`active` 區分真正的
常數與「目前一階導數恰為零、但仍依賴自變數」的表達式。因此 `sqrt(x*x)`
在零點不會被誤標為可微且導數為零。一般函數另可用 DIFF 原語作差分；
差分的步長與截斷誤差由演算法明確選定。

## 5. 定積分、瑕積分與 non-elementary integral

一般有限區間的 binary64 介面使用 adaptive 7/15 Gauss–Kronrod。
MP 介面使用任意精度 tanh–sinh，保護端點附近節點的表示與加權尾項。
計算結果不是以「有沒有初等反導函數」決定：Gaussian、Fresnel 與 sine
integral 都由相同積分介面取樣求值。

無窮區間可使用 \(x=a+t/(1-t)\) 或鏡射變換。普通全實線積分要求左右兩個
尾部各自收斂，禁止先以對稱取樣相消。有限端點的代數與對數奇異性可經
變數代換規則化；高精度證書層另有可證明的指數與 Gaussian 尾項界。

任意精度的 `IntegralFunction` 直接表示

\[
F(x)=\int_a^x f(t)\,dt-c,
\]

因此可以再用共用求根器求 \(F(x)=0\)，並依微積分基本定理使用 \(F'(x)=f(x)\)。

## 6. 柯西主值

### 6.1 單一與多個簡單極點

對 \(a<c<b\)，局部柯西主值定義為

\[
\operatorname{PV}\int_a^b f(x)dx=
\lim_{\varepsilon\downarrow0}\left(
\int_a^{c-\varepsilon}f(x)dx+\int_{c+\varepsilon}^{b}f(x)dx\right).
\]

對 \(f(x)=g(x)/(x-c)\)，先使用恆等式

\[
\operatorname{PV}\int_a^b\frac{g(x)}{x-c}\,dx
=\int_a^b\frac{g(x)-g(c)}{x-c}\,dx
+g(c)\log\left|\frac{b-c}{a-c}\right|.
\]

左側抵消在公式層完成；共用積分器處理具有連續延拓的餘項。在 \(c\) 的值
為 \(g'(c)\)，可由導數或穩定餘項 callback 提供。多個極點逐一減去 principal
part，再把各項對數補回，不依賴區間對稱。

### 6.2 較高階極點

若 Laurent principal part 含 \(a_k/(x-c)^k\)，則 \(k=1\) 的補償項是對數；
奇數 \(k\ge3\) 的補償項為

\[
\frac{a_k}{1-k}\left[(b-c)^{1-k}-(a-c)^{1-k}\right].
\]

非零偶數階 \(k\ge2\) 造成局部對稱極限發散，不能稱為柯西主值。
將這種發散扣掉所得的 Hadamard finite part 是另一個數學定義，API 不會混稱。
以每個極點的局部對稱極限為語意，多個極點各自接受相同判準。

### 6.3 無窮遠主值

\[
\operatorname{PV}\int_{-\infty}^{\infty}f(x)dx
=\lim_{R\to\infty}\int_{-R}^{R}f(x)dx.
\]

使用對稱配對 \(f(t)+f(-t)\) 積分；若有有限極點，先處理包含它們的有限
核心區間，再處理成對尾部。`--pv-infinity` 明確選擇這個定義。
例如 \(x/(1+x^2)\) 的無窮遠主值為零，普通全實線積分則不收斂。

## 7. `li(x)` 與根

本專案使用小寫 logarithmic integral：

\[
\operatorname{li}(x)=\operatorname{PV}\int_0^x\frac{dt}{\log t}.
\]

它與以 2 為起點的 offset \(\operatorname{Li}(x)=\int_2^xdt/\log t\) 不同；
後者在 2 為零，並不是此處的求根問題。

令 \(z=\log x\)，對正實數且 \(x\ne1\)：

\[
\operatorname{li}(x)=\gamma+\log|z|+
\int_0^z\operatorname{exprel}(t)\,dt,
\qquad \operatorname{exprel}(t)=\frac{e^t-1}{t},\quad\operatorname{exprel}(0)=1.
\]

這是原主值的規則化恆等式。C 實作將 `expm1(t)/t` 傳入共用積分器；
證書實作使用同一 entire 函數的區間求值，仍由共用 ACB quadrature 完成積分。
MP 的 Euler 常數由 Brent–McMillan 方法算出，沒有內建根或 li 查表。

原生 C／MP 實作在 \(x\) 很小時採以下等價且避免相消的積分式；
區間證書層使用前述規則化式，並依實際誤差自動提高工作精度。

\[
\operatorname{li}(x)=-x\int_0^\infty\frac{e^{-u}}{u-\log x}\,du.
\]

兩個分支均依賴積分。測試 oracle 可獨立呼叫 Arb 或 mpmath 的 `li`，
但執行路徑不以它們取代本專案的 li 積分。

求根由通用 bracketed Newton/bisection 處理。證書層先確認原函數在整段
區間有合法且連續的定義，再確認兩端嚴格異號；導數的整段區間界不含零時
同時證明唯一性。不能僅由簡化後導數宣稱原函數連續，例如 `atan(tan(x))`
會在跨越 \(\pi/2\) 的區間跳躍，即使形式導數簡化成 1。

在 \(x>1\)，\(\operatorname{li}'(x)=1/\log x>0\)。已驗證根為

```text
1.451369234883381050283968485892027449493032283648015863093004557662425595754517835659531357711086828847040751570970649203071433570204234784883190039
```

這段為實際 RV32 MP 程式在 512 **位元**精度下輸出的 148 位有效數字。
另有 512 **位十進位**精度的獨立區間證書。完整端點與誤差界保存在結果檔，
精度參數可繼續提高，並依實際計算取得新的證書。

## 8. 精度與驗證的精確意義

固定點指令的語意、捨入與 sqrt 結果以整數關係定義；其結果是 bit exact。
binary64 與 MP 積分器回傳近似值、估計誤差或收斂狀態。
正式十進位誤差承諾由 Arb/ACB 區間證書建立：運算捨入、quadrature 誤差、
尾項界與最終十進位輸出誤差都包含在界內。加倍精度後相同的幾位數是測試
證據，不能直接取代包含真值的區間。

`certified` 表示所回傳十進位值滿足報告中的誤差界；`not_certified` 與
數值 API 的 domain / precision / no-convergence 狀態保留失敗原因。
例如不存在的普通積分或主值不能產生成功標記。這是可使用與可審查的
計算介面契約。

## 9. 證據與重現

`results/` 保留獨立 oracle、真實 ELF、RTL、SAT、綜合與數值證書紀錄。
重現流程見 README 與 Makefile。硬體加速表使用實際 clocked RTL 的時脈數；
任意精度長程式使用真正機器碼執行的 instruction retirement；
Yosys 表使用 generic cells。各種數量各自命名，不能互相當成 MHz、功耗或
製程面積。`docs/RESULTS_ZH_TW.md` 直接從原始 JSON 產生，避免手工抄寫漂移。

## 10. 原始參考資料

- RISC-V ISA opcode map：<https://docs.riscv.org/reference/isa/v20260120/unpriv/rv-32-64g.html>
- GNU assembler RISC-V instruction formats：<https://sourceware.org/binutils/docs/as/RISC_002dV_002dFormats.html>
- NIST DLMF 6.2，exponential/logarithmic integral 與主值定義：<https://dlmf.nist.gov/6.2>
- NIST DLMF 3.5，quadrature：<https://dlmf.nist.gov/3.5>
- musl 原始碼及授權：`vendor/musl-1.2.5/README.md`、`COPYRIGHT`、`manifest.json`。
- libbf 原始發行：<https://www.bellard.org/libbf/>；本專案來源、授權與移植說明見 vendor 目錄。
- python-flint / ACB analytic integration：<https://python-flint.readthedocs.io/en/latest/acb.html>

上述資料說明指令空間、數學定義及所用基礎函式庫；本專案的性能與測試結論
以封包內可重現的程式和結果紀錄為依據。
