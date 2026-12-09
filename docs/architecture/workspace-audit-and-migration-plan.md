# Báo Cáo Kiểm Toán Workspace & Kế Hoạch Di Chuyển — *Then Cửa Giữ Hồn* (Phase 0)

- **Ngày kiểm toán:** `09-12-2026` (`Asia/Ho_Chi_Minh`)
- **Workspace kiểm toán:** `/home/sylein/Personals/Video-gen/then-cua-giu-hon`
- **Ứng dụng nguồn:** `/home/sylein/Personals/Video Studio` (HEAD `a32b84e`, working tree sạch)
- **Môi trường máy chủ đã xác minh:**
  - `git 2.56.1`, `kdenlive 26.08.3`, `melt 7.42.0`, `ffmpeg n9.1`, `codex-cli 0.174.0`
  - Dung lượng trống phân vùng `/home`: `303 GiB` / `476 GiB` (`37%` đã dùng) — dư dả để tạo bản sao lưu khôi phục hoàn chỉnh ngoài workspace trước khi di chuyển.
  - Trạng thái Git hiện tại của workspace: **chưa phải Git repository** (`fatal: not a git repository` trên mọi thư mục cha tới mount point `/`).

---

## 1. Số Liệu Thực Tế Từ Kiểm Toán Chỉ-Đọc (SHA-256 & Filesystem)

| Chỉ số | Giá trị đo được | Ghi chú |
|---|---|---|
| Tổng số tệp | **8.695** | Bao gồm 6.973 tệp trong `.studio/versions/` |
| Tổng số thư mục | **3.065** | Bao gồm 2.940 thư mục trong `.studio/` |
| Tổng dung lượng logic | **3.009,77 MiB (~3,01 GB)** | `3.155.975.213 bytes` |
| Số nhóm trùng nội dung (SHA-256) | **314 nhóm** | Phân biệt hardlink vs bản sao inode riêng |
| Dung lượng lãng phí do trùng (logic) | **880,43 MiB** | Tính cả hardlink trong `output/` |
| Dung lượng lãng phí do trùng (unique inode) | **748,72 MiB** | Thực sự chiếm thêm trên đĩa |
| Tệp có tên dạng UUID hex (`>=24` hex chars) | **680 tệp** (320/322 trong manifest) | Khó đọc với người dùng |
| Số kịch bản `.py` nằm trong workspace | **33 tệp** (`0,28 MiB`) | Gồm `visuals.py`, `visuals_v2.py`, `visuals_v21.py`, `build_pilot_v2.py`, `build_pilot_v21.py`... |
| Tệp `.log` / `.pyc` / `.lock` | **27 `.log`**, **17 `.pyc`**, **4 `.lock`** | Phát sinh từ chạy script cục bộ |
| Thư mục mang tên phiên bản (`v1`/`v2`/`v2.1`) | **24 thư mục** | Rải trong `production/` và `review/` |
| Workspace lồng bên trong `review/` | **1 workspace vĩnh viễn** | `review/pilot-v2.1/studio-workspace/` (chứa 158 tệp và `.studio/versions/` riêng) |
| Bản ghi snapshot `.studio/versions/` | **367 bản** (`6.973` tệp, `343,20 MiB`) | Từ `2026-12-08T13:24:31Z` đến `2026-12-09T05:40:50Z` |
| Tham chiếu hỏng trong manifest/storyboard/timeline | **0** | Tất cả 322 tài nguyên đều tồn tại và khớp SHA-256 |
| Tệp media mồ côi (`audio/`, `visual/`, `output/`) | **1** | `output/then-cua-giu-hon-final.mp4` (`131,71 MiB`, hardlink với `output/b022ccefdfab4696922872312c018dad.mp4`) |
| Sổ cái hạn mức (`production.native_attempts`) | **48 / 80** lượt ảnh AGY | `limits: {images: 80, credits: 0, motion: 0, attempts: 2}` — **TUYỆT ĐỐI BẢO TOÀN** |

### Phân bổ theo thư mục gốc

