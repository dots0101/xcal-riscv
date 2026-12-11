# 任意精度、具誤差證書的微積分前端

此模組是整個 Xcal 專案的 **任意精度軟體計算與獨立驗證前端**。它使用同一個
FLINT/Arb 球區間積分後端處理使用者輸入的初等函數式、由積分定義的函數、
瑕積分、柯西主值和實根。它不把主機執行時間或任意精度函式庫的速度宣稱為
RISC-V 自訂指令的硬體加速效果。

## 執行

在專案根目錄安裝與執行：

```bash
python3 -m pip install -r requirements-highprec.txt
python3 tools/highprec.py integrate --expr 'exp(-x*x)' --a 0 --b 1 --digits 100
python3 tools/highprec.py root --expr 'li(x)' --lo 1.1 --hi 2 --digits 100
python3 -m unittest discover -s tests -p test_highprec.py -v
```

沒有固定 80 位的精度上限。`--digits` 是所要求的十進位誤差精度；初始工作
精度依它換算為二進位位數，再加保護位。需要時自動倍增工作精度。
`--max-attempts` 預設 8，每次精度倍增；`--eval-limit` 預設每次積分最多
100000 次函數評估。這些是可調整的工作預算，超過預算會回報
`not_certified`，不會把不足精度的數值標成成功。

輸出 `--json PATH` 可儲存完整證書。`results/highprec.json` 保留本次實際執行的
積分與根求解證書，以及預期被拒絕的發散案例。

## 函數輸入與數值語意

輸入由 Python AST 白名單解析，直接建構符號樹；**不使用 `eval`、`lambdify`
或執行輸入字串**。十進位常數先轉成精確有理數，沒有先經過 binary64。
Python API 的小數請傳字串，例如 `"0.1"`，而非已經被四捨五入的浮點數 `0.1`。

程式保留**每一個原始子運算的實數定義域條件**，在原始積分區間上先用
精確符號集合或嚴格區間界證明，之後才做約分、無窮區間代換與主值正規化。
不能因複數中間量互相消去而冒充實數函數，例如負半軸上的 `exp(log(x))`、
`sqrt(x)^2`、`log(x)-log(x)`、`0*log(x)` 都會拒絕，即使形式化簡後看似
有實數答案。端點表示式與 `IntegralFunction` 的常數 target 也遵守同一規則。
此檢查是整個區間的證明，不是只抽端點或中點；未能證明時回報未認證。
積分可以容許孤立的未定義點並取連續延拓，仍由後續積分程序另行證明收斂；
根求解的原式定義域則保留這些洞，除非明確使用 `sinc` 等已有連續定義的函數。


支援 `+ - * / ** ^`、括號，以及任意組合的下列函數：

| 類別 | 函數 |
|---|---|
| 冪與根 | `pow(x,y)`、`sqrt(x)`、`root(x,n)`、`cbrt(x)`、有理或變動指數 |
| 指數與對數 | `exp`、`expm1`、`log`/`ln`、`log1p`、`log2`、`log10` |
| 三角 | `sin`、`cos`、`tan`、`sec`、`csc`、`cot` |
| 反三角 | `asin`、`acos`、`atan`、`asec`、`acsc`、`acot` |
| 雙曲與反雙曲 | `sinh`、`cosh`、`tanh`、`sech`、`csch`、`coth`、`asinh`、`acosh`、`atanh`、`asech`、`acsch`、`acoth` |
| 實數輔助 | `abs`、`sign` |
| 穩定可去奇點 | `sinc(x)=sin(x)/x`，取 `sinc(0)=1`；`exprel(x)=(exp(x)-1)/x`，取 `exprel(0)=1` |
| 積分定義函數 | `li(x)`、`erf(x)`，以及一般 `IntegralFunction` API |
| 常數 | `pi`、`e`、`gamma`/`EulerGamma` |

`acot(x)=pi/2-atan(x)`，值域為 `(0,pi)`，故 `acot(-1)=3pi/4`、
`acot(0)=pi/2`。負數的奇分母有理次方採實數分支，例如
`(-8)^(1/3)=-2`。對數、平方根和反三角函數仍須滿足實數定義域。
初等函數在其實解析定義域內可任意組合；這不等於所有輸入都有有限積分、
存在根，或能在給定工作預算內證明收斂。

