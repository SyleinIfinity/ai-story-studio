# Đánh giá Chất lượng Sản xuất (Chỉ đọc) — THEN CỬA GIỮ HỒN

**Phạm vi:** Đánh giá chỉ đọc trên workspace đã hoàn thiện `then-cua-giu-hon` (revision `494da67dca29eeeadc99456e7c0a9217f39feb906edede906142a2a01bf27af7`, bản phim cuối `output/then-cua-giu-hon-final.mp4`, `781,90s`, 118 shot, 97 lượt lời) áp dụng bộ skill mới cài: `sw-dialogue`, `sw-scene-craft`, `cinematic-shot-direction`, `character-design-continuity`, `performance-direction`, `dialogue-editing-adr`, `sound-design-foley`, `2d-character-rig-animation`, `captions-media-accessibility`, `ffmpeg-media-finishing`, và `generated-media-qa`.

**Nguyên tắc bảo toàn:** Không sửa đổi bất kỳ tệp media, timeline, WAV, phụ đề hay bản kết xuất nào của phim trong bước đánh giá này.

---

## 1. Kiểm chứng kỹ thuật tự động từ script của bộ skill mới

- **`ffmpeg-media-finishing/scripts/media_probe.py`** trên `output/then-cua-giu-hon-final.mp4`: **`pass`** — `1920×1080`, `h264 High yuv420p`, `30.0 fps`, `aac stereo 48000 Hz`, `781.90 s`, `138,1 MB`.
- **`captions-media-accessibility/scripts/validate_captions.py`** trên `editing/subtitles/then-cua-giu-hon.srt`: **`passed`** — `272 cues`, **`0 errors`**, **`7 warnings`** vượt ngưỡng đọc nhanh `20 cps` (cues `33, 108, 121, 122, 131, 163, 240`; cao nhất `22,22 cps` tại cue `163`, dòng `s08-l07`).
- **`rhubarb -r phonetic`** trên mẫu thoại thật `s08-l05` (`2,64 s`): sinh `21` mốc khẩu hình ngữ âm (`X, A..F`) làm cơ sở nâng cấp hoạt hình miệng 2D về sau.

---

## 2. Đánh giá 14 tiêu chí chất lượng kể chuyện & sản xuất

