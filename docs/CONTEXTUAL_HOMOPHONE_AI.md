# Contextual Homophone AI — Định hướng Tiny AI cho PocketHID

Chuyển trọng tâm Tiny AI từ **viết lại cả câu (`polish`)** sang **phân biệt từ đồng âm, gần âm theo ngữ cảnh** (constrained candidate selection).

## 1. Vì sao đổi hướng?
Thực đo trên máy người dùng (`desktop.log`, 2026-12-20):
- `Qwen2.5-1.5B-Instruct-ct2-int8` chế độ `polish` mất **`10–23 giây/câu`**, tự rút gọn/cắt nội dung (`523 → 306` ký tự), và từng in ngược `Context Window` (`Ứng dụng: ... | Từ khóa chuyên ngành: ...`).
- Vấn đề thực tế là **chọn đúng từ theo ngữ cảnh** chứ không phải nhờ LLM viết lại văn phong.

## 2. Tập ví dụ chuẩn (seed benchmark)

| STT nhận được | Ngữ cảnh | Kết quả mong muốn |
|---|---|---|
| `ai ai` | Công nghệ, mô hình ngôn ngữ | `AI` |
| `ai ai` | Ai ai cũng biết | Giữ nguyên |
| `áp` | Lập trình, cài đặt phần mềm | `app` |
| `áp` | Điện áp, sụt áp, quá áp | Giữ nguyên |
| `ét táp` | Phân tích hệ thống điện | `ETAP` |
| `chắc list` | Quản lý công việc | `Checklist` |
| `mang đi chờ` | AI Master, phân công công việc | `Manager` |
| `sếp inter` | Chế độ Agent, thao tác bàn phím | `Shift + Enter` |
| `sếp` | Trao đổi công việc với cấp trên | Giữ nguyên |
| `ship enter` | Chế độ Agent, khung chat | `Shift + Enter` |

## 3. Kiến trúc 3 tầng

```mermaid
flowchart TD
    A[Giọng nói] --> B[STT nguyên bản]
    B --> C[Phát hiện từ nghi ngờ]
    C --> D[Đánh giá ngữ cảnh]
    E[Từ điển cá nhân] --> D
    F[Ứng dụng đang mở] --> D
    G[Các câu trước] --> D
    H[Thuật ngữ chuyên ngành] --> D
    D --> I{Đủ tin cậy?}
    I -->|Có| J[Chỉ thay từ sai]
    I -->|Không| K[Giữ nguyên]
    J --> L[Văn bản đầu ra]
    K --> L
```

- **Câu không chứa từ nghi ngờ:** bỏ qua AI hoàn toàn (không độ trễ cộng thêm, không rủi ro sửa sai).
- **Câu có từ nghi ngờ:** cho Tiny AI **chọn giữa các ứng viên (`A`/`B`/giữ nguyên)** bằng log-probability hoặc 1-token output — không sinh lại cả đoạn văn.
- **Không đủ tin cậy:** mặc định giữ nguyên để kéo **tỷ lệ sửa sai (`false-correction rate`)** xuống thấp nhất.

## 4. Lộ trình phiên bản
- **`v3.1.3`** — Ổn định Live-Type (`no-duplicate` / `window_switched`), chặn đủ nhãn rò rỉ ngữ cảnh (`mạch câu trước:`, `ngữ cảnh hiện tại:`), nút `Copy` dùng `latest_transcript`, `ship enter → Shift+Enter` (đã xong mã nguồn tại `275c9ad`, chờ đóng gói).
- **`v3.2.0`** — Ghi log đối chiếu 4 chặng (`STT raw → sau từ điển → sau AI → người dùng sửa`) và xây bộ kiểm thử theo ngữ cảnh (kèm benchmark `off / 0.5B / 1.5B`).
- **`v3.3.0`** — Bộ giải nghĩa đồng âm / gần âm theo ngữ cảnh (chọn ứng viên, ngưỡng tin cậy bảo thủ).
- **`v3.4.0`** — Cá nhân hóa theo thói quen phát âm và lĩnh vực làm việc của từng người dùng.

## 5. Tiêu chí nghiệm thu & quyền riêng tư
- **Tiêu chí chính:** `false-correction rate` (tỷ lệ câu vốn đúng bị sửa thành sai), độ trễ mỗi cụm nghi ngờ, tỷ lệ bảo toàn nguyên ý (0% cắt câu, 0% rò ngữ cảnh).
- **Quyền riêng tư:** xử lý cục bộ mặc định; chỉ lưu log đối chiếu local khi người dùng chủ động bật đánh giá, không gửi nội dung ra ngoài.
