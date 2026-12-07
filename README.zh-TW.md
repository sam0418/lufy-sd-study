# LUFY + 自我揭露（SD）：使用者實驗系統

![Python 3.11](https://img.shields.io/badge/python-3.11-1f2937)
![Tests](https://img.shields.io/badge/tests-23%20passed-2e7d32)
![Design](https://img.shields.io/badge/design-within--subjects-374151)
![Status](https://img.shields.io/badge/status-pilot%2012%2F3-6b7280)

[English](README.md) · **繁體中文**

> 私人 repo，研究尚未發表，請勿推到公開的遠端。

一個**會記住你自我揭露內容**的 AI 聊天對象，用起來會不會不一樣？這個 repo
跑的是一個受試者內設計的使用者實驗，比較原版 **LUFY** 長期記憶聊天機器人
（Sumida, Inoue & Kawahara, D&D 2025）和 **LUFY + SD**。兩者完全相同，唯一的差別是：
LUFY 遺忘時，含有**自我揭露（self-disclosure, SD）**的記憶會先被保留。

| | |
|---|---|
| **條件** | A = 原版 LUFY · B = LUFY + SD。受試者只看得到「A」和「B」，不出現系統名稱（2026-12-02 會議決定）；兩個 bot 自我介紹時都叫 LUFY，和 LUFY 的實驗流程一樣 |
| **操弄** | 只有遺忘的順序不同；prompt、檢索、保留數量、回覆模型都一樣 |
| **受試者** | 10 人，受試者內設計，A／B 先後順序平衡 |
| **次數** | 每個 bot 4 次 × 約 10 分鐘，不限一天幾次（每個 bot 約 80 輪，估計）。LUFY 原本是 30 分鐘，2026-12-02 會議為了減少受試者疲勞改短 |
| **不包含** | 只看 SD、不用 LUFY 分數的第三個條件，在 2026-12-02 會議討論後決定不做：B 已經結合 LUFY 的排序和 SD。之後可以用收集到的資料離線跑 |
| **評估** | 照 LUFY 論文（記憶問答正確率、3 位評分者評分、保留率），另加 SD 記憶保留率 |
| **介面** | 網站，受試者在家用手機或電腦 |

---

## 系統怎麼運作

### 架構

```mermaid
flowchart LR
    P["受試者<br/>在家用手機或電腦"] -- HTTPS --> F["Tailscale Funnel<br/>mac-mini.*.ts.net"]
    F --> W["實驗網站（portal）<br/>:8000"]
    E["實驗者控制台<br/>/admin/token"] --- W
    W --> A["引擎 A（LUFY）<br/>:8001 · 原版遺忘"]
    W --> B["引擎 B（LUFY + SD）<br/>:8002 · SD 優先遺忘"]
    A --> G["gemma-4-26B-A4B（4-bit）<br/>本機回覆模型 :8095"]
    B --> G
    A -. 每次 session 結束後 .-> O["OpenAI gpt-4o<br/>評分 · 摘要 · SD 偵測"]
    B -. 每次 session 結束後 .-> O
    classDef pub fill:#f3f4f6,stroke:#111827,color:#111827
    classDef local fill:#ffffff,stroke:#6b7280,color:#111827
    classDef ext fill:#e5e7eb,stroke:#6b7280,color:#111827,stroke-dasharray: 4 3
    class P,F pub
    class W,E,A,B,G local
    class O ext
```

全部跑在一台 Mac mini 上。只有網站對外公開，兩個引擎和模型伺服器都只聽
`127.0.0.1`。哪個 bot 是哪個條件，只寫在各引擎的 `.env` 裡。

### 一輪對話

```mermaid
sequenceDiagram
    autonumber
    participant U as 受試者
    participant W as 網站
    participant L as LUFY 引擎（A 或 B）
    participant G as gemma（本機）
    U->>W: 訊息
    W->>L: turn(name, text)
    L->>L: 檢索記憶（LUFY 門檻 0.6 / 0.75）
    L->>G: LUFY prompt ＋ 檢索到的記憶
    G-->>L: 回覆（模型本身約 1.2 秒）
    L-->>W: 回覆 ＋ 輪數
    W-->>U: 回覆（整體約 2.5–3.3 秒）
```

### 每次 session 結束後：唯一的差別

```mermaid
flowchart TD
    S["Session 結束<br/>（受試者按結束，或閒置 20 分鐘）"] --> I["IPE 評分<br/>重要度 · 困惑度 · 情緒"]
    I --> Z["summarize_wisely<br/>產生 session 摘要"]
    Z --> T["SD 標記（兩個條件都做）<br/>只看受試者說的話 · 19 類"]
    T --> D{"條件"}
    D -- "A" --> FA["forget_mechanism_wisely<br/>原本的順序"]
    D -- "B" --> FB["forget_mechanism_sd_first<br/>SD 記憶排在前面"]
    FA --> K["保留的記憶數量相同"]
    FB --> K
    style FB fill:#111827,color:#ffffff,stroke:#111827
```

沒有 SD 標記時，SD 優先遺忘留下的記憶和原版完全一樣（`tests/test_forget_equivalence.py`）。
兩個條件都會做 SD 標記，所以回覆速度一樣、也能比較 SD 記憶保留率；只有 B 會用到這些標記。

### 實際效果：測試時的真實例子

![同一段對話、同樣的保留數量：LUFY 留下 session 摘要，LUFY + SD 留下自我介紹](docs/img/sd_first_example.png)

2026-12-01 在 Mac mini 上跑的一段腳本對話。這只展示機制，不是結果；這會不會改變記憶和對話，
正是實驗要量的。

---

## 受試者看到什麼

![受試者流程：專屬連結、聊天、三組問答、換另一個 bot](docs/img/participant_flow.png)

```mermaid
flowchart LR
    H["打開專屬連結"] --> C1["和第一個 bot 聊<br/>約 10 分鐘"]
    C1 --> Q1["寫 3 組問答"]
    Q1 --> C2["和另一個 bot 聊<br/>約 10 分鐘"]
    C2 --> Q2["寫 3 組問答"]
    Q2 --> N{"每個 bot<br/>都滿 4 次了？"}
    N -- "還沒：下一段" --> C1
    N -- 是 --> QN["問卷<br/>（有設定才會出現）"] --> X["完成"]
```

規則（`study/schedule.py`）：兩個 bot 輪流，先聊受試者的 `first` bot；不限一天幾次，8 段可以
一次做完；3 組問答寫完才能做下一步；完全沒有發訊息的 session 不算。遺忘以 session 計算
（LUFY 算的是第幾次，不是過了幾天），聊天一結束就開始，在受試者寫問答的時候進行。

---

## 跑實驗

### 1. 啟動：雙擊一次

在 Finder 雙擊 **`啟動控制台.command`**（或執行 `scripts/start_console.sh`）。
它會讓 Mac 不睡、啟動 gemma、兩個引擎和網站（已經在跑的會跳過），然後打開實驗者控制台。

### 2. 其他所有事：在控制台上按

![實驗者控制台](docs/img/console.png)

| 區塊 | 在這裡做什麼 |
|---|---|
| 1. 系統狀態 | 看 A、B 兩個引擎、gemma、網站和對外網址有沒有在跑；啟動沒在跑的服務；開關對外網址 |
| 2. 現在誰在聊天 | 誰在聊、哪個 bot、聊了幾輪 |
| 3. 受試者 | 加受試者（編號和平衡過的先聊 bot 自動填好）、複製每個人的專屬連結、刪除還沒有資料的人 |
| 4. 數字 | 總輪數對比目標（10 × 2 × 80 = 1,600）和錯誤數 |
| 5. 回覆模型 | 兩個 bot 共用 gemma 或 gpt-4o；有受試者資料後就鎖住 |
| 6. 備份與試跑資料 | 把 `runs/` 複製到桌面；把試跑資料移開（輸入 `ARCHIVE`） |

### 3. 關閉

```bash
scripts/stop_all.sh            # 網站＋兩個引擎（只依監聽的 port 關）
scripts/stop_all.sh --gemma    # 連模型伺服器一起關
```

不要用 `pkill mlx_vlm`：這台 Mac 上還有別人的模型在跑。

指令版本也還能用：`python -m study.admin links --base <url>`、
`python -m study.progress --logs runs/logs`、`python -m study.smoke`（端到端檢查，花幾美分 API）、
`python -m study.smoke --archive`。

---

## 實驗時程（規劃）

```mermaid
gantt
    dateFormat YYYY-MM-DD
    axisFormat %m/%d
    todayMarker off
    section 收資料
    第一批受試者（每人 4 天）   :g1, 2026-12-08, 4d
    其餘受試者                 :g2, 2026-12-14, 5d
    section 會議
    向老師報告初步結果         :milestone, 2026-12-14, 0d
    section 分析
    問答測試 · 評分 · 分析     :a, 2026-12-19, 13d
```

---

## 回覆模型：兩條路線

| 路線 | 誰寫回覆 | 其他部分 | 說明 |
|---|---|---|---|
| `gpt-4o` | gpt-4o，和 LUFY 一樣 | gpt-4o | 和論文相同；每輪約 US$0.008（估計） |
| `gemma`（目前使用） | 本機 gemma-4-26B-A4B 4-bit（`scripts/start_gemma.sh`） | gpt-4o（IPE、摘要、SD 偵測） | 兩邊用同一個模型，A 和 B 的比較仍然乾淨；和 LUFY 論文的絕對數字只做描述性比較 |

選擇存在 `runs/generator.json`，在控制台設定；有受試者資料後鎖住，每個 session 和每行日誌都會記錄用了哪個。
`python -m study.bench_generator gemma` 可以測回覆時間，並確認模型有用到檢索到的記憶。

## SD 偵測器

E033 v2，逐字移植（prompt 逐字元比對過）：`gpt-4o-2024-08-06`、只看受試者說的話、
每次 20 句、Dou et al. 的 19 類、`self_disclosure` 範圍。2026-11-21 凍結。

| 盲測集 | Precision | Recall | Cohen’s κ |
|---|---|---|---|
| E033 v2 | 0.55 | 0.75 | 0.59 |

沒有在實驗資料上重新驗證，論文中寫成限制。標記存在 `sd_labels.json`，以每筆記憶文字的 sha256 為鍵；
LUFY 的 session 摘要一律不標記。

## 和 LUFY 相比改了什麼

`lufy/` 是 LUFY-EVO 的 `Code/`（原版 LUFY 加上 `perplexity.py` 相容修正），commit `86af756`，
**完全沒有修改**。其他都是新寫的：

| 檔案 | 作用 |
|---|---|
| `study/engine.py` | 把 `chat.py` 的迴圈改成一次處理一則訊息；常數、門檻、prompt、副作用順序都一樣（有三個註明的差異，兩個條件相同） |
| `study/forget_sd_first.py` | 實驗操弄本身 |
| `study/sd_tagging.py`、`study/sd_detector.py` | 每筆記憶的 SD 標記 |
| `study/service.py`、`study/engine_server.py` | 每個條件一個本機 JSON 服務：每人一把鎖、背景處理 session 結束、閒置自動結束、重開後接續、對話日誌 |
| `study/portal.py`、`study/schedule.py`、`study/templates/` | 網站和實驗者控制台 |
| `study/console.py` | 控制台的動作：狀態、Funnel、啟動服務、備份、移開試跑資料 |
| `study/generator.py` | gpt-4o／gemma 切換 |
| `study/smoke.py`、`study/progress.py`、`study/admin.py` | 端到端檢查、進度、命令列產生連結 |

## 目錄結構

```text
lufy/                 原版 LUFY 程式碼（未修改）
study/                所有新程式（見上表）
scripts/              start_console.sh · run_all.sh · start_gemma.sh · stop_all.sh
runs/                 執行時的資料（git 裡只有 *.example）
  A/ B/               各一個引擎：.env、memories/
  portal/             網站：.env、data/（每位受試者一個 JSON）
  logs/               bot_A.jsonl、bot_B.jsonl（每一輪）、*.out（伺服器日誌）
docs/                 受試者指南、示範影片、會議資料、img/
tests/                23 個測試；用 stub 取代 llama_index 和 OpenAI
啟動控制台.command      雙擊就啟動全部並打開控制台
```

## 產生的資料

| 位置（在 `runs/` 裡） | 內容 |
|---|---|
| `portal/data/P01.json` | 每位受試者的 session、問答、問卷 |
| `logs/bot_A.jsonl`、`bot_B.jsonl` | 每一輪：文字、延遲、回覆模型、條件 |
| `A/memories/`、`B/memories/` | LUFY 的記憶、`sd_labels.json`、`LUFY_count.txt`（每次遺忘留下了什麼） |

`runs/` 除了範例檔之外都不進 git。裡面是真實的對話，不要上傳到任何地方。

## 第一次安裝

```bash
python3 -m venv .venv
.venv/bin/pip install -r lufy/requirements.txt -r requirements-study.txt
cp runs/A/.env.example runs/A/.env           # OPENAI_API_KEY、CONDITION=lufy
cp runs/B/.env.example runs/B/.env           # OPENAI_API_KEY、CONDITION=lufy_sd、PORT=8002
cp runs/portal/.env.example runs/portal/.env # ADMIN_TOKEN（一長串隨機字串）
cp runs/participants.example.json runs/participants.json
```

| `runs/portal/.env` 設定 | 預設 | 意思 |
|---|---|---|
| `ADMIN_TOKEN` | （空白＝控制台關閉） | 控制台網址是 `/admin/<ADMIN_TOKEN>` |
| `PUBLIC_URL` | `https://mac-mini.tailf3fdae.ts.net` | Funnel 沒回報網址時，受試者連結的開頭 |
| `SESSIONS_PER_BOT` | 4 | 每位受試者每個 bot 的次數 |
| `SESSION_TARGET_MIN` | 10 | 幾分鐘後顯示「可以結束了」 |
| `MAX_PER_BOT_PER_DAY` | 0 | 每個 bot 一天最多幾次；0＝不限 |
| `STUDY_TZ` | Asia/Tokyo | 換日時區，只有 `MAX_PER_BOT_PER_DAY` > 0 時才用到 |
| `TARGET_TURNS_PER_BOT`、`TARGET_PARTICIPANTS` | 80、10 | 控制台顯示的目標（80 是估計：每次 10 分鐘約 20 輪） |

## 測試

```bash
.venv/bin/python -m pytest -q tests     # 不需要 API key
```

注意：`lufy/roberta/inference_large.py` 設了 `CUDA_VISIBLE_DEVICES=4`（原作者的伺服器），
所以這裡 RoBERTa 會用 CPU 跑。它只在 session 結束後執行，影響的是時間，不影響正確性。
