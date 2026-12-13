# 控制盤配電與控制接線說明書 (Panel Power & Control Wiring Manual)

本文件提供控制盤廠內組立配線（盤內作業）及合格電匠至桃園區現場安裝端接（一次側電源與六間套房熱水器端接）之完整規格與端子表。

---

## 1. 系統電氣規格總覽

- **電源輸入**：單相二線式 220 VAC 60 Hz（L / N / PE），既有幹線斷路器額定 **50 A**。
- **負載規模**：6 台 220 V、4 kW 儲熱式／瞬熱式電熱水器（每台額定電流 $I = 4000 / 220 \approx 18.18\text{ A}$，純電阻負載）。
- **負載率檢核（80% 連續負載原則）**：
  - 單台熱水器分路：選用 2P **25 A** 無熔絲開關與 2P **25 A** 電磁接觸器，$18.18\text{ A} / 25\text{ A} = 72.7\% \le 80\%$。
  - 主迴路（上限 2 台同時加熱）：$2 \times 18.18\text{ A} + 0.2\text{ A (控制電源)} \approx 36.6\text{ A}$，$36.6\text{ A} / 50\text{ A} = 73.2\% \le 80\%$。
  - 控制電源保護：2P **10 A** 斷路器保護 24 VDC 電源供應器（負載 $< 1\text{ A}$）。
- **控制電壓**：24 VDC（明緯 `DR-120-24`，24 V / 5 A）。
- **控制器**：Controllino MEGA（ATmega2560 工業級 PLC，24 V I/O，Arduino Mega `fqbn = arduino:avr:mega`）。

---

## 2. 導線線徑與色別規範（依台灣屋內線路裝置規則）

| 迴路區段 | 導線規格 | 線色規範 | 端子加工 |
| :--- | :--- | :--- | :--- |
| 主電源幹線 (`TB_IN` → `MB` → 匯流排) | 14 mm² XLPE / PVC 銅線 | L: 紅 / N: 黑 (或白) / PE: 綠 | 壓著 Y 型 / O 型裸端子 + 熱縮套管 |
| 熱水器分支動力線 (`匯流排` → `BKk` → `Kk` → `CTk` → `TB_OUT`) | 5.5 mm² XLPE 銅線 | L: 紅 / N: 黑 / PE: 綠 | 5.5-5 壓著端子，線號套管標記 `H1L/H1N`..`H6L/H6N` |
| 控制電源 AC 側 (`匯流排` → `CB_PSU` → `PSU1`) | 2.0 mm² PVC 銅線 | L: 紅 / N: 黑 | 2.0 mm² 歐式針型端子 (Ferrule) |
| 24 VDC 主電源匯流 (`PSU1` → `+24V / 0V` 端子台 → `PLC1`) | 2.0 mm² UL1015 銅線 | +24V: 棕 (或藍白) / 0V: 藍 | 歐式針型端子 + 線號標記 `P24` / `V0` |
| PLC 輸出／輸入信號線 (`q1..q6`, `i1..i6`, 門板指示燈) | 0.75 mm² UL1007 控制線 | 輸出: 橙 / 輸入: 黃 / 0V: 藍 | 0.75 mm² 針型端子 + 線號標記 `Q1..Q6`, `I1..I6` |
| 箱體與門板接地線 (`PE_BAR` → 底板 / 門板) | 8.0 mm² 軟銅絞線 | 綠 (G/Y) | 雙端 O 型壓著端子鎖附接地銅柱 |

---

## 3. 盤內元件代號與配線表 (Internal Panel Wiring)

### 3.1 動力迴路 (220 VAC Power Circuit)

1. **主電源進線**：
   - `TB_IN:1 (L_IN)` → 主開關 `MB` (2P 50A) 上端 `L1`
   - `TB_IN:2 (N_IN)` → 主開關 `MB` (2P 50A) 上端 `L2`
   - `TB_PE` 銅排 → 接箱體底板、箱門接地線及各分路接地端子 `H1PE..H6PE`
2. **主匯流分接**：
   - `MB` 下端 `T1` → 動力銅匯流排 `L_BUS` → 分接至 `CB_PSU (L1)` 及 `BK1..BK6 (L1)`
   - `MB` 下端 `T2` → 動力銅匯流排 `N_BUS` → 分接至 `CB_PSU (L2)` 及 `BK1..BK6 (L2)`
3. **熱水器 1～6 分路**（`k = 1..6`）：
   - `BKk` (2P 25A) 下端 `T1` → 接觸器 `Kk` (2P 25A, 24VDC) 主接點 `L1`
   - `BKk` (2P 25A) 下端 `T2` → 接觸器 `Kk` 主接點 `L2`
   - `Kk` 主接點 `T1` → 穿過電流檢知器 `CTk` (`CTR_AC_2A`) 感測孔（一次側導線）→ 輸出端子台 `TB_OUT:HkL`
   - `Kk` 主接點 `T2` → 直接至輸出端子台 `TB_OUT:HkN`

### 3.2 24 VDC 控制與感測迴路 (Control & Sensing Circuit)

1. **24 VDC 電源供應**：
   - `CB_PSU` (2P 10A) 下端 `T1/T2` → `PSU1` (`DR-120-24`) AC 輸入端 `L / N`；`PSU1` `FG` 接至 `PE_BAR`。
   - `PSU1` 輸出 `+V` → `+24V` 端子排（節點 `p24`）；`-V` → `0V` 端子排（節點 `v0`）。
   - `v0` 與 `PE_BAR` 間依設計預留高阻接地參考（盤內實務採浮接或單點接地端子可切換，現場維持標準 PELV/SELV 隔離）。
   - `PLC1` (Controllino MEGA) 電源端 `+24V` 接 `p24`，`GND` 接 `v0`（供電約 0.25 A）。
