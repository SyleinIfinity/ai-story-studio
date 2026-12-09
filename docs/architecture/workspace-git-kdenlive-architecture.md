# Kiến Trúc Chuẩn Workspace, Native Local Git, Quy Ước Đặt Tên & Xuất Dự Án Kdenlive

Tài liệu đặc tả kiến trúc vĩnh viễn của **AI Story Studio** (áp dụng cho mọi dự án mới và các dự án hiện có sau khi di chuyển).

---

## 1. Cấu Trúc Thư Mục Chuẩn Của Một Production Workspace

Mỗi dự án là một thư mục độc lập bên ngoài mã nguồn ứng dụng (`/home/sylein/Personals/Video Studio`) và là một **kho lưu trữ Git cục bộ độc lập**:

```text
<project-workspace>/
├── .git/                    # Kho Git cục bộ duy nhất (KHÔNG remote, KHÔNG Git LFS)
├── .gitignore               # Chỉ loại trừ cache tái tạo được, log, lock, bí mật, model weights
├── AGENTS.md                # Quy tắc sản xuất & quản lý phiên bản cho AGY và Codex
├── README.md                # Mô tả dự án, cấu trúc và hướng dẫn mở/dựng
├── project.json             # Metadata định danh dự án (đường dẫn ổn định, không timestamp)
├── story/                   # Bản thảo, kịch bản, story bible, nhân vật, bối cảnh, phân đoạn
├── audio/                   # Lời dẫn, thoại, takes, voice-profiles, ambience, foley, music, sfx, mixes
├── visual/                  # Tham chiếu nhân vật, biểu cảm, bối cảnh, đạo cụ, minh họa, animation/mouth-sprites
├── editing/                 # Storyboard, timeline, asset-manifest, render-settings, subtitles, compositions/
├── production/              # Tài liệu quản lý sản xuất (STATUS.md, quyết định, kế hoạch; KHÔNG chứa bản sao code app)
├── qa/                      # Sổ lỗi (defect register), kết quả tự rà soát AGY, rà soát độc lập Codex, báo cáo nghiệm thu
├── review/                  # Trang rà soát nhẹ tham chiếu tài nguyên thật (KHÔNG tạo workspace lồng nhau)
├── output/                  # Bộ 4 sản phẩm cuối cùng đồng bộ (.wav, .srt, .mp4, .kdenlive) + provenance manifest
└── .studio/                 # Dữ liệu vận hành nội bộ: cache/, logs/, tasks/, locks, quota-ledger.json, status.json
```

### Quy tắc bất biến
- **Bảo toàn kiến trúc 3 Studio:** Story Studio, Audio Studio, Video Studio (không thêm Studio thứ 4).
- **Đường dẫn cấu hình hiện hành giữ tên ổn định** (`project.json`, `story/manuscript.md`, `story/segments/index.json`, `editing/storyboard.json`, `editing/timeline.json`, `editing/asset-manifest.json`, `audio/audio-timeline.json`, `visual/style.json`) vì lịch sử đã do Git quản lý.
- **Không tạo thư mục phiên bản toàn phần** (`v2/`, `v2.1/`, `final-final/`). Phiên bản được quản lý bằng nhánh (`branch`) và thẻ (`tag`) Git.
- **Các shot hoạt ảnh đã kết xuất (`editing/compositions/`)** cần thiết để mở và dựng lại dự án Kdenlive được xem là tài nguyên sản xuất được giữ lại (theo dõi bởi Git), **không** để trong `.studio/cache/` dễ bị xóa.

---

## 2. Native Local Git & Quản Lý Phiên Bản Tự Động (`backend/git_service.py`)

### 2.1 Ràng buộc bắt buộc
- Dùng trực tiếp `git` CLI qua `subprocess.run(args, shell=False)` (không nội suy chuỗi shell).
- **Cấm tuyệt đối:** `git remote` (không GitHub, không server từ xa), `git lfs`, thay đổi `~/.gitconfig` toàn cục, tự động chạy `git reset --hard`, `git clean -fdx`, `git push`, hay viết lại lịch sử (`rebase`/`filter-branch`).
- **Kiểm tra ranh giới kho:** trước khi `git init`, xác minh workspace không nằm trong kho Git của mã nguồn ứng dụng (`APP`) và không làm ảnh hưởng kho cha.
- **Tác giả cục bộ theo từng repo:** tự đặt `user.name = "AI Story Studio"` và `user.email = "studio@local.invalid"` bằng `git config --local` nếu kho chưa có tác giả cục bộ.