FLINT 的複數球區間後端需要在估計高斯積分誤差時確認解析性。
本模組對 `log`、根與非整數冪傳遞 `analytic` 旗標，並對反三角與反雙曲
函數檢查分支切線。若忽略這些檢查，即使積分路徑本身是實數，誤差估計
也可能不正確。[1][2]

## 誤差證書保證什麼

Arb 儲存 `m ± r`，其中真實結果被包含在該球區間。
本模組將中點及半徑轉為 **精確有理數**，再額外計入顯示用十進位數的
四捨五入誤差。輸出的主要欄位是：

- `exact_lower_bound`、`exact_upper_bound`：包含真值的精確有理數界。
- `value`：供人閱讀的十進位近似值。
- `absolute_error_bound`：包含積分、球區間運算及十進位顯示誤差的精確上界。
- `relative_error_bound`：區間不包含零時，相對誤差的精確上界。
- `working_precision_bits`、`attempts`：實際工作精度和自動加精度紀錄。
- `quadrature_calls`、`integrand_evaluations`：實際共用積分後端的呼叫與評估數。

成功時絕對誤差保證 `<=10^(-digits)`；當區間排除零時，也要求相對誤差
`<=10^(-digits)`。區間包含零時明確回報 `relative_certificate=false`，只作
絕對誤差保證，因為零附近的相對誤差沒有穩定定義。保證是「顯示數值與真值
之間的誤差界」，不是在十進位捨入分界恰巧被碰到時仍宣稱每一位都必然
是唯一正確捨入。

證書來自球區間與具解析誤差界的積分，不是把兩個不同精度的結果互相比較
就當成證明。FLINT 的目標容許誤差只控制投入工作量；本模組仍檢查最後
回傳球區間的實際寬度，未達標就提高精度重算。[1][2]

## 普通積分、瑕積分與無窮區間

```bash
python3 tools/highprec.py integrate --expr 'log(x)' --a 0 --b 1 --digits 100
python3 tools/highprec.py integrate --expr '1/sqrt(x)' --a 0 --b 1 --digits 100
python3 tools/highprec.py integrate --expr '1/sqrt(abs(x))' --a -1 --b 1 --digits 100
python3 tools/highprec.py integrate --expr 'exp(-x)' --a 0 --b inf --digits 100
python3 tools/highprec.py integrate --expr 'exp(-x*x)' --a=-inf --b=inf --digits 100
python3 tools/highprec.py integrate --expr '1/(1+x*x)' --a=-inf --b=inf --digits 100
```

有限區間會辨識可求得的內部奇點並分割；也可用 `--breaks` 指定分割點。
已實作的端點處理不是把無窮值忽略：

1. 對 `(alpha*x+beta)^(m/q)` 這類代數權重，若 `m/q>-1`，使用
   `alpha*x+beta=u^q`，將權重與 Jacobian 精確合併為非負整數次方。
   這涵蓋 `1/sqrt(x)`、`x^(-2/3)`、右端點的 `1/sqrt(1-x)`，以及乘上
   一般解析餘因子的情形。
2. 對對數權重，使用 `alpha*x+beta=u^2`，轉成有連續延拓的
   `u*log|u|`。包含零的實區間用具證明的範圍界；要求複解析性的區間
   如果跨過零則拒絕解析性假設，交由積分器細分。
3. 一般有理函數的無窮半軸使用 `x=a+u/(1-u)` 緊緻化，並作精確代數
   約分。全實軸的普通積分要求兩側分別收斂。
4. 對 `P(x)*exp(-Q(x))`，其中 `P,Q` 為多項式，搜尋可證明尾端 `Q`
   遞增且凸的截點 `R`。由
   `Q(R+s)>=Q(R)+Q'(R)*s` 得到嚴格尾界：

   `tail <= exp(-Q(R))*sum_k |P^(k)(R)| / Q'(R)^(k+1)`。

   程式將這個尾界加入最後球區間，沒有把截斷區間外的面積直接設為零。

不能由目前變換與工作預算證明的瑕積分會回報未認證。一般函數的收斂性
沒有被假裝成一個已解決的通用判定器；特別是任意條件收斂振盪尾端，
以及未被消去的分支端點，可能需要新的有證明變換。

