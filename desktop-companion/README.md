# PocketHID Desktop Companion (Windows)

Ứng dụng đồng hành tùy chọn trên Windows giúp biến điện thoại PocketHID thành bộ điều khiển **1 tay + giọng nói ra chữ tiếng Việt chuẩn Unicode** trực tiếp vào mọi cửa sổ Windows (Word, Chrome, VS Code, Zalo, Slack, Notepad...) mà **không ghi đè Clipboard**.

Optional lightweight Windows companion for **PocketHID** enabling **one-hand PC control + offline Vietnamese/English voice-to-text** using Win32 `SendInput` (`KEYEVENTF_UNICODE`) without clobbering the user's clipboard.

---

## Kiến trúc 2 chế độ / Dual-Mode Architecture

### 1. Chế độ ưu tiên 1 — Bluetooth HID Hotkey → PC Mic (100% Offline, không cần Wi-Fi)
- Bấm nút **Voice (1 tay)** trên **PocketHID Android** → điện thoại gửi tổ hợp phím chuẩn Bluetooth HID `Ctrl+Alt+Space`.
- **PocketHID Desktop Companion** bắt phím tắt toàn cục Windows (`RegisterHotKey`, không cần quyền Admin), bật thu âm microphone trên PC (`sounddevice`, 16 kHz mono).
- Bấm thêm lần nữa để dừng → phiên âm **100% offline** bằng `faster-whisper` (mặc định model `small`, hỗ trợ tiếng Việt có dấu / tiếng Anh, không cần API key).
- Thực thi lệnh giọng nói (`xuống dòng`, `xóa từ`, `sao chép`, `hoàn tác`...) hoặc gõ thẳng ký tự Unicode vào cửa sổ đang mở qua Win32 `SendInput`.

### 2. Chế độ ưu tiên 2 — LAN Bridge tùy chọn (Opt-in Wi-Fi HTTP/JSON)
- Mặc định **TẮT** (`lan_enabled: false`, chỉ bind `127.0.0.1`).
- Khi bật (qua System Tray → `LAN Bridge (Wi-Fi)` hoặc cờ `--lan`), máy tính mở HTTP server nội bộ xác thực bằng header `X-PocketHID-Token` (token 32 ký tự hex sinh ngẫu nhiên an toàn):
  - **Kích hoạt mic PC từ xa**: `POST /trigger/toggle`, `/trigger/start`, `/trigger/stop`
  - **Gõ tiếng Việt từ mic điện thoại thẳng vào PC**: `POST /inject/text` (phù hợp khi PC không có mic hoặc ở xa mic PC!)

---

## Cài đặt & Chạy / Installation & Quick Start

Yêu cầu: **Windows 10/11**, **Python 3.10+**.

```powershell
cd desktop-companion

# 1. Tạo môi trường ảo (khuyên dùng)
python -m venv .venv
.\.venv\Scripts\Activate.ps1

# 2. Cài dependencies
pip install -r requirements.txt
pip install -e .

# 3. Khởi chạy (System Tray + Floating Mic Pill không cướp focus)
python -m pockethid_desktop
```

### Tùy chọn dòng lệnh / CLI Options

```powershell
# Xem địa chỉ LAN IP, Port và X-PocketHID-Token để nhập vào PocketHID Android
python -m pockethid_desktop --show-token

# Chạy kèm LAN Bridge (Wi-Fi) với tiếng Việt và model small
python -m pockethid_desktop --lan --lang vi --model small

# Chạy nền không giao diện (Headless)
python -m pockethid_desktop --headless --hotkey ctrl+alt+space --lang vi

# Đổi phím tắt sang F13 hoặc Ctrl+Shift+Space
python -m pockethid_desktop --hotkey ctrl+shift+space
```

---

## Cách ghép nối với PocketHID Android / Pairing Guide

### Cách A: Không cần Wi-Fi (BT HID `Ctrl+Alt+Space`)
1. Kết nối Bluetooth HID giữa điện thoại PocketHID và PC Windows như bình thường.
2. Mở **PocketHID Desktop Companion** trên Windows (thấy biểu tượng micro ở System Tray và thanh pill nổi màu xanh `Ready (ctrl+alt+space)`).
3. Đặt con trỏ chuột vào ô nhập liệu bất kỳ trên Windows.
4. Trên điện thoại PocketHID (**One-Hand Mode**), nhấn nút **Mic / Voice** → thanh pill đổi sang đỏ (`Đang nghe...`) → nói tiếng Việt/Anh → nhấn lại lần nữa để dừng và tự động điền chữ!

### Cách B: Dùng LAN Bridge (Wi-Fi chung mạng)
1. Bật LAN Bridge bằng một trong 2 cách:
   - Click chuột phải vào icon System Tray → bật **LAN Bridge (Wi-Fi)** → chọn **Copy LAN Info (IP:Port + Token)**, hoặc
   - Chạy `python -m pockethid_desktop --show-token` rồi chạy `python -m pockethid_desktop --lan`.