| Hạng mục | Thực trạng đo/quan sát trên *Then Cửa Giữ Hồn* | Mức độ | Kỹ năng áp dụng |
|---|---|---|---|
| **1. Cảnh mở đầu & giới thiệu nhân vật** | Cảnh 1 (`0:00–0:33`) vào thẳng bất thường 4 cái bóng rất tốt (không lan man), có chuyển cảnh rõ *"Ba ngày sau"* ở `0:33`. Tuy nhiên nhịp chuyển giữa cảnh 1 (4 bóng) và cảnh 2 (Long xin nước) hơi gấp về mặt cảm xúc; chưa có 1 beat tĩnh 1–1,5s để khán giả "thấm" cú mực rơi trước khi cắt sang 3 ngày sau. | Trung bình | `sw-story-structure`, `editing-montage` |
| **2. Nhịp đối thoại & khoảng nghỉ** | Nhiều cặp hỏi–đáp dùng khoảng nghỉ đồng đều (`180–240 ms`) cộng chồng lên im lặng đuôi tự nhiên của VieNeu (`100–390 ms`) khiến một số câu gấp (như `s08-l07` của Cha hay `s04-l04` *"Rút ra!"*) thiếu nhịp cắt căng, trong khi điểm lặng hồi hộp (*"Hai cái nhấn."* ở `s08-l06`) chưa đủ sâu. | **P0 (Cao)** | `dialogue-editing-adr`, `performance-direction` |
| **3. Tập trung vào người đang nói (Active Speaker Focus)** | Ở các cảnh đối thoại đông người (cảnh 2, 5, 8, 11), nhiều shot dùng khung trung/rộng chung cho cả hai lượt thoại liên tiếp (ví dụ `s08-l05`–`s08-l08`, `s11-l04`–`s11-l07`) mà không có cắt shot/reverse-shot hoặc cận phản ứng riêng cho người đang nói. | **P1 (Cao)** | `cinematic-shot-direction`, `editing-montage` |
| **4. Biểu cảm khuôn mặt nhân vật** | Tranh 2D cartoon cảnh 4–12 có nét mặt rõ, trưởng thành; nhưng do pipeline hiện tại là tranh tĩnh + zoompan nên nhân vật giữ nguyên một biểu cảm xuyên suốt shot dài `6–13 giây` (có 8+ shot dài `> 10s`, dài nhất `13,28s`). | **P1 (Cao)** | `2d-character-rig-animation`, `performance-direction` |
| **5. Chuyển động miệng (Lip-sync) & chớp mắt** | **Chưa có** chuyển động miệng hay chớp mắt — thoại phát trên tranh tĩnh. Đã xác minh Rhubarb `-r phonetic` đọc tốt WAV tiếng Việt, nhưng Video Studio chưa có lớp ghép sprite miệng/mắt 2D. | **P1 (Cao)** | `2d-character-rig-animation` |
| **6. Độ tự nhiên giọng tiếng Việt (VieNeu)** | 97 WAV hiện tại đều tạo bằng `engine.infer(text, voice)` mặc định: giọng dễ nghe nhưng đơn điệu, ít lên xuống cảm xúc; một số vai quan trọng dùng preset *tự nhiên* (`Đoan Trang`, `Hải Đăng`, `Ngọc Huyền`) hoặc *tin tức* (`Minh Đức`) thay vì preset *kể chuyện*. | **P0 (Rất cao)** | `performance-direction`, `dialogue-editing-adr` |
| **7. Diễn xuất cảm xúc & nhấn trọng âm** | Các đoạn cao trào (Mẹ khóc trấn an `s08-l04`, Cha hoảng `s08-l07`, Cáo đầu đàn đe dọa `s08-l10`) nghe giống đọc văn bản hơn là nhập vai. Benchmark A/B/C tại `review/voice-benchmark.html` đã chứng minh cải thiện rõ bằng `Ngọc Linh` + `[thở dài]` + tách cụm ngữ nghĩa + sampling `0.74–0.88` + `atempo` bảo toàn thanh điệu. | **P0 (Rất cao)** | `performance-direction`, `VoiceDirection` |
| **8. Đồng nhất phong cách hình ảnh** | Cảnh 4–12 và phần lớn cảnh 1 đã theo đúng **2D cartoon** khóa nét sạch; nhưng **cảnh 2** (`s02-sheet-1`, `s02-sheet-2`), **nửa đầu cảnh 3** (`s03-sheet-1`), shot mở đầu `s01-l01-v1` và `s01-p6` vẫn mang phong cách bán tả thực cũ → tạo độ lệch thị giác ở 2 phút đầu phim. | **P1 (Cao)** | `character-design-continuity`, `generated-media-qa` |
| **9. Khớp hình ảnh với lời kể** | Phần lớn 118 shot khớp tốt (cảnh 6, 7, 8, 9, 10, 12 đặc biệt chặt). Còn vài điểm lệch cụ thể đã ghi trong `visual-audit.md`: `s03-p8` (then trông rời tay), `s04-p2` (thiếu Long), `s04-p3` (lửa bén nhỏ), `s05-p3` (sai góc cận tay), `s11-p5` (dải vải buộc then), `s11-p9/p10` (đặt bếp lò sát giường có người nằm). | Trung bình | `generated-media-qa`, `storyboard-previsualization` |
| **10. Đồng nhất nhân vật & đạo cụ** | Ngoại hình Long, Nương, Cha, Mẹ và ba con cáo giữ rất tốt ở cảnh 4–12 nhờ bộ tham chiếu mới. Một số khung rộng cảnh 5–6 để giường trông trống và cảnh 7 khung 3–4 vẽ Nương hơi ngồi trước lúc giải hồn. | Trung bình | `character-design-continuity` |
| **11. Âm thanh không gian & Foley** | Có 4 lớp ambience (`night`, `yard`, `river`, `morning`) và 9 Foley cục bộ đặt đúng mốc sự kiện; nhưng toàn bộ thoại và Foley đang trộn mono-center phẳng, chưa có vị trí trái/phải theo trục phòng (cửa/then TRÁI, giường PHẢI) và thiếu độ sâu reverb phòng gỗ khi cáo nói từ trong then. | Trung bình | `sound-design-foley`, `audio-mixing-mastering` |
| **12. Nhịp dựng điện ảnh** | Trung vị shot `~5,95 s` là hợp lý cho truyện minh họa, nhưng vẫn còn các shot tĩnh/zoom kéo trên `10–13 s` ở những đoạn kể dài (`s02-l06`, `s03-l01`, `s04-l01`) và thiếu J/L-cut âm thanh bắc cầu giữa các cảnh. | Trung bình | `editing-montage`, `motion-design-craft` |
| **13. Phụ đề dễ đọc** | `0` lỗi chồng lấn, `0` dòng quá 42 ký tự; còn `33/272` cue vượt mục tiêu `17 cps` (`7` cue vượt `20 cps` theo `validate_captions.py`) và `49` mốc đầu ước lượng cần rà nghe trực tiếp. | Thấp–TB | `captions-media-accessibility` |
| **14. Đoạn kết (Cảnh 12 — Cánh cửa mở)** | Rất đạt về kịch bản & hình ảnh: Nương tự mở cửa, tặng tranh, Long chia cơm với người lái đò (không ngựa thần/không hứa hôn), và khung kết đối xứng đúng **một bóng người thật** bên chum nước kèm tiêu đề ngắn gọn. | **Đạt chuẩn** | `sw-story-structure`, `cinematic-shot-direction` |