| Thư mục | Số tệp | Số thư mục | Dung lượng (MiB) | Phân loại |
|---|---:|---:|---:|---|
| `.` (root) | 3 | 0 | 0,01 | Thiết yếu (`project.json`, `AGENTS.md`, `HANDOFF.md`) |
| `.studio/` | 7.271 | 2.940 | 343,44 | 367 full-copy JSON snapshots (`343,20 MiB`) + 294 tasks (`0,24 MiB`) + locks |
| `audio/` | 115 | 7 | 512,09 | 97 lời thoại/dẫn chuyện gốc + 4 ambience + 9 SFX + 2 bản master WAV (`214,75` & `214,67 MiB`) + 3 JSON |
| `editing/` | 11 | 2 | 1,92 | `asset-manifest.json`, `production-requests.json`, `storyboard.json`, `timeline.json`, `render-settings.json`, `subtitles/` (6 tệp) |
| `output/` | 2 | 1 | 263,42 | 1 MP4 cuối bản V1 (2 tên hardlink); **thiếu WAV, SRT, Kdenlive đồng bộ** |
| `production/` | 736 | 40 | 983,44 | Hỗn hợp: `render-cache/` (`>400 MiB` trùng lặp), `v1-checkpoint/`, `v2/`, `v2.1/`, `v2.1-checkpoint/`, `voice-benchmark/`, 33 `.py`, 27 `.log`, 17 `.pyc` |
| `review/` | 339 | 64 | 797,90 | `canh-01-den-04-30fps.mp4` (`302,69 MiB`), `pilot-v2/`, `pilot-v2.1/` (+ nested `studio-workspace/`), `voice-benchmark/`, `voice-benchmark-v2/`, contact sheets |
| `story/` | 9 | 4 | 0,11 | Bản thảo, metadata, nhân vật, bối cảnh, story bible, story state, phân đoạn |
| `visual/` | 209 | 7 | 107,45 | 166 minh họa, 19 biểu cảm, 10 nhân vật, 9 đạo cụ, 3 bối cảnh, 2 thumbnails (phần lớn tên UUID) |

### Các nhóm trùng lặp lớn nhất (SHA-256 đã xác nhận)

1. **V1 Final MP4 (3 bản, 2 inode = lãng phí 131,71 MiB thật / 263,42 MiB logic):** `output/then-cua-giu-hon-final.mp4`, `output/b022ccefdfab4696922872312c018dad.mp4`, `production/render-cache/final-part.mp4`.
2. **V1 Master WAV (2 inode = lãng phí 214,75 MiB):** `audio/mixes/then-cua-giu-hon-master-ae4aa1366cde.wav` và `production/render-cache/normalized.wav`.
3. **Scene WAV caches trùng đôi (`production/render-cache/s01..s11-*.wav`):** mỗi phân đoạn tồn tại 2 bản giống hệt nhau (~`135 MiB` lãng phí).
4. **Pilot V2.1 nested workspace duplicate (~44,64 MiB lãng phí):** `review/pilot-v2.1/pilot-v2.1-combined.{mp4,wav}` trùng hoàn toàn với bản trong `review/pilot-v2.1/studio-workspace/{output,audio/mixes}/`.
5. **`.studio/versions/` full JSON copies (~343,20 MiB):** 367 lần sao chép nguyên vẹn cả `manuscript.md`, `segments/index.json`, `storyboard.json`, `asset-manifest.json`, `audio-timeline.json` mỗi khi `w.mutate()` chạy.

---

## 2. Phân Tích Cơ Chế Snapshot Cũ (`.studio/versions/`)

Trong `backend/storage.py`:
- `Workspace.commit()` sao chép toàn bộ các tệp JSON/MD cấu hình vào `.studio/versions/<uid>/` cho mỗi lần gọi `mutate()` — không nén delta, không theo dõi tệp media, không hỗ trợ nhánh/tag/diff, gây phình `6.973` tệp / `343 MiB` chỉ trong 2 ngày sản xuất.
- Đồng thời `.studio/pending.json` + `.studio/cache/<rev>/` dùng làm write-ahead journal chống hỏng tệp khi crash (cơ chế này **RẤT TỐT** và phải giữ lại cho crash recovery!).
- **Quyết định kiến trúc:**
  - Chuyển lịch sử phiên bản chính thức sang **Native Local Git** (1 repo cục bộ trên mỗi workspace, không remote, không Git LFS).
  - Giữ lại cơ chế atomic write + `.studio/pending.json` cho crash-safe autosave (không tạo commit Git theo từng phím gõ).
  - Với `.studio/versions/`: mặc định trên workspace dùng Git không tạo thêm full-copy snapshot vào `.studio/versions/` (hoặc chỉ giữ giới hạn crash-recovery tối thiểu nếu chưa bật Git), tránh trùng lặp hệ thống quản lý phiên bản. Các bản snapshot lịch sử cũ của `then-cua-giu-hon` được bảo toàn nguyên vẹn trong bản sao lưu ngoài workspace trước khi di chuyển.

---

## 3. Kế Hoạch Di Chuyển An Toàn Cho *Then Cửa Giữ Hồn* (Phase 9)