### 2.2 Sổ Cái Hạn Mức Độc Lập Khỏi Rollback (`.studio/quota-ledger.json`)
- Tiêu thụ hạn mức (ví dụ `production.native_attempts`, `production.requests`, `production.limits`) được ghi song song vào `.studio/quota-ledger.json` (bị `.gitignore` bỏ qua).
- Khi mở dự án hoặc khôi phục một commit Git cũ (`restore` / `revert`):
  - `Workspace.load_unlocked()` và `git_service.restore_revision()` tự động hợp nhất đơn điệu (monotonic merge): giá trị `native_attempts[key] = max(git_val, ledger_val)` và giữ đủ các `requests` đã từng ghi nhận.
  - Khôi phục bản lịch sử cũ **không bao giờ** làm giảm bộ đếm lượt tạo ảnh, không hoàn lại quota, không xóa bằng chứng tác vụ đã chạy.

### 2.3 Chính Sách `.gitignore` Cho Workspace
Loại trừ đúng những tệp tái tạo được / vận hành tạm / nhạy cảm:
```gitignore
# Vận hành & cache tái tạo được trong .studio/
.studio/cache/
.studio/logs/
.studio/tasks/
.studio/versions/
.studio/experiments/
.studio/tmp/
.studio/*.lock
.studio/pending.json
.studio/quota-ledger.json
.studio/status.json
.studio/agent-sessions.json

# Tệp tạm & cache Kdenlive / Python / hệ điều hành
__pycache__/
*.py[cod]
*.log
*.tmp
*.bak
.DS_Store
Thumbs.db
*.kdenlive.backup
.kdenlive-cache/
proxy/
thumbs/

# Bí mật, chứng thực và trọng số mô hình
.env
.env.*
*.key
*.pem
*credentials*.json
*token*.json
*.onnx
*.pt
*.pth
*.safetensors
*.gguf
```

### 2.4 Tự Động Tạo Checkpoint & Quản Lý Nhánh
- **Khi tạo mới dự án (`Workspace.create`):** tạo đủ các thư mục chuẩn, viết `.gitignore`, `AGENTS.md`, `README.md`, đồng bộ `quota-ledger.json`, chạy `git init -b main`, tạo commit khởi tạo `init: khoi tao du an <ten>`.
- **Khi mở dự án cũ chưa có Git:** gắn cờ `git.initialized = false` trong `snapshot()` để người dùng hoặc quy trình di chuyển kích hoạt khởi tạo an toàn mà không âm thầm ghi đè dữ liệu.
- **Tự động tạo checkpoint theo sự kiện có ý nghĩa** (nhóm thay đổi liên quan, không commit từng phím gõ; giữ crash-safe autosave cho bản nháp chưa commit):
  - Sau khi duyệt đề xuất biên kịch/đạo diễn hoặc chỉnh sửa bản thảo lớn (`story: ...`)
  - Sau đợt tạo/nhập lời đọc hoặc chọn take (`audio: ...`)
  - Sau đợt tạo/nhập hình ảnh hoặc cập nhật hoạt ảnh (`visual: ...` / `animation: ...`)
  - Sau khi dựng/cập nhật storyboard hoặc timeline (`editing: ...`)
  - Sau khi căn chỉnh phụ đề (`subtitles: ...`)
  - Trước thao tác có tác động lớn / khôi phục / di chuyển (`checkpoint: ...`)
  - Trước và sau khi xuất bộ 4 sản phẩm cuối cùng (`release: ...`)
- **Chính sách nhánh làm việc:**
  - `main`: trạng thái sản xuất ổn định.
  - Nhánh làm việc đặt tên theo mục đích: `work/story/<slug>`, `work/audio/<slug>`, `work/video/<slug>`, `fix/<slug>`, `experiment/<slug>`, `migration/<slug>`.
  - Trước khi chuyển nhánh / khôi phục: kiểm tra tác vụ đang chạy (`tasks.active`), kiểm tra working tree bẩn (tự động bảo vệ bằng checkpoint khi cần hoặc báo rõ lý do chặn), xác nhận không có xung đột merge.
