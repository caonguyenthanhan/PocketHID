# PocketHID

<p align="center">
  <img src="https://img.shields.io/badge/Desktop-v3.1.2-0078D6?style=for-the-badge&logo=windows&logoColor=white" alt="PocketHID Desktop v3.1.2" />
  <img src="https://img.shields.io/badge/Android-v2.4.3-3DDC84?style=for-the-badge&logo=android&logoColor=white" alt="PocketHID Android v2.4.3" />
  <img src="https://img.shields.io/badge/iPhone-Safari_PWA-A855F7?style=for-the-badge&logo=apple&logoColor=white" alt="iPhone Safari PWA" />
</p>

> Một tay cầm chuột. Mọi thao tác còn lại bằng giọng nói.
>
> Biến điện thoại thành micro, bàn phím và chuột không dây cho máy tính. Đọc văn bản, ra lệnh và sử dụng phím tắt ngay trong ứng dụng bạn đang làm việc.
>
> Miễn phí · Không cần tài khoản · Xử lý cục bộ theo mặc định

| Chế độ | Kích hoạt | Nhiệm vụ |
| :--- | :--- | :--- |
| Gõ văn bản | Ghi âm · Ctrl+Alt+Space · Mic ĐT | Gõ tại con trỏ chuột; tùy chọn tự dừng 1.5s, 3s, 5s hoặc thủ công; tự lưu 30 đoạn văn bản đã phiên âm gần nhất. |
| Ra lệnh AI | ⚡ · Ctrl+Alt+A · Lệnh AI | Bấm phím tắt (Win+V, Ctrl+C/V/Z/A, Shift+Enter, cách/xóa nhiều lần), hiểu lệnh không dấu hoặc nghe lệch âm như "sếp inter", "cận tình về", "thu hồi" — đồng thời chặn các từ đứng riêng dễ bắn nhầm. |

---

## Tải về

