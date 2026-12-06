# Xcal：RISC-V 數值運算擴充

Xcal 是一套包含 **RV32IM 多週期 CPU、六條自訂指令、定點與任意精度數值程式，以及獨立區間驗證前端**的專題原型。研究問題是：數值運算中哪些底層原語值得做成指令擴充，軟體優化與額外硬體各帶來多少效益？

## 閱讀入口

| 入口 | 內容 |
|---|---|
| [HackMD 閱讀版](https://hackmd.io/@dots0101/SydAbk7lXg) | 可直接分享的專題報告；所有人可閱讀，只有作者可編輯 |
| [專題進度報告](docs/PROJECT_ZH_TW.md) | 研究問題、完整架構、實作貢獻、結果、限制、週二展示及後續實驗 |
| [原專案 README](xcal/README.md) | 完整建置與數值工具使用方式 |
| [ISA 規格](xcal/SPEC.md) | 六條指令的編碼、捨入、飽和與暫存器規則 |
| [硬體](xcal/rtl) | CPU 與 Xcal 運算單元 |
| [數值軟體](xcal/src) | binary64、任意精度、積分與求根 |
| [展示程式](demo/demo.py) | 現場執行既有 RV32 ELF 與 Windows 主機 MP 程式 |
| [本次重跑紀錄](demo/demo-results.json) | ELF、MP、Newton／快取對照與區間核對 |
| [原封包實驗紀錄](xcal/results) | RTL、綜合、MP 長程指令計數及高精度證書 |

## 已完成的實作

- 六條自訂指令與可合成 CPU 整合；定點使用寬中間值、最後一次捨入與飽和，XUMAC 保留完整無號乘加結果。
- libbf 的七處 limb 乘加接點，將任意精度積分與求根連接至 XUMAC。
- 數值層、Newton 停滯策略改善、tanh–sinh 節點快取及受控比較。
- 捨入 RTL 結構縮減、局部等價證明流程，以及以 FLINT/Arb 為後端的數值證書前端。

## 結果的範圍

2026-12-06 重跑了 18 個既有 RV32 ELF、128／256／512-bit 主機 MP 示範、180 個 MP suite 案例及 Newton／快取對照。既有數值證書另外進行有理數一致性與輸出捨入核對。

RTL、Yosys、QEMU、Arb 證書生成及長程 MP RV32 指令計數仍屬原封包紀錄，本次未全部重跑。MP512 的 **11.202%** 改善指相同快取條件下的退休指令減少；完整六指令 CPU 的 **56.545%** 成本增加指 generic hardware cell 統計。兩者不能直接解讀成面積換速度。

後續工作是基礎 RV32IM／XUMAC-only／完整 Xcal 的成本拆分、正常範圍與邊界測試，以及較短 MP 核心的 RTL 週期量測。

## Windows 離線展示

Windows x64、Python 3.10 以上，使用標準函式庫及附帶的主機程式：

```powershell
python -X utf8 demo/demo.py
python -X utf8 demo/demo.py --full
```

也可開啟 `demo/Start-Demo.cmd`。`--full` 跑全部 9 組 ELF 與 180 個 MP suite 案例。完整 RISC-V／RTL／Arb 工具鏈與重建命令見[專題報告](docs/PROJECT_ZH_TW.md#9-重現方式)。

## 檔案與來源

`xcal/` 保留原始 ZIP 的全部 340 個檔案，其中 `MANIFEST.sha256` 記錄其餘 339 個檔案。上傳整理增加了根目錄說明、專題報告與 `demo/`，沒有修改 `xcal/` 的原始內容。

原型與文件使用 AI 協助產生及審查。專題報告將實作內容、第三方函式庫、已完成驗證與待完成工作分開說明。主專案採 [MIT License](LICENSE)，第三方授權與來源紀錄保留在 [vendor](xcal/vendor)。