## 一般柯西主值，包含多極點與奇數高階極點

```bash
python3 tools/highprec.py integrate --expr '1/x' --a -1 --b 2 --pv 0 --digits 100
python3 tools/highprec.py integrate --expr '1/(x*x-1)' --a -2 --b 2 --pv=-1,1 --digits 100
python3 tools/highprec.py integrate --expr 'exp(x)/x' --a -1 --b 1 --pv 0 --digits 100
python3 tools/highprec.py integrate --expr '1/x^3+1/x' --a -1 --b 2 --pv 0 --digits 100
```

主值必須明確指定；普通發散積分不會自動被轉成主值。
每個內部主值點 `c` 使用 **各自對稱縮小的局部刪除區間**。
程式從安全符號樹求 Laurent 主部，減去奇異項，剩下的可去奇點餘式仍走
同一個球區間積分器。

對簡單極點 `r/(x-c)`，加回的精確項是
`r*log((b-c)/(c-a))`。對奇數 `k>=3`，加回
`r*((b-c)^(1-k)-(a-c)^(1-k))/(1-k)`。
非零的偶數階 Laurent 極點會令此局部柯西主值發散，程式會拒絕；不會把
Hadamard finite part 偷換成柯西主值。

若去除主部後的餘式仍在直接運算中出現 `0/0`，程式使用 Taylor 餘式的
積分表示；例如

`N(x)/(x-c)^m = integral_0^1 (1-s)^(m-1) N^(m)(c+s*(x-c)) ds /(m-1)!`

在已證明 `N` 的前 `m` 個 Taylor 係數為零時成立。內層與外層均使用同一個
具區間證明的積分後端。這使一般解析分子也能處理，而不只限於有理函數。

另有 **無窮遠處對稱主值**：

```bash
python3 tools/highprec.py integrate --expr 'x/(1+x*x)' --a=-inf --b=inf --pv-infinity --digits 100
python3 tools/highprec.py integrate --expr '1/x' --a=-inf --b=inf --pv 0 --pv-infinity --digits 100
```

此時在有限中央區間外積分 `f(t)+f(-t)`，明確實作
`lim_R→∞ integral_-R^R f(x)dx`。若中央區間另有內部極點，仍需用 `--pv`
明確指定。`x/(1+x*x)` 的此主值是零；它的兩側普通瑕積分分別發散，因此
不加 `--pv-infinity` 的請求會被拒絕。

## li(x) 的非平凡實根

本專案採標準對數積分

`li(x)=PV integral_0^x dt/log(t)=Ei(log(x))`，`x>1`。[3]

沒有把它換成 `integral_2^x dt/log(t)`。後者在 `x=2` 的零點和本題不同。
實際計算使用同一個積分後端求

`li(x)=gamma+log|log(x)|+integral_0^log(x) exprel(t)dt`。

其中 `exprel(t)=(exp(t)-1)/t` 在零點的極限為一，且是整函數。
程式用 FLINT 的 `1F1(1;2;t)` 實作此穩定整函數評估；這不是呼叫 `li` 或
`Ei` 代替所要求的積分。這個正規化由標準對數積分定義和指數積分的
正規化關係導出。[3]

以下兩條路徑共用相同積分器與正規化；證書會記錄 `li_regularizations`：

```bash
python3 tools/highprec.py integrate --expr '1/log(x)' --a 0 --b 2 --pv 1 --digits 100
python3 tools/highprec.py root --expr 'li(x)' --lo 1.1 --hi 2 --digits 512
```

根求解保留未化簡的輸入運算樹，先獨立檢查原式在整個初始區間的實數解析
定義域，再檢查有限實導數。原式的除零洞不會因約分而在根求解中消失；
若要使用可去奇點的連續延拓，請明確寫 `sinc`、`exprel` 等已有定義的函數。
兩個原始端點球區間必須先證明嚴格遞增，且在原始端點球上證明異號；
模糊的端點會提高精度，不能靠擴大使用者指定區間來納入原本不在其中的根。
接著以具認證的兩端異號及
interval Newton 收縮；需要時回退到二分。唯一性必須由 **整個初始區間**
的導數區間排除零證明。對本例，`1/log([1.1,2])>0`，因此證明該根唯一。
`root('1/x',-1,1)` 雖然兩端異號，卻因區間含極點而被拒絕。
`atan(tan(x))` 在 `[1,2]` 的跳躍也會被原式檢查擋下，即使形式微分化簡為 1。
`[sqrt(2)+1e-100,2]` 不會被向外捨入成包含 `sqrt(2)` 的合法根區間。

