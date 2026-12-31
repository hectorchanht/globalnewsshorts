# Global News Shorts

**[繁體中文](README.md) | [English](README.en.md)**

美國與世界，盡在短片。

## 連結

https://globalnewsshorts.com

## Clip 標準

每條生成的 clip 均使用緩慢移動的動態影像，並展示真實報章版面，且將相關段落 highlight。
`make_short.py` 在其 spec 內接收兩者（`motion`、`newspaper`；見該檔案頂部），並將證據寫入
`src/manifests/<slug>.json`。clip 若欠缺任何一項，`clip_gate.py` 即判為 fail，檢查時機為：付費生成
旁白之前、登記 clip 之前、`build.py` 之內，以及 CI。找不到真實版面即不製作 clip：只發佈文字報道。

同一 gate 另有三項規則：

- **Instagram 為直向 9:16。** spec 內的 `destinations` 指明 clip 的去向（預設：網站及
  Instagram）。畫面形狀按觀眾所見，在完成的 clip 上量度。沒有 `destinations` 的 clip，
  一律按 Instagram clip 評審。
- **先用現有標準。** spec 內的 `standard` 寫明該工作所依循的 RealUFO showcase clip 標準
  （hectorchanht/realufo `showcase/README.md`）revision。已知 revision：
  `clip_gate.py` 內的 `STANDARDS`。

- **只用真實報道。** 報章素材須註明媒體、出版日期及連結。以下情況會被 gate 拒絕：版面
  聲明為 AI 生成，或其 metadata 如此顯示；段落僅為印章字樣（「BREAKING」）；同一素材在一條 clip 內
  出現兩次；段落曾在較早的 clip 展示。若生成的版面帶有虛假來源資料而無 metadata，gate 無法
  識別：寫上來源之前，須打開連結比對。

文字版面：kicker、domain、標題及字幕均保持在 720x1280 畫面的 y 134-980 之內，避開
app 本身的 tab、caption 及按鈕；highlight 段落則位於標題與字幕之間的空白帶。位置由
`make_short.py` 頂部的 constant 決定；標題或字幕過長時會縮小字體，文字若超出此區域，
程式會在付費生成旁白之前停止。

測試：`python3 tests/test_clip_gate.py`（需要附 drawtext 的 ffmpeg；若 DejaVu 不在
`/usr/share/fonts`，請設定 `GNS_FONT`）。

## 來源多元

面向全球，而非圍繞個人：`source_gate.py` 讀取最新 50 則報道，若單一人物或媒體成為
其中過半數報道的來源，即判為 fail。Reuters、Associated Press 及 AFP 可以較常引用，但
必須同時附有獨立來源。一旦違規，`build.py` 拒絕 build，CI 亦會 fail。

查看分佈：`python3 source_gate.py --all`。測試：`python3 tests/test_source_gate.py`。

## 太空新聞

`/news/` 頂部有一小欄太空新聞標題，來自 Spaceflight News API；設定 key 之後，另附 Pixabay 相片。
頁面載入後才請求 `/api/top-picks/space-news` 及 `/api/top-picks/images?q=rocket%20launch`
（`functions/api/top-picks/`）。兩者一律回 200；若無資料，該欄自動隱藏。

- 啟用相片：在 Cloudflare Pages project 加入 secret `PIXABAY_KEY`，然後重新 deploy。
- `functions/_lib/dawn-toppicks/` 是 hectorchanht/dawn-studio `lib/dawn-toppicks/v1/` 的同步副本。
  須在該處修改，再複製過來；兩者不同時 CI 會 fail。
- service worker 不會保存 `/api/`：Pixabay 結果最多只可保留 24 小時。

測試：`node --test tests/test_top_picks.mjs`（Node 24+）。

## 淺色與深色

首次開啟為深色，其後以讀者所存之選擇為準；頁首按鈕可切換。顏色均為 `build.py` 內 `CSS` 頂部之 token：每個新顏色
須有深色及淺色兩值。切換功能用 `@dawn-studio/theme`，存於 `src/dawn-theme.js`；`src/theme-init.js` 為其產生之
頁首 script。

測試：`node --test tests/test_theme.mjs`（Node 24+）。

## Slot guard

新聞 slot 只可新增報道，不可令網站舊 code 回歸。每次 push 至 `main`，`slot_guard.py --fix` 會找出被 slot commit
還原至舊版本的共用檔案，放回較新版本，重建所有頁面並 push。手動檢查：`python3 slot_guard.py`。
測試：`python3 tests/test_slot_guard.py`。

## 聯絡

- hello@globalnewsshorts.com
- tips@globalnewsshorts.com

## 授權

本軟件以 PolyForm Noncommercial License 1.0.0 授權，見 [LICENSE](LICENSE)。

將本軟件用於商業或業務用途，須事先取得 Dawn Studio 的書面確認。