- **Khôi phục an toàn (không hủy hoại):**
  - `restore_revision(ref)`: tạo checkpoint bảo vệ trạng thái hiện tại nếu working tree bẩn, dùng `git checkout <ref> -- .` (hoặc khôi phục từng đường dẫn được theo dõi) rồi tạo một commit mới ghi nhận việc khôi phục, kèm hợp nhất bảo toàn `.studio/quota-ledger.json`.
  - `revert_commit(commit)`: dùng `git revert --no-edit <commit>` (hủy sạch bằng `git revert --abort` nếu xung đột và báo rõ danh sách tệp xung đột).

---

## 3. Quy Ước Đặt Tên Tệp Tập Trung (`backend/naming.py`)

### 3.1 Định dạng chuẩn
```text
noi-dung-HHhMM-DD-MM-YYYY.extension
```
- `noi-dung`: tên tiếng Việt giàu ngữ nghĩa, chuyển không dấu ASCII (`đ/Đ -> d`), chữ thường, chỉ gồm `[a-z0-9-]`, phân tách bằng dấu gạch ngang `-`, tối đa 64 ký tự gọn gàng.
- `HHhMM-DD-MM-YYYY`: giờ 24h đệm số 0, ngày-tháng-năm theo múi giờ **`Asia/Ho_Chi_Minh`** (`UTC+7`).
- Chống trùng tên trong cùng phút: thêm hậu tố số thứ tự `-02`, `-03`, ... **trước** phần timestamp (`s01-shot-04-bon-cai-bong-02-10h30-09-12-2026.png`).
- Lưu timestamp ISO chính xác (tới microsecond, UTC + local) riêng trong metadata để sắp xếp lịch sử chính xác.
- Không bịa thời điểm tạo lịch sử khi di chuyển: dùng `asset.created` nếu có, hoặc ghi rõ `import_timestamp` khi không xác minh được nguồn gốc.

### 3.2 Ví dụ thực tế
- `s01-l04-nuong-hoang-so-10h30-09-12-2026.wav`
- `s08-l04-me-an-ui-nuong-take-02-10h30-09-12-2026.wav`
- `s01-shot-04-bon-cai-bong-10h30-09-12-2026.png`
- `then-cua-giu-hon-17h30-09-12-2026.mp4`

---

## 4. Bộ 4 Sản Phẩm Đầu Ra Bắt Buộc (`output/`)

Mỗi lần xuất bản hoàn chỉnh (`render` không phải `preview` và không phải `mix`-only) phải tạo đồng thời 4 tệp hợp lệ dùng chung phần thân tên và timestamp xuất trong `output/`:

```text
output/
├── <ten-phim>-HHhMM-DD-MM-YYYY.wav        # Master audio WAV 48kHz stereo PCM 16-bit
├── <ten-phim>-HHhMM-DD-MM-YYYY.srt        # Phụ đề tiếng Việt UTF-8 đồng bộ hoàn chỉnh
├── <ten-phim>-HHhMM-DD-MM-YYYY.mp4        # Video cuối cùng (1920x1080, 30fps, H.264 + AAC 48kHz stereo)
├── <ten-phim>-HHhMM-DD-MM-YYYY.kdenlive   # Dự án Kdenlive đa rãnh chỉnh sửa được thực sự
└── bundle-manifest.json                   # Provenance: input Git commit, hashes, settings, QA status
```

- **Tránh phụ thuộc vòng tròn commit-hash:** commit đầu vào (`input_git_commit`) được chốt **trước** khi kết xuất; sau khi tất cả 4 tệp được tạo và kiểm chứng (tồn tại, kích thước > 0, `ffprobe` khớp thời lượng, `.kdenlive` không thiếu media), `bundle-manifest.json` được ghi và tạo commit/tag phát hành (`release: ...`).

---

## 5. Thiết Kế Bộ Xuất Kdenlive Thực Sự Chỉnh Sửa Được (`backend/kdenlive.py`)

Đã kiểm tra trực tiếp môi trường cài đặt: **Kdenlive `26.08.3`** + **MLT `7.42.0`** + **FFmpeg `n9.1`**.