---

## 3. Kế hoạch Cải thiện Ưu tiên (Hai nhánh tách biệt)

### Nhánh A — Nâng cấp tái sử dụng ở cấp ứng dụng AI Story Studio
1. **[P0 — Đã hoàn thành nền tảng]** **Voice Direction Engine** (`backend/voice_direction.py`) + nạp skill headless (`backend/skills.py`): tiếp tục bổ sung bộ lọc tự động Whisper-guard cho chọn take (loại take nhịu âm tiết khi `takes >= 2`) và lưu cấu hình preset theo nhân vật.
2. **[P1 — Tiếp theo cho Video Studio]** **Lớp hoạt hình 2D giới hạn + Rhubarb Lip Sync:** Thêm bộ gọi `rhubarb -r phonetic -f json` trong `backend/` để tạo tệp viseme JSON cho từng lời thoại, kết hợp lớp ghép sprite 2D (miệng `A..F/X` + chớp mắt định kỳ + cắt cận người đang nói) trên nền FFmpeg hoặc gói Remotion độc lập.
3. **[P1]** **Cấu trúc Shot bắt buộc có Active Speaker & Spatial Pan:** Mở rộng `Shot` với trường `active_speaker`, `visible_characters`, `framing` và `AudioCue` với trường `pan` (`-1.0` cửa trái → `+1.0` giường phải) để âm thanh không gian bám đúng trục phòng.
4. **[P2]** **J/L-cut & chia tự động cue > 18 cps:** Cho phép âm thanh cảnh kế tiếp dẫn trước `250–400 ms` và tự động rà/chia lại các phụ đề vượt `18 cps`.

### Nhánh B — Sửa chọn lọc cho *Then Cửa Giữ Hồn* (chỉ chạy sau khi người dùng duyệt)
1. **[P0 — Ưu tiên cao nhất]** Sau khi người dùng nghe duyệt [review/voice-benchmark.html](../../../Video-gen/then-cua-giu-hon/review/voice-benchmark.html), áp dụng cấu hình **Voice Direction** đã chốt (`Ngọc Linh` cho Mẹ, cân nhắc `Phạm Tuyên` cho Long, tách cụm ngữ nghĩa + đo im lặng gốc + `temp 0.74–0.88` + `[thở dài]` đúng chỗ) để **tái tạo chọn lọc** các lượt thoại kịch tính nhất (ưu tiên cảnh 4, 5, 8, 10, 11), rồi căn lại Whisper, dựng lại timeline và chỉ render lại các chunk đổi thời lượng.
2. **[P1 — Đồng nhất 2D cartoon phần mở đầu, tận dụng 39/80 lượt ảnh còn dư]**
   - Khi hạn mức tạo ảnh Antigravity mở lại, tạo lại `s02-sheet-2` (`1/2` còn lại) và các shot đơn `0/2` quan trọng ở cảnh 2 (`s02-l02-v1..l04-v1`) nếu muốn toàn bộ 2 phút đầu đồng nhất 100% sang 2D cartoon.
   - Tạo lại 1 shot đơn cho `s01-l01-v1` (mở đầu 4 bóng) theo 2D cartoon với ràng buộc chặt **đúng 1 bóng người + 3 bóng cáo ngồi**.
3. **[P2 — Tinh chỉnh cục bộ cảnh 11 & phụ đề]** Sửa `s11-sheet-3` (`1/2` còn lại) để đặt bếp lò đốt then ngoài hiên/bếp trống thay vì cạnh giường, và chia nhẹ `7` phụ đề vượt `20 cps` trong `editing/subtitles/`.
