# STT Mishearing Log & Tiny AI Evaluation Dataset

Tài liệu ghi nhận **dữ liệu thực tế** từ `~/.pockethid/desktop.log` và `~/.pockethid/recent_transcripts.json` để:
1. Tối ưu từ điển/glossary tất định (chi phí xử lý rất thấp, không gọi mô hình LLM) trước khi tăng tải Tiny AI.
2. Làm bằng chứng đo đạc trước khi quyết định bật hoặc nâng cấp **Tiny AI** (đánh đổi tốc độ/RAM lấy độ chính xác).

> **Lưu ý về độ chính xác dữ liệu:** `recent_transcripts.json` lưu **`final_text` sau xử lý** (đã qua glossary/formatting), **không** mặc định là đầu ra STT raw nguyên bản. Để đánh giá công bằng `off / 0.5B / 1.5B` ở `v3.2.0`, cần ghi tách 4 cột: `STT raw → sau glossary → sau Tiny AI → bản người dùng sửa`.

## Cấu hình máy khi ghi nhận (2026-12-20 02:00–02:06)

| Thông số | Giá trị thực tế |
|---|---|
| Mô hình STT | `mad1999/pho-whisper-small-ct2` (offline local cache) |
| Ngôn ngữ | `vi` |
| `tiny_ai_mode` | **`off`** (`ai_edited=False` ở các lần dictation lúc 02:00–02:06) |
| `tiny_ai_model` | `jncraton/Qwen2.5-0.5B-Instruct-ct2-int8` *(độc lập với `agent_ai_fallback`)* |
| Nguồn thu | `phone` (lock-screen raw PCM stream 16 kHz) |
| `agent_ai_fallback` | `True` *(cấu hình độc lập, chỉ dùng cho Agent khi rule cố định không khớp)* |
| Độ trễ STT thực đo | `2.34s – 5.07s` cho audio `2.50s – 26.38s` |

## Bảng đối chiếu log thực tế vs. ý định người dùng

### A. Lệnh Agent (`desktop.log`)

| Thời gian | Log thực tế | Trạng thái cũ | Ý định | Phân loại | Xử lý |
|---|---|---|---|---|---|
| 02:00:44 | `xuống hàng.` | `EXECUTED -> Enter` | Enter | OK | Đã khớp |
| 02:00:55 | `sip inter. of.........` | `UNMATCHED` | `Shift+Enter` | Whisper hallucination tail + phonetic | Đã cắt đuôi `. <1-3 chữ>...` + thêm `sip`/`inter` |
| 02:03:41 | `hoàn tác.` | `EXECUTED -> Ctrl+Z` | Undo | OK | Đã khớp |
| 02:04:20 | `sip inter. of.........` | `UNMATCHED` | `Shift+Enter` | Lặp lại cùng mẫu lỗi | Đã sửa |
| 02:04:29 | `nhấn nút sếp và nút inter.` | `UNMATCHED` | `Shift+Enter` | Từ đệm tự nhiên (`nút`) + phonetic | Đã thêm `nút`/`nut` vào filler set |
| 02:06:04 | `cận tình về.` | `UNMATCHED` | `Ctrl+V` | Phonetic (`cận tình` → `ctrl`) | Đã thêm `can\s+tinh` vào toneless regex |

### B. Dictation (`recent_transcripts.json` — `final_text` sau xử lý)

| Thời gian | `final_text` ghi nhận | Từ/cụm nghe nhầm → Ý đúng | Loại lỗi | Trạng thái alias mặc định |
|---|---|---|---|---|
| 02:01:26 | `có vẻ hệ thống azern hiện tại vẫn đang chưa kìm đắm ví dụ như klopp là tôi đã nói là sếp inter và hệ thống azern hiện tại chưa có like option.` | `azern` → `Agent`<br>`like option` → `Live Caption`<br>`sếp inter` → `Shift+Enter` | Thuật ngữ VI+EN | Giữ `azern`; **đã gỡ `like option`** (đụng `"I like option B"`) |
| 02:02:23 | `có thể game nút ghi âm ... trên thanh tát ba góc bên tai trái nơi mà các cái quý ghệ mặc định của windows đang ở.` | `thanh tát ba` → `thanh taskbar`<br>`quý ghệ` → `widget`<br>`game` → `ghim` *(mơ hồ)* | Thuật ngữ + đồng âm | Giữ `thanh tát ba`, `quý ghệ`; **không** map global `game` |
| 02:03:27 *(đã Undo)* | `ờ tại trang cài đặt của ứng dụng android ờ cái nút blue ... bấm nút lu ...` | `nút lu` → `nút Lưu`<br>`nút blue` → `nút Lưu` *(mơ hồ với màu blue)* | Đồng âm + ngữ cảnh UI | Giữ `nút lu`; **không** map global `blue` |
| 02:04:03 | `cái nút lu trong trang cài đặt chưa có hiển thị là đã có sự thay đổi chưa được lu ...` | `nút lu` → `nút Lưu`<br>`được lu` → `được lưu` *(ngắn, dễ va chạm)* | Đồng âm | Giữ `nút lu` |
| 02:05:46 | `và bạn nhớ ghi và xem lại cái lốc ... tối u từ điển cho tini ai ... độ chính xét.` | `cái lốc` → `cái log` *(mơ hồ)*<br>`tini ai` → `Tiny AI`<br>`độ chính xét` → `độ chính xác` | Thuật ngữ + gần âm | Giữ `tini ai`, `độ chính xét`; **đã gỡ `cái lốc`** (đụng `"cái lốc máy"`) |

### C. Các alias mặc định đã **gỡ bỏ** vì gây sửa sai văn bản đúng (P1 Review `27b46ff`)
- **`áp` → `app`** *(làm hỏng `"sụt áp"`, `"mất áp"`, `"nâng áp"`, `"điều áp dưới tải"`, `"kém áp"`)*
- **`asen` → `Agent`** *(đụng `"nồng độ asen"`)*
- **`asian` → `Agent`** *(đụng `"Asian food"`)*
- **`cái lốc` → `cái log`** *(đụng `"cái lốc máy"`)*
- **`like option` → `Live Caption`** *(đụng `"I like option B"`)*

## Chỉ số ưu tiên cho v3.2.0
1. **Tỷ lệ câu vốn đúng nhưng bị hệ thống sửa thành sai** (*false-correction rate* — ưu tiên số 1, bảo vệ thuật ngữ kỹ thuật điện và tiếng Anh hợp lệ).
2. **Tách log 4 giai đoạn:** `STT raw → sau glossary → sau Tiny AI → bản người dùng sửa`.
3. **Benchmark thực chất `off / 0.5B / 1.5B`:** sau khi đã ghi nhận lần đầu chạy `Qwen2.5-1.5B-Instruct-ct2-int8` (`polish`, nạp `2.17s`), cần đo thêm trên nhiều câu có đủ `STT raw` trước khi kết luận.