Chỉ thực hiện **SAU KHI** toàn bộ hạ tầng dùng chung (`git_service.py`, `naming.py`, `kdenlive.py`, `migration.py`, `storage.py`, `timeline.py`, `api.py`, UI) vượt qua đầy đủ kiểm thử cô lập và rà soát độc lập từ Codex:

1. **Khóa ghi & kiểm tra đĩa:** xác nhận không có tác vụ đang chạy, kiểm tra `df -h` (>= 10 GiB trống).
2. **Sao lưu hoàn chỉnh ngoài workspace:** sao chép nguyên trạng sang `/home/sylein/Personals/Video-gen/then-cua-giu-hon-pre-migration-backup-09-12-2026/` (bảo toàn 100% `.studio/versions/`, `production/v1-checkpoint/`, `v2/`, `v2.1/`, `review/`, `audio/`, `visual/`, `output/`).
3. **Tách và khóa sổ cái hạn mức độc lập:** ghi bản sao gốc `48/80` lượt ảnh vào `.studio/quota-ledger.json` (được `.gitignore` loại trừ khỏi Git rollback) và đồng bộ hai chiều bảo vệ chỉ tăng (monotonic merge) khi `Workspace.load()` / `git_service.restore()` chạy.
4. **Chuẩn hóa cấu trúc thư mục:**
   - Gỡ bỏ rác sinh lại được (`production/render-cache/`, `__pycache__/`, `*.pyc`, `*.log`, `review/pilot-v2.1/studio-workspace/` bản lồng trùng lặp, các preview MP4 thừa trong `review/` sau khi đã có backup ngoài).
   - Giữ lại toàn bộ nguồn media gốc (`audio/`, `visual/`), sprite miệng V2.1 (`visual/animation/mouth-sprites/`), tài liệu sản xuất (`production/`), QA (`qa/`), trang rà soát nhẹ (`review/`).
   - Di dời danh sách kiểm tra QA vào `qa/`.
5. **Chuẩn hóa tên tệp media theo quy ước `noi-dung-HHhMM-DD-MM-YYYY.ext`:**
   - Đổi tên toàn bộ 320 tài nguyên UUID trong `audio/` và `visual/` sang tên tiếng Việt không dấu giàu ngữ nghĩa + timestamp thực tế từ `asset.created` (nếu thiếu/không xác minh được thì dùng timestamp nhập `import_time` rõ ràng — tuyệt đối không bịa lịch sử).
   - Giữ nguyên `asset.id` và `asset.sha256`, cập nhật đồng bộ `editing/asset-manifest.json`, `editing/storyboard.json`, `editing/timeline.json`, `audio/audio-timeline.json`, `story/characters/index.json`, `story/backgrounds/index.json`.
6. **Xuất bộ 4 sản phẩm chuẩn trong `output/`:**
   - `then-cua-giu-hon-HHhMM-DD-MM-YYYY.wav` (master WAV khớp bản V1 hoàn chỉnh đã duyệt — không cần tổng hợp lại lời đọc hay ảnh).
   - `then-cua-giu-hon-HHhMM-DD-MM-YYYY.srt` (phụ đề UTF-8 đầy đủ khớp bản hoàn chỉnh).
   - `then-cua-giu-hon-HHhMM-DD-MM-YYYY.mp4` (bản phim MP4 đã xác minh).
   - `then-cua-giu-hon-HHhMM-DD-MM-YYYY.kdenlive` (dự án Kdenlive đa rãnh chỉnh sửa được thực sự, tham chiếu đường dẫn tương đối tới toàn bộ ảnh/audio trong workspace, đã xác minh bằng `melt` & `kdenlive`).
   - Kèm `output/bundle-manifest.json` ghi rõ Git commit đầu vào, SHA-256 của cả 4 tệp và thông số kiểm chứng.
7. **Khởi tạo Native Local Git (không remote, không LFS):**
   - Tạo `.gitignore`, `README.md`, cập nhật `AGENTS.md` theo quy tắc vĩnh viễn.
   - Tạo commit gốc có bằng chứng xác thực (import hiện trạng đã chuẩn hóa + tag `baseline-v1` trên bản phim hoàn chỉnh hiện tại, commit bổ sung bộ tài nguyên V2.1 + bộ xuất 4 tệp và tag `workspace-migrated-v2.1` — không bịa commit quá khứ).
8. **Kiểm chứng phục hồi & kết xuất thực tế:**
   - Mở lại workspace bằng `Workspace`, kiểm tra `0` tham chiếu hỏng, kiểm tra thử phục hồi 1 commit trước rồi quay lại hiện tại, xác minh `native_attempts == 48` không đổi, và chạy xác minh `kdenlive` / `melt` trên tệp `.kdenlive`.
