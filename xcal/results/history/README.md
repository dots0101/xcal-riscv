# 中間版本的測量紀錄

本目錄保留開發過程的歷史紀錄，對應最終端點處理、快取預算與一般求根器修正之前的程式。最終交付結果以父目錄的 mp_validation.json、mp_cache_ablation.json 與 mp_newton_ablation.json 為準。

早期模擬器的 retired_instructions 欄位包含已服務的 ECALL；最終版本依 RISC-V architectural instret 排除 ECALL，並另外記錄 executed_instructions_including_ecall 與 serviced_ecalls。歷史資料保留原始值，不能直接當成最終同版本消融比較。