| Nền tảng | Phiên bản mới nhất | Ghi chú |
| :--- | :--- | :--- |
| Windows 10/11 | [PocketHID-Desktop-Setup-v3.1.2.exe](https://github.com/caonguyenthanhan/PocketHID/releases/download/v3.1.2/PocketHID-Desktop-Setup-v3.1.2.exe) | Audio Duck, ghim góc trái Taskbar, migration từ điển an toàn, sửa LAN `/phone/status` |
| Android 9+ | [PocketHID-v2.4.3-android-release.apk](https://github.com/caonguyenthanhan/PocketHID/releases/download/v2.4.3/PocketHID-v2.4.3-android-release.apk) | Giao diện đồng nhất, tránh đè thanh trạng thái, tự chuyển Mic PC khi bận cuộc gọi |
| iPhone / iPad | Quét QR mục iPhone trên PC | Mở Safari → Chia sẻ → Thêm vào Màn hình chính |

### Dùng thử nhanh
1. Mở PocketHID Desktop, đặt con trỏ vào Notepad hoặc khung chat.
2. Bấm Ghi âm (Ctrl+Alt+Space), nói một câu rồi dừng — chữ hiện tại con trỏ.
3. Bấm ⚡ (Ctrl+Alt+A), nói "chọn tất cả" hoặc "thu hồi" (xem Live Caption ngay trên thanh nổi khi dùng Android mở khóa; Mic PC và Android khóa màn hình giải mã sau khi dừng nói).

Lần đầu dùng micro PC hoặc Tiny AI có thể cần tải mô hình nhận diện giọng nói.

### Kết nối điện thoại
- **Android:** Bật Bluetooth, mở Cài đặt → Kết nối trên PC rồi quét QR từ app. Hỗ trợ thu âm khi khóa màn hình (chỉ Android). Vẫn dùng được chế độ Bluetooth thuần không cần app PC (cần bộ gõ Telex khi gõ tiếng Việt).
- **iPhone:** Dùng chung Wi-Fi, bật LAN Bridge và quét QR mục iPhone bằng Camera. Có đọc văn bản, lệnh AI, bàn di chuột và từ điển; micro dừng khi khóa màn hình.

---

## Tính năng nổi bật

- **Tự giảm/tắt loa PC khi ghi âm (Audio Duck):** giảm xuống 10% (đã kiểm chứng thực tế trên Windows 11) hoặc tắt hẳn tiếng khi bắt đầu thu, tự khôi phục khi dừng; tôn trọng thao tác chỉnh âm lượng bằng tay và có tùy chọn loại trừ tai nghe.
- **Ghim thanh micro nổi góc trái Taskbar Windows 11:** 1 click từ nút Ghim trên thanh nổi hoặc từ menu khay hệ thống (đồng bộ 2 chiều), giữ nổi mà không cướp focus ô đang gõ.
- **Trung tâm Cài đặt `Giọng nói & AI` trực quan:** bảng thông số so sánh 8 mô hình STT / 2 mô hình Tiny AI, bảng Gợi ý Bật / Tắt tối ưu, thanh lưu dính đáy kèm nút **Lưu thay đổi màu đỏ** khi chưa lưu và nút **Hoàn tác**.
- **An toàn hơn cho lệnh giọng nói & iPhone PWA:** Live Caption ngay trên thanh nổi khi ở chế độ Agent; từ điển đa từ lọc lỗi nghe nhầm thực tế; quản lý danh tính bản nháp iPhone PWA tránh cắt chữ hoặc tự gửi lại lệnh sau lỗi mạng.
- **Đồng bộ & chống mất dữ liệu:** tự chuyển sang Mic PC khi điện thoại bận cuộc gọi, tự lưu 30 đoạn văn bản đã phiên âm gần nhất, đồng bộ từ điển giữa điện thoại và PC.
- **Android `v2.4.3` hoàn thiện hơn:** Gamepad co giãn không cắt nút (tối thiểu `32dp`), tương phản chữ đạt WCAG AA, sửa chồng lấn thanh trạng thái và cập nhật trong ứng dụng hỗ trợ hậu tố `-rc`.

---

## Hình ảnh thực tế

<p align="center">
  <img src="image/screenshot_desktop_hub_connect.png" alt="PocketHID Desktop — Kết nối" width="88%" />
</p>
<p align="center">
  <img src="image/screenshot_desktop_pill.png" alt="Thanh micro nổi có nút Ghim góc trái Taskbar" width="46%" />
</p>

<details>
<summary>Xem thêm giao diện Desktop (Light, Dark, INS Mode & các tab)</summary>

<p align="center">
  <img src="image/screenshot_desktop_hub_connect_ins.png" alt="Desktop INS Mode — Kết nối" width="48%" />
  <img src="image/screenshot_desktop_hub_connect_dark.png" alt="Desktop Dark Mode — Kết nối nâng cao" width="48%" />
</p>
<p align="center">
  <img src="image/screenshot_desktop_hub_voice.png" alt="Giọng nói và AI — Thông số model & thanh Lưu" width="48%" />
  <img src="image/screenshot_desktop_hub_glossary.png" alt="Từ điển cá nhân" width="48%" />
</p>
<p align="center">
  <img src="image/screenshot_desktop_hub_history.png" alt="Lịch sử văn bản" width="48%" />
  <img src="image/screenshot_desktop_hub_system_ins.png" alt="Hệ thống và thống kê (INS Mode)" width="48%" />
</p>
<p align="center">
  <img src="image/screenshot_desktop_hub_system.png" alt="Hệ thống và thống kê (Light Mode)" width="48%" />
  <img src="image/screenshot_desktop_hub_connect_iphone.png" alt="Ghép nối iPhone Safari" width="48%" />
</p>

</details>

<details>
<summary>Xem ảnh Android & iPhone Safari</summary>

<p align="center">
  <img src="image/screenshot_onehand_portrait.jpg" alt="Điều khiển một tay" width="28%" />
  <img src="image/screenshot_iphone_pwa.png" alt="Giao diện iPhone Safari" width="28%" />
</p>
<p align="center">
  <img src="image/screenshot_keyboard_landscape.jpg" alt="Bàn phím ngang" width="62%" />
</p>
<p align="center">
  <img src="image/screenshot_mouse_trackpad.jpg" alt="Trackpad" width="48%" />
  <img src="image/screenshot_gamepad.jpg" alt="Gamepad" width="48%" />
</p>
<p align="center">
  <img src="image/screenshot_presenter_landscape.jpg" alt="Trình chiếu ngang" width="48%" />
  <img src="image/screenshot_presenter_portrait.jpg" alt="Trình chiếu dọc" width="28%" />
  <img src="image/screenshot_onehand_landscape.jpg" alt="Một tay ngang" width="48%" />
</p>

> Một số ảnh Desktop chụp ở chu kỳ giao diện `v3.0.0` trước khi nâng nhãn phiên bản lên `v3.1.2`. Chưa có ảnh mới cho màn hình Cài đặt Android 3 tab (chạy `--target android` khi cắm điện thoại qua USB).

</details>

---

## Gợi ý nâng cấp & tính năng tiếp theo

### Cải thiện từ sử dụng thực tế
- **Live Caption cho Mic PC & khóa màn hình Android:** chạy streaming Whisper theo từng đoạn ngắn để chữ hiện dần ngay khi nói ở mọi nguồn micro (hiện chỉ có chữ tạm tức thì qua nhận diện hệ thống Android khi mở khóa).
- **Audio Duck tự phục hồi khi cắm lại loa:** gắn bộ lắng nghe sự kiện thiết bị Windows để tự mở tiếng lại ngay khi loa từng bị rút được kết nối lại.
- **Đánh giá thực chất Tiny AI (`0.5B` vs `1.5B` vs `off`):** đo độ trễ và tỷ lệ sửa đúng từ đồng âm (`game`/`ghim`, `blue`/`lưu`) dựa trên dữ liệu thực tế tại [docs/STT_MISHEARING_LOG.md](docs/STT_MISHEARING_LOG.md).
- **Đồng nhất cảnh báo nút Lưu trên Android:** rà soát trang Cài đặt Android để báo rõ khi có thay đổi chưa lưu giống Desktop.
- **Live Caption cho iPhone PWA chế độ Agent:** hiện bản tạm trên thanh Pill khi gõ/đọc lệnh trên Safari.

### Ý tưởng tính năng mới đáng cân nhắc
- **Ngữ cảnh ứng dụng tự động:** tự đổi prompt/từ điển theo cửa sổ đang mở (ví dụ IDE → ưu tiên thuật ngữ code; chat → ưu tiên câu ngắn tự nhiên).
- **Preset nhanh theo tình huống:** 1 click chuyển giữa *Văn phòng / Yên tĩnh* (`pho-whisper-small`, Tiny AI tắt), *Chính xác cao* (`pho-whisper-medium`, `format`), và *Họp / Tai nghe* (loại trừ tai nghe, tắt khẩu lệnh dấu câu).
- **Tạo & quản lý lệnh tắt giọng nói riêng ngay trong Hub:** thêm/sửa macro (ví dụ *"mở terminal"* → tổ hợp phím tùy chọn) không cần sửa file cấu hình.
- **Báo cáo chất lượng STT tuần:** thống kê thời gian tiết kiệm, số lệnh Agent khớp/chưa khớp để biết từ nào cần thêm vào từ điển cá nhân.

---

## Đánh giá & giới hạn

- **Điểm mạnh:** Hoạt động ở mọi app Windows, thu âm rõ nhờ điện thoại gần miệng, đồng bộ từ điển giữa điện thoại và nhiều PC, giữ an toàn 30 đoạn văn bản đã phiên âm.
- **Giới hạn:** iPhone chỉ chạy qua Wi-Fi và dừng khi khóa máy; nhận diện bằng CPU laptop chậm vài giây với đoạn dài và dễ phiên âm từ tiếng Anh; một số máy Android tự ngắt phiên nghe dài.

Chi tiết so sánh (Win+H, Wispr Flow, chat AI): [docs/BENCHMARK_AND_LIMITATIONS.md](docs/BENCHMARK_AND_LIMITATIONS.md) · Lộ trình: [docs/ROADMAP.md](docs/ROADMAP.md) · Nhật ký nghe nhầm thực tế: [docs/STT_MISHEARING_LOG.md](docs/STT_MISHEARING_LOG.md)

---

<details>
<summary>Dành cho lập trình viên</summary>

```powershell
# Android (JDK 17 + SDK 35)
.\gradlew.bat testDebugUnitTest assembleDebug

# Windows Desktop v3.1.2 (3 lớp: Python FastAPI --onedir + React/Tailwind + Tauri v2)
cd desktop-companion
python -m pip install -e ".[dev]"
python -m pytest
cd web; npm ci; npm test; npm run build
cd ..\shell; npm ci; npm run build
```

```powershell
# Chụp lại ảnh giao diện (dữ liệu demo cô lập, tự nhận Edge/Chrome; hỗ trợ --target android)
python desktop-companion\scripts\capture_snapshots.py --list
python desktop-companion\scripts\capture_snapshots.py
```

Android dùng Bluetooth HID + RFCOMM; Desktop `v3.1.2` theo kiến trúc 3 lớp (Tauri v2 + WebView2, FastAPI `--onedir` bind `127.0.0.1:0` có token, React 18 + Tailwind 3). Quyền riêng tư: `allowBackup="false"`, token LAN qua `#token=`. Xử lý cục bộ theo mặc định; chỉ gửi âm thanh ra ngoài nếu bạn tự cấu hình `openai_compatible` API (hoặc dùng nhận diện hệ thống Google khi mở khóa trên Android).

</details>

---

Cao Nguyễn Thành An · Apache License 2.0
