# 📊 Đánh Giá Thị Trường & Hạn Chế Khách Quan — PocketHID

Tài liệu chi tiết đi kèm [README.md](../README.md) nhằm so sánh trung thực **PocketHID** với các công cụ nhập liệu giọng nói phổ biến hiện nay và công khai rõ các giới hạn hệ điều hành / phần cứng.

---

## 1. So Sánh Trực Diện Với Các Công Cụ Phổ Biến

| Tiêu chí | **PocketHID (`v2.4.1`)** | **Windows Voice Typing (`Win+H`)** | **Wispr Flow / Superwhisper** | **Voice trong khung chat AI Agent** |
| :--- | :--- | :--- | :--- | :--- |
| **Chi phí** | **0đ (Mã nguồn mở)** | 0đ (có sẵn Windows) | Trả phí (\$8–\$15/tháng cho Pro/Cloud) | Đi kèm app chat |
| **Gõ ở mọi ứng dụng Windows** | ✅ **Mọi app** (Chrome, Zalo, Word, IDE...) | ✅ Mọi app | ✅ Mọi app | ❌ **Chỉ gõ trong 1 ô chat** |
| **Gõ trực tiếp tại con trỏ (Live-Type)** | ✅ **Có** (mở khóa ĐT & iPhone PWA) | ✅ Có | ⚠️ Chủ yếu chốt sau khi nhả phím | ⚠️ Chờ dịch xong mới đổ vào ô chat |
| **Biến điện thoại thành Mic gần miệng** | ✅ **Có (Bluetooth không cần Wi-Fi + khóa màn hình)** | ❌ Phụ thuộc mic laptop xa/ồn quạt | ❌ Chủ yếu dùng mic laptop | ❌ Phụ thuộc mic máy tính |
| **Điều khiển PC bằng giọng nói (Agent `⚡` + Phím tắt + Chuột)** | ✅ **Mạnh nhất:** `Win+V`, `Ctrl+C/V/Z`, `Shift+Enter`, xóa ×N, Touchpad & BT HID | ❌ Rất hạn chế | ❌ Chỉ tập trung soạn thảo chữ | ❌ Không bấm phím tắt hệ thống |
| **Quyền riêng tư (Offline)** | ✅ **Mặc định cục bộ trên PC** (tùy chọn tự bật API tương thích OpenAI) | ❌ Đẩy audio lên Microsoft Cloud | ⚠️ Cloud mặc định (Superwhisper có local trên Mac) | ❌ Đẩy audio lên Cloud |
| **Chế độ dừng ghi âm (Human Control)** | ✅ **Tùy chọn `1.5s / 3s / 5s / Thủ công`** | ❌ Tự ngắt cứng | ✅ Giữ phím / thả phím | ⚠️ Tự ngắt theo dịch vụ |
| **Chống mất văn bản dài** | ✅ **Anti-Loss Vault (30 đoạn văn bản đã phiên âm) + tự chép Clipboard khi thiếu ô gõ** | ❌ Mất nếu quên chọn ô nhập | ✅ Có lịch sử | ❌ Mất nếu lỗi mạng |
| **Tiếng Việt pha tiếng Anh (VI+EN)** | ⚠️ **Khá → Tốt** (Google STT + Từ điển 0 ms; `PhoWhisper` thuần Việt dễ phiên âm từ Anh) | ⚠️ Khá (hay ngắt sớm, yếu từ chuyên ngành) | ✅ **Rất tốt** (model cloud lớn) | ✅ **Rất tốt** (model cloud lớn) |
| **Độ trễ đoạn dài 30s (không GPU)** | ⚠️ Mở khóa: **tức thì** • Khóa màn hình (CPU): **~7–12s** | ✅ Nhanh (Cloud) | ✅ Rất nhanh (~0.5–1.5s, Cloud) | ✅ Nhanh (~1–2s, Cloud) |