2. Trên **PocketHID Android Settings**, nhập:
   - **Desktop IP**: IP LAN của PC (ví dụ `192.168.1.42`)
   - **Port**: `8765` (mặc định)
   - **Token**: chuỗi 32 ký tự hex ở dòng `Auth Token`
3. (Nếu Windows Firewall hỏi, chọn **Allow access on Private networks**.)

---

## Bảng lệnh giọng nói / Voice Command Cheat Sheet (VI & EN)

Khi nói **đúng cụm lệnh** (không phân biệt hoa/thường hay dấu câu cuối), companion sẽ thực thi phím tắt tương ứng thay vì gõ chữ. Câu nói thông thường chứa từ khóa bên trong vẫn được gõ ra đầy đủ để tránh kích hoạt nhầm.

| Lệnh / Command | Tiếng Việt | English | Phím Windows |
|---|---|---|---|
| `enter` | `xuống dòng`, `gửi đi`, `nhấn enter` | `enter`, `new line`, `send` | `Enter` |
| `backspace` | `xóa ký tự`, `xóa chữ` | `backspace` | `Backspace` |
| `delete_word` | `xóa từ` | `delete word` | `Ctrl+Backspace` |
| `select_all` | `chọn tất cả` | `select all` | `Ctrl+A` |
| `copy` | `sao chép` | `copy` | `Ctrl+C` |
| `paste` | `dán`, `dán ra` | `paste` | `Ctrl+V` |
| `undo` | `hoàn tác`, `quay lại thao tác` | `undo` | `Ctrl+Z` |
| `tab` | `thụt lề`, `tab` | `tab` | `Tab` |
| `escape` | `thoát`, `hủy` | `escape` | `Esc` |

---

## Hợp đồng LAN HTTP API / LAN Bridge Contract

Mọi request **bắt buộc** có header:

```http
X-PocketHID-Token: <32-hex-token>
```

Nếu thiếu hoặc sai token, server trả về `401 Unauthorized` (`{"ok": false, "error": "unauthorized"}`). Kích thước body tối đa là `16384` bytes (`413 Payload Too Large` nếu vượt quá).

| Method & Path | Request JSON | Response `200 OK` |
|---|---|---|
| `GET /health` | *(none)* | `{"ok": true, "state": "idle", "language": "vi", "backend": "faster-whisper (small)", "hotkey": "ctrl+alt+space", "last_transcript": "", "version": "1.1.0"}` |
| `POST /trigger/toggle` | *(optional)* | `{"ok": true, "state": "recording"}` |
| `POST /trigger/start` | *(optional)* | `{"ok": true, "state": "recording"}` |
| `POST /trigger/stop` | *(optional)* | `{"ok": true, "state": "transcribing"}` |
| `POST /inject/text` | `{"text": "Xin chào Tiếng Việt!", "auto_commands": true}` | `{"ok": true, "action": "text", "text": "Xin chào Tiếng Việt!"}` |
| `POST /inject/command` | `{"command": "enter"}` | `{"ok": true, "action": "command", "command": "enter"}` |

---

## Cấu hình & Biến môi trường / Configuration

File cấu hình tự động lưu tại `~/.pockethid/desktop_config.json`. Có thể ghi đè bằng biến môi trường:

| Biến môi trường | Mặc định | Mô tả |
|---|---|---|
| `POCKETHID_HOTKEY` | `ctrl+alt+space` | Phím tắt toàn cục Windows |
| `POCKETHID_LANGUAGE` | `vi` | `vi`, `en`, hoặc `auto` |
| `POCKETHID_STT_BACKEND` | `faster_whisper` | `faster_whisper` (offline) hoặc `openai_compatible` |
| `POCKETHID_WHISPER_MODEL` | `small` | Model `faster-whisper` (`tiny`, `base`, `small`, `medium`...) |
| `POCKETHID_LAN_ENABLED` | `false` | `true` / `false` |
| `POCKETHID_LAN_PORT` | `8765` | Cổng TCP (`1024..65535`) |
| `POCKETHID_LAN_BIND_HOST` | `127.0.0.1` / `0.0.0.0` | Tự đổi sang `0.0.0.0` khi bật LAN |
| `POCKETHID_API_KEY` | *(trống)* | API key cho backend `openai_compatible` (Groq/OpenAI) |
| `POCKETHID_API_BASE_URL` | `https://api.openai.com/v1` | Endpoint tương thích OpenAI `/audio/transcriptions` |

---

## Đóng gói file `.exe` / Build Standalone Executable

```powershell
pip install -e ".[dev]"
.\scripts\build_exe.ps1
# Output: dist\PocketHID-Desktop.exe
```

Hoặc đóng gói dạng thư mục để khởi động nhanh hơn:

```powershell
.\scripts\build_exe.ps1 -OneDir
```

## Chạy kiểm thử / Running Unit Tests

```powershell
python -m pytest
```
