# Kịch bản kiểm thử thực tế — Live Caption & Thuật ngữ Việt–Anh

Dùng để kiểm chứng **model thật (`SherpaZipformerEngine`) + `DesktopCompanionController` thật + `PersonalGlossary` thật** trước mỗi lần đóng gói RC mới (tránh lỗi kiểu `SttResult(...)` lọt vào ô nhập hoặc nhân đôi chữ khi commit).

## 1. Quy tắc cổng kiểm thử (Release Gate)
1. **Không chỉ dùng `in` substring** — mọi assert đầu ra phải kiểm tra **chuỗi chính xác (`==`)** và đảm bảo không chứa `SttResult(`, `elapsed_ms=`, `avg_logprob=`, `Mạch câu trước:`, `Ngữ cảnh hiện tại:`.
2. **Kiểm tra vòng đời đầy đủ (Preview → Commit):**
   - `begin_phone_audio_stream` → `append_phone_audio_chunk` (nhận `live_caption` + Live-Type preview) → `finish_phone_audio_stream(commit=True)`.
   - Kiểm tra **nội dung cuối của bộ đệm ô nhập** không bị lặp, không bị cắt cụt, không rò metadata.
3. **Kiểm tra bảo toàn câu đúng (False-Correction = 0%):**
   - Số liệu, đơn vị, mã thiết bị (`110 kV`, `50 Hz`, `87T`, `IEC 60909`).
   - Từ phủ định (`không`, `chưa`, `đừng`, `cấm`).
   - Từ tiếng Việt trùng âm (`sụt áp`, `áp lực`, `huyết áp`, `ai ai cũng biết`, `mất áp`).

## 2. Bộ câu đọc mẫu thực tế (dành cho kiểm thử máy thật & chấm điểm)

| # | Câu đọc mẫu | Kỳ vọng đầu ra | Nhóm |
|---|---|---|---|
| 1 | *"Tôi đang thử dịch vụ AI model mới."* | Không chứa `SttResult(...)`, không lặp 2 lần | Live Caption + Commit |
| 2 | *"Hôm nay tôi kiểm tra lai cop sen và lai tai trên pô két ai đi."* | `Live Caption`, `Live-Type`, `PocketHID` | Glossary `programming_ai` |
| 3 | *"Kiểm tra con tếch win đô và gít hấp trước khi côm mít."* | `Context Window`, `GitHub`, `commit` | Glossary `programming_ai` |
| 4 | *"Bảo vệ sụt áp và mất áp cho đường dây 110 kV, 50 Hz, rơ le 87T theo IEC 60909."* | Giữ nguyên 100%, **không** đổi `áp → app` | Preservation |
| 5 | *"Tôi chưa cho phép phát hành phiên bản này."* | Giữ nguyên chữ **`chưa`** | Preservation (Negation) |
| 6 | *"Chuyện này ai ai cũng biết rồi."* | Giữ nguyên **`ai ai`**, **không** đổi thành `AI` | Homophone Guard |
| 7 | *"Mở ét táp kiểm tra ngắn mạch."* (khi bật pack `electrical_eng`) | `ETAP` | Glossary `electrical_eng` |
| 8 | *(Đọc dài 10 giây, đổi tab sang cửa sổ khác giữa lúc nói)* | Dừng chèn vào cửa sổ mới, giữ chữ trong History/Copy | Target Safety |

## 3. Lỗi đã ghi nhận từ kiểm thử thật (bắt buộc hồi quy)
- **`v3.1.4-rc.2` — Rò `repr(SttResult)`:** `_run_stream_preview` gọi `str(res or "")` thay vì `res.text` → gõ thẳng `SttResult(text='...', elapsed_ms=...)` vào ô nhập. *(Đã vá ở `v3.1.4-rc.3`.)*
- **`v3.1.4-rc.2` — Nhân đôi chữ khi kết thúc:** `_transcribe_and_inject` truyền `use_live_typer=False` dù preview đã gõ trước đó → ghép nối câu preview và câu cuối. *(Đã vá ở `v3.1.4-rc.3`.)*
- **`v3.1.4-rc.2` — Ảo giác `'Đúng'` trên khoảng lặng:** Zipformer 30M int8 trả `'Đúng'` khi nạp 1s im lặng tuyệt đối (`np.zeros`). *(Đã vá bằng cổng RMS `< 0.002` ở `v3.1.4-rc.3`.)*
- **`v3.1.4-rc.2` — Test chạm config thật:** `test_glossary_packs_and_patch_mode_api` thiếu `config_path=tmp_path / "desktop_config.json"` → ghi đè `~/.pockethid/desktop_config.json`. *(Đã cô lập.)*

## 4. Kết quả benchmark file audio thực tế (`ma_c_ngi_u_ri.mp3`)
- Thời lượng: **`167.52s`** (2m47s nhạc/giọng hát tiếng Việt, `rms=0.2562`).
- Giải mã **Zipformer 30M int8** (CPU):
  - Cold: `37.04s` (decode `36.99s`)
  - Warm: **`34.98s`** (`RTF = 0.21` — nhanh gấp ~**4.8×** thời gian thực).
  - Preview ngắn: `t=1.5s` (`98ms`), `t=3.0s` (`118ms`), `t=4.5s` (`165ms`), `t=6.0s` (`227ms`), `t=15.0s` (`456ms`).
- Bảo toàn từ điển (`programming_ai`): **0% sửa sai** (không biến dạng bất kỳ từ tiếng Việt nào trong toàn bộ lời bài hát).
- Giới hạn đã ghi nhận: ở đoạn dạo nhạc không lời (RMS > `0.002`), Zipformer có thể sinh từ đơn (`'Rồi'`, `'Không'`, `'Chào'`) và có lỗi đồng âm nhẹ do nhạc nền (`kính đó/kinh đô`, `chứ đọ/chữ đỏ`).