### Điểm mạnh cốt lõi
1. **Hệ sinh thái "1 Con Chuột + Không Bàn Phím" ở mức 0đ:** Gộp chung gõ giọng nói toàn hệ thống, Agent bấm tổ hợp phím & khoảng trống bàn phím, Touchpad/BT HID, và hỗ trợ cả Android lẫn iPhone Safari PWA.
2. **Thu âm sạch hơn mic laptop:** Đặt điện thoại gần miệng, kết nối Bluetooth RFCOMM không phụ thuộc Wi-Fi và hoạt động cả khi khóa màn hình Android.
3. **Riêng tư & kiểm soát hoàn toàn:** Từ điển cá nhân 0 ms tự đồng bộ `1 ĐT ↔ Nhiều PC`, Tiny LLM offline, Anti-Loss Vault cục bộ, thống kê RAM/Pin/ROI, không khóa hệ sinh thái và không thu phí thuê bao.

---

## 2. Giới Hạn Nền Tảng & Hạn Chế Khách Quan

Những giới hạn dưới đây đến từ **hệ điều hành / phần cứng / kiến trúc**, cần biết trước khi sử dụng:

1. **Giới hạn của iOS (Apple):**
   - Apple khóa hoàn toàn API giả lập Bluetooth HID (`BluetoothHidDevice`) và Bluetooth Classic RFCOMM trên iPhone.
   - Chế độ **iPhone Safari PWA (0đ)** chạy qua Wi-Fi LAN nội bộ và **không thể thu âm ngầm khi khóa màn hình iPhone** (iOS Safari tự cắt micro khi khóa máy). Muốn thu âm khóa màn hình & BLE trên iPhone bắt buộc cần app Native SwiftUI ký chứng chỉ Apple (\$99/năm cho TestFlight/App Store, hoặc sideload qua SideStore gia hạn mỗi 7 ngày).
2. **Giới hạn tốc độ CPU Offline & mô hình thuần Việt (`PhoWhisper`):**
   - Chạy offline 100% trên CPU laptop (không có GPU NVIDIA CUDA), `PhoWhisper-small` cần khoảng **~1–3 giây** cho câu ngắn và **~7–12 giây** cho đoạn thu dài 25–35 giây.
   - `PhoWhisper` tối ưu sâu cho tiếng Việt thuần nên hay **phiên âm từ tiếng Anh chuyên ngành sang âm Việt**. *(PocketHID đã bổ sung Tone-Insensitive Phonetic Agent + Từ điển 0 ms để bù đắp đáng kể, nhưng chưa thay thế hoàn toàn model song ngữ cỡ lớn trên cloud.)*
3. **Khác biệt hành vi Google Speech-to-Text giữa các hãng ROM Android:**
   - Một số bản ROM (MIUI/HyperOS, OneUI) có thể bỏ qua extra `SILENCE_LENGTH_MILLIS` hoặc tự ngắt phiên nghe dài của Google App. PocketHID đã có chế độ **`Thủ công`** tự nối mạch + Watchdog để hạn chế tối đa.
   - Để dùng chế độ mở khóa khi mất mạng, cần tải trước gói tiếng Việt offline trong ứng dụng Google trên điện thoại.
4. **Chế độ Bluetooth HID thuần (không chạy PocketHID Desktop trên PC):**
   - Nhập tiếng Việt qua reverse-Telex nên bắt buộc máy tính đích phải bật bộ gõ **Telex** (UniKey / EVKey). *(Khi dùng cùng PocketHID Desktop trên Windows thì không cần UniKey vì dùng Win32 `KEYEVENTF_UNICODE` trực tiếp.)*
5. **Phạm vi AI Agent:**
   - Agent hiện tối ưu cho **phím tắt, điều hướng và chuỗi thao tác bàn phím (< 5 ms)** — chưa hỗ trợ Computer-Use dạng nhìn màn hình (Vision) để tự tìm và click vào các nút UI bất kỳ.