### 5.1 Cấu trúc XML MLT/Kdenlive 1.1 chuẩn
- Phần tử gốc `<mlt LC_NUMERIC="C" producer="main_bin" version="7.42.0" root="..">` (khi lưu trong `output/<ten>.kdenlive`, `root=".."` trỏ về thư mục gốc workspace giúp mọi đường dẫn `audio/...`, `visual/...`, `editing/...` đều **tương đối và di động**; đồng thời hỗ trợ tùy chọn kiểm tra/cập nhật liên kết).
- `<profile>` lấy đúng `width`, `height`, `fps` (30/1), `progressive="1"`, `colorspace="709"`, `sample_aspect_num="1"`, `display_aspect_num="16"`, `display_aspect_den="9"`.
- **Project Bin (`playlist id="main_bin"`):** liệt kê toàn bộ tài nguyên nguồn (`chain` cho audio/video và `producer` kiểu `qimage` cho ảnh tĩnh) kèm `kdenlive:clipname`, `kdenlive:id`, và thuộc tính dự án `kdenlive:docproperties.version = 1.1`, `kdenlive:docproperties.guides` (mốc phân đoạn/scene markers).
- **Tổ chức rãnh có ngữ nghĩa (chỉ tạo các rãnh có dữ liệu hoặc rãnh cốt lõi cần dựng):**
  - `A5` — `A5 - Nhac nen (Background music)`
  - `A4` — `A4 - Foley va am thanh (SFX)`
  - `A3` — `A3 - Am thanh moi truong (Ambience)`
  - `A2` — `A2 - Loi thoai nhan vat (Dialogue)`
  - `A1` — `A1 - Loi dan chuyen (Narration)`
  - `V1` — `V1 - Hinh anh chinh (Main visual)`
  - `V2` — `V2 - Lop phu / Hoat anh (Overlays)` (khi có clip)
  - `V3` — `V3 - Tieu de va hieu ung (Titles/FX)` (khi có clip)
  - `SUB` — rãnh phụ đề gắn qua `avfilter.subtitles` trỏ tới tệp `.srt` / `.ass` đồng bộ trong cùng bộ xuất + metadata `kdenlive:sequenceproperties.subtitlesList` để Kdenlive hiển thị rãnh phụ đề chỉnh sửa được.
- **Hiệu ứng & chuyển cảnh ánh xạ trực tiếp sang dịch vụ MLT thực sự:**
  - `volume` (dB gain từ `clip.volume`), `panner` (từ `clip.pan` / `perspective`), `fadein` / `fadeout` (`volume` ramp theo `fade_in_ms` / `fade_out_ms`).
  - `qtblend` (Transform với animated `rect` keyframes cho `zoom-in`, `zoom-out`, `pan-*`, và `clip.keyframes`, cũng như `x`/`y`/`scale` của lớp phủ `V2`/`V3`).
  - Chuyển cảnh `luma` (crossfade giữa hai playlist con `a`/`b` trên rãnh video khi `clip.transition == "crossfade"`).
  - Rãnh âm thanh nối qua `transition mlt_service="mix"` với `always_active="1"`, `sum="1"`, và rãnh video tổng hợp qua `transition mlt_service="qtblend"`.
- **Xử lý hoạt ảnh miệng/biểu cảm 2D đã nướng (baked shot animation):**
  - Không bao giờ gộp cả phim thành 1 tệp MP4 duy nhất!
  - Các shot có hoạt ảnh sprite 2D được lưu thành từng clip shot riêng bền vững trong `editing/compositions/<ten-shot-co-nghia>.mp4` (kèm ảnh nguồn gốc trong `visual/` và metadata hoạt ảnh trong `editing/storyboard.json`), đưa vào Kdenlive ở đúng vị trí shot trên `V1` để người dùng vẫn cắt, di chuyển, thay thế từng shot độc lập. Ghi rõ danh sách hiệu ứng đã nướng trong metadata dự án Kdenlive.
- **Xác minh thực tế (`validate_project`):**
  - Kiểm tra cấu trúc XML, sự tồn tại 100% tài nguyên tham chiếu tương đối theo `root`, số rãnh độc lập, thời lượng khớp timeline, sự tồn tại của tệp phụ đề.
  - Chạy kiểm thử đầu ra bằng **`melt`** (`melt <file.kdenlive> -consumer avformat:...` hoặc `-consumer xml` / kết xuất trích đoạn xác minh bằng `ffprobe`) và khi có thể xác minh thêm qua `QT_QPA_PLATFORM=offscreen kdenlive --render`. Báo cáo tách bạch giữa xác minh headless MLT/Kdenlive và mở giao diện GUI.
