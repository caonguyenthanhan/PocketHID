# Bài học đắt giá — 2026-12-21

## 1. Bối cảnh thực tế từ log (`01:36–01:39`)
- **Chưa tìm/so sánh giải pháp mã nguồn mở nhẹ trước khi tự gồng `faster-whisper` + `Qwen2.5-0.5B`:**
  - Câu `8.36s` trên luồng khóa màn hình (PCM thô) bị `mad1999/pho-whisper-small-ct2` xử lý mất **`52.77s`**, cộng `Tiny AI (format)` thêm **`4.75s`** (tổng chờ ~`57.5s`) → người dùng đổi cửa sổ trong lúc chờ nên bị chặn chèn (`window_switched`).
- **Khoá cứng thay vì cho người dùng chọn có cảnh báo:**
  - Ở `v3.1.3-rc.8`, dù người dùng bật `live_type_enabled`, backend vẫn chặn cứng trên Chrome / VS Code / Zalo / IDE. Bài học: **mặc định an toàn + cho phép opt-in + cảnh báo rủi ro rõ ràng** tốt hơn khóa cứng tước quyền chọn của người dùng.
- **Độ lệch mô phỏng vs trải nghiệm thật:**
  - Dựng tới 8 vòng RC và 605+ test giả lập trước khi cài thử trên máy thật khiến vấn đề thật (độ trễ `52.7s`, trải nghiệm streaming ở con trỏ, luồng khóa màn hình PCM không có partial text) chỉ lộ ra sau cùng.

## 2. Nguyên tắc áp dụng từ giờ
1. **Ưu tiên khảo sát GitHub open-source trước khi tự viết lại:**
   - Streaming STT tiếng Việt nhẹ: **`moonshine-ai/moonshine`** (`moonshine-streaming-tiny-vi`, ~27M params) và **`k2-fsa/sherpa-onnx`** (`sherpa-onnx-zipformer-vi-30M-int8-2026-02-09`, 30M int8 / 6.000h tiếng Việt).
   - Kiến trúc streaming Python & VAD: **`KoljaB/RealtimeSTT`**, **`collabora/WhisperLive`**.
   - App dictation mã nguồn mở cùng hướng (Tauri / Windows / local-first): **`OpenWhispr/openwhispr`**, **`harry0703/FlashVoice`**, **`nasadunadu/DictaZero`**.
2. **Bảo toàn dữ liệu đi kèm quyền tự chủ:** mặc định tắt hành vi rủi ro cao, nhưng luôn có tùy chọn opt-in rõ ràng kèm cảnh báo hậu quả thực tế (không tự xóa/sửa thầm lặng; hướng tới *inline suggestion chip* `Tab` để nhận / `Esc` bỏ qua).
3. **Kiểm thử sớm trên thiết bị thật** với dữ liệu thực tế thay vì kéo dài vòng giả lập thuần túy.