2. **接觸器驅動輸出 (`Q1..Q6`)**：
   - `PLC1` 輸出腳對應表：
     - Heater 1 (`q1`): Controllino `D0` (Arduino Mega Pin `2`) → `K1` 線圈 `A1` + 門板琥珀指示燈 `PL1(+)`
     - Heater 2 (`q2`): Controllino `D1` (Arduino Mega Pin `3`) → `K2` 線圈 `A1` + 門板琥珀指示燈 `PL2(+)`
     - Heater 3 (`q3`): Controllino `D2` (Arduino Mega Pin `4`) → `K3` 線圈 `A1` + 門板琥珀指示燈 `PL3(+)`
     - Heater 4 (`q4`): Controllino `D3` (Arduino Mega Pin `5`) → `K4` 線圈 `A1` + 門板琥珀指示燈 `PL4(+)`
     - Heater 5 (`q5`): Controllino `D4` (Arduino Mega Pin `6`) → `K5` 線圈 `A1` + 門板琥珀指示燈 `PL5(+)`
     - Heater 6 (`q6`): Controllino `D5` (Arduino Mega Pin `7`) → `K6` 線圈 `A1` + 門板琥珀指示燈 `PL6(+)`
   - 所有接觸器線圈 `A2` 與指示燈 `(-)` 皆接至 `v0`（0 V DC）。
   - **飛輪二極體保護**：每顆接觸器線圈 `A1`（陰極 / 白線端）與 `A2`（陽極）間並聯 1 顆 `1N4007`（`D_FLY1..D_FLY6`），並並聯 `100 kΩ` 洩放電阻，消除線圈斷電突波。
3. **電流感測輸入 (`I1..I6`)**：
   - 各電流檢知器 `CTk`（`CTR_AC_2A`，乾接點 NO）一端接 `p24`（+24V），另一端接至對應 PLC 輸入端子（並在輸入端子與 `v0` 間並接 `100 kΩ` 下拉電阻防浮接）：
     - Heater 1 (`i1`): `CT1` NO → Controllino `A0` (Arduino Mega Pin `54`)
     - Heater 2 (`i2`): `CT2` NO → Controllino `A1` (Arduino Mega Pin `55`)
     - Heater 3 (`i3`): `CT3` NO → Controllino `A2` (Arduino Mega Pin `56`)
     - Heater 4 (`i4`): `CT4` NO → Controllino `A3` (Arduino Mega Pin `57`)
     - Heater 5 (`i5`): `CT5` NO → Controllino `A4` (Arduino Mega Pin `58`)
     - Heater 6 (`i6`): `CT6` NO → Controllino `A5` (Arduino Mega Pin `59`)
   - **動作門檻設定**：將 `CT1..CT6` 電流動作點調整於約 **2.0 A**（高於待機漏電、遠低於熱水器 18.18 A 滿載電流），確保溫控器閉合加熱時立即輸出 24 V `HIGH`，溫控器跳開時明確輸出 0 V `LOW`。
4. **門板電源指示燈 (`PL0`)**：
   - 綠色 LED 指示燈 `PL0` 跨接 `p24` 與 `v0`，表示盤內 24 VDC 控制電源正常。

---

## 4. 現場端接端子表 (Field Terminal Schedule — 合格電匠現場接線用)

控制盤下方已預留電源進線與 6 路熱水器出線之端子台，現場水電／合格電匠僅需依下表完成端接並鎖緊扭力（不需打開盤內二次線槽）：

| 端子台位置 | 端子標記 | 連接對象 | 建議現場線徑 | 備註 |
| :--- | :--- | :--- | :--- | :--- |
| `TB_IN` | `L_IN`, `N_IN` | 建築物既有 220 V 50 A 總電源出線 | ≥ 14 mm² XLPE | 上游須有 50 A 斷路器保護 |
| `TB_PE` | `PE` | 建築物接地幹線銅排 | ≥ 8 mm² 綠線 | 確認接地電阻符合規範 |
| `TB_OUT-1` | `H1L`, `H1N`, `H1PE` | 套房 1 電熱水器（220 V, 4 kW） | 5.5 mm² XLPE (3C) | 保留熱水器原廠內部溫控器 |
| `TB_OUT-2` | `H2L`, `H2N`, `H2PE` | 套房 2 電熱水器（220 V, 4 kW） | 5.5 mm² XLPE (3C) | 同上 |
| `TB_OUT-3` | `H3L`, `H3N`, `H3PE` | 套房 3 電熱水器（220 V, 4 kW） | 5.5 mm² XLPE (3C) | 同上 |
| `TB_OUT-4` | `H4L`, `H4N`, `H4PE` | 套房 4 電熱水器（220 V, 4 kW） | 5.5 mm² XLPE (3C) | 同上 |
| `TB_OUT-5` | `H5L`, `H5N`, `H5PE` | 套房 5 電熱水器（220 V, 4 kW） | 5.5 mm² XLPE (3C) | 同上 |
| `TB_OUT-6` | `H6L`, `H6N`, `H6PE` | 套房 6 電熱水器（220 V, 4 kW） | 5.5 mm² XLPE (3C) | 同上 |

> [!IMPORTANT]
> 現場施工須由合格電匠或合格電器承裝業人員執行。送電前務必量測各分路相間與對地絕緣電阻（≥ 1 MΩ 以上，建議 > 5 MΩ），並確認無相間短路後再投入總開關 `MB`。