實際算出的根前段為：

`1.451369234883381050283968485892027449493032283648015863093004557662425595754517835659531357711086828847...`

程式沒有把這個常數寫進求解器。100、200、512 位結果都另以 FLINT 原生
`li` 在所回報區間兩端的嚴格異號，以及 mpmath 的獨立求根作測試。
這些內建特殊函數只出現在測試參考值中，求根值本身來自積分計算。

## 一般由積分定義的函數與根

```python
from tools.highprec import integrate, IntegralFunction, root

I = integrate('sin(x*x)', '0', '2', digits=100)
F = IntegralFunction('exp(-x*x)', a='0', target='1/2', digits=100)
y = F('1')
r = root(F, '0', '1', digits=100)
print(y.report['value'])
print(r.report['value'])
```

對 `F(x)=integral_a^x f(t)dt-target`，函數值走同一個積分器；導數為 `f(x)`。
此例求得約 `0.5510394276090267041122526889552714100993026747745...`，
並以整區間 `exp(-x*x)>0` 證明唯一性。

同一例子的命令列：

```bash
python3 tools/highprec.py root --expr 'exp(-x*x)' --integral-a 0 --target '1/2' --lo 0 --hi 1 --digits 100
```

## 實際驗證與依賴

`tests/test_highprec.py` 包含 21 組測試，涵蓋多種精度、Fresnel、Si、對數積分、
端點/內部/無窮瑕積分、一般與多極點主值、奇數高階主值、無窮遠對稱主值、
反例拒絕、任意函數組合、輸入解析、積分定義函數與根。每個成功案例還以
精確有理數重新檢查所列出的誤差界是否真的涵蓋列印值與區間端點。

消去誤差例 `(exp(1e-100*x)-1)/1e-100` 的 100 位積分要求會自動從 397 位
提高到 794 位工作精度，展示加精度來自實際區間寬度而非固定的預設小數位。
完整結果以此次執行產生的 JSON 為準。

可重新產生全部證書：

```bash
python3 tools/certify_examples.py --require-mp
```

此腳本重跑測試、25 個積分證書、5 個根證書與反例拒絕，再讀取
`results/mp_validation.json`。它使用高精度區間證書檢查原生 MP 128/256/512
**位元**實作所列印的 li 根與 Gaussian 積分字串是否全部位數正確捨入，
並保留來源報告 SHA-256。MP512 位元與本前端的 512 十進位精度是不同量，
報告中分別標示。

依賴版本固定在 `requirements-highprec.txt`：

| 依賴 | 版本 | 授權 |
|---|---:|---|
| python-flint | 0.9.0 | 套件中繼資料：MIT AND LGPL-3.0-or-later |
| 輪子所附 FLINT | 3.6.0 | LGPL-3.0-or-later；另附 GMP/MPFR 對應授權 |
| SymPy | 1.14.0 | BSD 3-Clause |
| mpmath | 1.3.0 | BSD 3-Clause；用於獨立測試 |

本專案自撰程式使用 MIT SPDX 標註；沒有把第三方函式庫本體包進原始碼。
`flint.ctx` 控制執行緒共用的精度；此模組適合單一程序內循序呼叫。
平行處理不同精度工作時使用各自的程序。

## 原始資料

1. FLINT, *Rigorous numerical integration*: https://flintlib.org/doc/acb_calc/integrate.html
2. python-flint 0.9.0, *acb – complex numbers*, `integral`, analytic flags: https://python-flint.readthedocs.io/en/latest/acb.html
3. NIST DLMF §6.2, 尤其 6.2.3、6.2.7、6.2.8： https://dlmf.nist.gov/6.2
4. python-flint, *arb – real numbers*, 精度、中點與半徑語意： https://python-flint.readthedocs.io/en/latest/arb.html
