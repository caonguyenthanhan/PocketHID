# 🗺️ Lộ Trình Phát Triển PocketHID

Tài liệu chi tiết đi kèm [README.md](../README.md).

---

## Đã phát hành

- **`v2.0.0`:** Finish vs Cancel, dấu câu nội tuyến có bảo vệ từ ghép tiếng Việt, Tiny LLM offline (Qwen2.5 CT2 INT8), Mic khóa màn hình 2 tầng (IMA-ADPCM 4:1 qua BT RFCOMM), thống kê RAM/Pin/ROI.
- **`v2.1.0`:** AI Control & Agent 2 tầng (`⚡` + `Ctrl+Alt+A`), hàng rào an toàn 3 vùng (Xanh/Vàng/Đỏ), `VoiceAgentHidFallback` trên Android.
- **`v2.2.0`:** Tối ưu Google STT (Silence Watchdog + gõ liên tục theo câu), lọc ồn phần cứng `NoiseSuppressor` + nối tiếp `adpcmStepIndex`, Từ điển cá nhân 0 ms + `DomainContextWindow`, mở rộng bộ lệnh Agent "Keyboard-Only Gaps" (`×1..10`).
- **`v2.3.0` / `v2.3.1`:** Chế độ **iPhone Safari PWA (0đ)** + chuột Touchpad đa điểm qua Wi-Fi LAN, **Gõ trực tiếp ngay tại con trỏ (`InPlaceLiveTyper`)**, giao diện Cài đặt Android 3 tab, hotfix chặn banner khóa màn hình.
- **`v2.4.0`:** Agent ngữ âm không dấu (xử lý lỗi `PhoWhisper`), chế độ **Human Control** (`1.5s / 3s / 5s / Thủ công — mặc định`), Từ điển cá nhân di động **`1 ĐT ↔ Nhiều PC`** (Last-Write-Wins), và **Anti-Loss Transcript Vault** (lưu cục bộ 30 câu + fallback Clipboard).
- **`v2.4.1`:** Tối ưu hóa lại toàn bộ giao diện & menu **PocketHID Desktop** thành **Trung tâm Cài đặt 4 tab gọn nhẹ (`Kết nối` · `Giọng nói & AI` · `Từ điển` · `Hệ thống`)** và rút gọn menu chuột phải / khay hệ thống.

---

## Kế hoạch tiếp theo (`v2.5.0+`)

1. **Lock-Screen Streaming Live-Type:** Giải mã trượt theo cửa sổ lăn (~1.5s + VAD + chốt tiền tố) ngay trên luồng Bluetooth IMA-ADPCM để **khóa màn hình điện thoại vẫn hiện chữ trực tiếp tại con trỏ PC**.
2. **Tùy chọn Hybrid Cloud STT (Opt-in BYOK):** Giữ mặc định 100% offline miễn phí, nhưng cho phép tự dán API key cá nhân (như Groq `whisper-large-v3-turbo` ~0.3s) cho người cần tốc độ tức thì & song ngữ VI+EN cực chuẩn.
3. **Nút hông chuột Push-to-Talk (`XBUTTON1` / `XBUTTON2`)** + phát hiện click chuột đổi vị trí con trỏ trong cùng 1 cửa sổ để Live-Type an toàn tuyệt đối.
4. **Native iOS App (tùy chọn trong `ios/`):** `AVAudioSession` background audio + BLE cho ai cần khóa màn hình trên iPhone (cài qua SideStore 0đ hoặc TestFlight \$99/năm).
