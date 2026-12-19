"""iPhone Safari PWA (Progressive Web App) asset generator & URL builder (v2.3.0).

Serves a self-contained, zero-cost, zero-external-CDN mobile Web App directly from
``DesktopLanServer`` over local Wi-Fi so any iPhone (or iPad/Android) user can:

1. Scan the **🍎 iPhone (Safari)** QR code on PC with the native Camera app.
2. Open ``http://<LAN-IP>:<PORT>/iphone#token=<LAN_TOKEN>`` directly in Safari.
3. Tap **Share → Add to Home Screen** to install PocketHID as a full-screen App
   with **$0 Apple Developer fee** and **no 90-day TestFlight expiry**.
4. Dictate Vietnamese/English live straight into the PC cursor (with 0 ms
   ``PersonalGlossary``, inline punctuation, ``DomainContextWindow``, Tiny AI,
   and true In-Place Live-Type), fire 2-tier Agent ``⚡`` commands & Keyboard-Only
   Gaps, trigger the PC microphone remotely, and control the Windows mouse via
   a multi-touch trackpad.

Security invariants:
- Pairing URL carries the LAN token strictly in the URL ``#token=`` fragment
  (NEVER sent in HTTP GET request lines, server logs, or ``Referer`` headers).
- Static PWA shell assets contain zero secrets or user data.
- Every control/status API call requires the ``X-PocketHID-Token`` header.
"""

from __future__ import annotations

from functools import lru_cache
import html
import io
import json
from urllib.parse import quote

_INVALID_LAN_IPS: frozenset[str] = frozenset({"", "127.0.0.1", "0.0.0.0"})


def build_iphone_pwa_url(
    *,
    lan_ip: str,
    lan_port: int = 8765,
    lan_token: str = "",
) -> str:
    """Build the clickable Safari QR URL ``http://<lan_ip>:<port>/iphone#token=<token>``.

    Returns ``""`` if ``lan_ip`` is loopback/wildcard/empty or ``lan_token`` is empty.
    """
    clean_ip = lan_ip.strip() if isinstance(lan_ip, str) else ""
    clean_token = lan_token.strip() if isinstance(lan_token, str) else ""
    if clean_ip in _INVALID_LAN_IPS or not clean_token:
        return ""
    if isinstance(lan_port, bool) or not isinstance(lan_port, int) or not (1 <= lan_port <= 65535):
        raise ValueError(f"lan_port must be an integer in 1..65535, got {lan_port!r}.")
    return f"http://{clean_ip}:{lan_port}/iphone#token={quote(clean_token, safe='')}"


@lru_cache(maxsize=4)
def render_pwa_icon_png(size: int = 192) -> bytes:
    """Render a crisp dark OLED Apple-touch / PWA PNG icon using Pillow (cached)."""
    from PIL import Image, ImageDraw

    px = max(64, min(512, int(size)))
    img = Image.new("RGBA", (px, px), (9, 9, 11, 255))
    draw = ImageDraw.Draw(img)

    # Subtle teal/cyan outer ring
    pad = max(6, px // 18)
    draw.rounded_rectangle(
        (pad, pad, px - pad, px - pad),
        radius=px // 5,
        fill=(15, 23, 42, 255),
        outline=(6, 182, 212, 255),
        width=max(3, px // 36),
    )

    # Glowing emerald/cyan microphone badge
    cx = px // 2
    mic_w = int(px * 0.22)
    mic_top = int(px * 0.20)
    mic_bottom = int(px * 0.54)
    draw.rounded_rectangle(
        (cx - mic_w // 2, mic_top, cx + mic_w // 2, mic_bottom),
        radius=mic_w // 2,
        fill=(34, 211, 238, 255),
    )

    cradle_r = int(px * 0.20)
    cradle_top = int(px * 0.34)
    cradle_bottom = int(px * 0.66)
    stroke = max(4, px // 22)
    draw.arc(
        (cx - cradle_r, cradle_top, cx + cradle_r, cradle_bottom),
        start=0,
        end=180,
        fill=(248, 250, 252, 255),
        width=stroke,
    )
    stand_bottom = int(px * 0.78)
    draw.line((cx, cradle_bottom, cx, stand_bottom), fill=(248, 250, 252, 255), width=stroke)
    base_half = int(px * 0.14)
    draw.line(
        (cx - base_half, stand_bottom, cx + base_half, stand_bottom),
        fill=(248, 250, 252, 255),
        width=stroke,
    )

    buf = io.BytesIO()
    img.save(buf, format="PNG", optimize=True)
    return buf.getvalue()


def render_pwa_manifest() -> bytes:
    """Return ``manifest.webmanifest`` bytes for iOS/Android Add-to-Home-Screen."""
    manifest = {
        "name": "PocketHID — AI PC Remote",
        "short_name": "PocketHID",
        "description": "Điều khiển máy tính Windows bằng giọng nói AI, Agent và Touchpad từ iPhone qua Wi-Fi LAN.",
        "start_url": "/iphone",
        "scope": "/",
        "display": "standalone",
        "orientation": "portrait",
        "background_color": "#09090B",
        "theme_color": "#09090B",
        "icons": [
            {
                "src": "/iphone/icon-192.png",
                "sizes": "192x192",
                "type": "image/png",
                "purpose": "any maskable",
            },
            {
                "src": "/iphone/icon-512.png",
                "sizes": "512x512",
                "type": "image/png",
                "purpose": "any maskable",
            },
        ],
    }
    return json.dumps(manifest, ensure_ascii=False, indent=2).encode("utf-8")


def render_pwa_service_worker() -> bytes:
    """Return a minimal safe Service Worker that NEVER caches authenticated API calls."""
    sw_js = """// PocketHID iPhone Safari PWA Service Worker (network-first, zero API caching)
self.addEventListener('install', (event) => {
  self.skipWaiting();
});
self.addEventListener('activate', (event) => {
  event.waitUntil(self.clients.claim());
});
self.addEventListener('fetch', (event) => {
  // Always go straight to the local PC server so live voice/mouse/auth stay fresh
  return;
});
"""
    return sw_js.encode("utf-8")


def render_iphone_pwa_html(*, pc_name: str = "PocketHID PC", version: str = "2.3.0") -> bytes:
    """Render the complete zero-dependency iPhone Safari PWA HTML document."""
    safe_pc = html.escape(pc_name or "PocketHID PC")
    safe_ver = html.escape(version or "2.3.0")

    page = f"""<!DOCTYPE html>
<html lang="vi">
<head>
<meta charset="utf-8" />
<meta name="viewport" content="width=device-width, initial-scale=1, maximum-scale=1, user-scalable=no, viewport-fit=cover" />
<meta name="apple-mobile-web-app-capable" content="yes" />
<meta name="apple-mobile-web-app-status-bar-style" content="black-translucent" />
<meta name="apple-mobile-web-app-title" content="PocketHID" />
<meta name="theme-color" content="#09090B" />
<link rel="manifest" href="/iphone/manifest.webmanifest" />
<link rel="apple-touch-icon" sizes="192x192" href="/iphone/icon-192.png" />
<title>PocketHID — {safe_pc}</title>
<style>
:root {{
  --bg: #09090B;
  --surface: #18181B;
  --card: #222228;
  --border: #32323A;
  --fg: #F4F4F5;
  --muted: #A1A1AA;
  --cyan: #06B6D4;
  --cyan-dark: #0E7490;
  --green: #22C55E;
  --amber: #F59E0B;
  --amber-dark: #78350F;
  --red: #EF4444;
  --purple: #7C3AED;
}}
* {{ box-sizing: border-box; -webkit-tap-highlight-color: transparent; }}
html, body {{
  margin: 0; padding: 0; width: 100%; height: 100%;
  background: var(--bg); color: var(--fg);
  font-family: -apple-system, BlinkMacSystemFont, "SF Pro Text", "Segoe UI", Roboto, sans-serif;
  overflow: hidden;
}}
body {{
  display: flex; flex-direction: column;
  padding-top: env(safe-area-inset-top);
  padding-bottom: env(safe-area-inset-bottom);
}}
.topbar {{
  display: flex; align-items: center; justify-content: space-between;
  padding: 10px 14px; background: var(--surface); border-bottom: 1px solid var(--border);
  flex-shrink: 0;
}}
.brand {{ display: flex; align-items: center; gap: 8px; font-weight: 700; font-size: 15px; }}
.dot {{ width: 9px; height: 9px; border-radius: 50%; background: var(--muted); display: inline-block; }}
.dot.ok {{ background: var(--green); box-shadow: 0 0 8px var(--green); }}
.dot.err {{ background: var(--red); }}
.pill-status {{ font-size: 11px; color: var(--muted); background: var(--card); padding: 4px 9px; border-radius: 999px; border: 1px solid var(--border); }}
.a2hs-banner {{
  display: none; align-items: center; justify-content: space-between; gap: 8px;
  padding: 8px 12px; background: #0C4A6E; color: #E0F2FE; font-size: 12px; line-height: 1.35;
  border-bottom: 1px solid #0284C7; flex-shrink: 0;
}}
.a2hs-banner button {{
  background: transparent; border: none; color: #BAE6FD; font-size: 16px; padding: 2px 6px; cursor: pointer;
}}
.toast {{
  position: fixed; top: calc(env(safe-area-inset-top) + 52px); left: 50%; transform: translateX(-50%);
  background: rgba(24,24,27,0.96); color: #F8FAFC; border: 1px solid var(--cyan);
  padding: 8px 14px; border-radius: 999px; font-size: 13px; font-weight: 600;
  z-index: 60; opacity: 0; pointer-events: none; transition: opacity 0.18s ease;
  max-width: 90vw; white-space: nowrap; overflow: hidden; text-overflow: ellipsis;
}}
.toast.show {{ opacity: 1; }}
main {{ flex: 1; overflow-y: auto; -webkit-overflow-scrolling: touch; padding: 12px; display: flex; flex-direction: column; gap: 10px; }}
.tab-panel {{ display: none; flex-direction: column; gap: 10px; flex: 1; }}
.tab-panel.active {{ display: flex; }}
.seg {{
  display: grid; grid-template-columns: 1fr 1fr; gap: 6px;
  background: var(--surface); padding: 4px; border-radius: 12px; border: 1px solid var(--border);
}}
.seg button {{
  height: 40px; border: none; border-radius: 9px; font-size: 14px; font-weight: 700;
  background: transparent; color: var(--muted); cursor: pointer;
}}
.seg button.active-dict {{ background: var(--cyan-dark); color: #FFF; }}
.seg button.active-agent {{ background: #B45309; color: #FEF3C7; }}
.voice-card {{
  background: var(--surface); border: 1px solid var(--border); border-radius: 14px; padding: 12px;
  display: flex; flex-direction: column; gap: 8px;
}}
.voice-card.agent-mode {{ border-color: var(--amber); }}
.voice-header {{ display: flex; align-items: center; justify-content: space-between; font-size: 12px; color: var(--muted); }}
.pause-select {{
  background: var(--card); color: var(--fg); border: 1px solid var(--border);
  border-radius: 8px; padding: 4px 8px; font-size: 12px; font-weight: 600;
}}
#voiceInput {{
  width: 100%; min-height: 92px; max-height: 160px; resize: none;
  background: #0F0F13; color: #FFFFFF; border: 1.5px solid var(--cyan-dark);
  border-radius: 12px; padding: 12px; font-size: 17px; line-height: 1.4;
  outline: none;
}}
#voiceInput:focus {{ border-color: var(--cyan); box-shadow: 0 0 0 2px rgba(6,182,212,0.22); }}
.agent-mode #voiceInput {{ border-color: #B45309; }}
.agent-mode #voiceInput:focus {{ border-color: var(--amber); box-shadow: 0 0 0 2px rgba(245,158,11,0.25); }}
.voice-actions {{ display: grid; grid-template-columns: 1fr auto; gap: 8px; }}
.btn {{
  min-height: 44px; border: 1px solid var(--border); border-radius: 11px;
  background: var(--card); color: var(--fg); font-size: 13px; font-weight: 700;
  padding: 0 12px; cursor: pointer; display: inline-flex; align-items: center; justify-content: center; gap: 6px;
  user-select: none; -webkit-user-select: none;
}}
.btn:active {{ transform: scale(0.97); opacity: 0.9; }}
.btn-primary {{ background: var(--cyan-dark); border-color: var(--cyan); color: #FFF; }}
.btn-agent {{ background: #B45309; border-color: var(--amber); color: #FEF3C7; }}
.btn-danger {{ background: #7F1D1D; border-color: #DC2626; color: #FEE2E2; }}
.btn-green {{ background: #15803D; border-color: #22C55E; color: #FFF; }}
.btn-purple {{ background: #5B21B6; border-color: #8B5CF6; color: #FFF; }}
.confirm-bar {{
  display: none; align-items: center; justify-content: space-between; gap: 8px;
  background: #451A03; border: 1px solid var(--amber); border-radius: 12px; padding: 10px 12px;
}}
.confirm-bar.show {{ display: flex; }}
.confirm-label {{ font-size: 13px; font-weight: 700; color: #FDE68A; }}
.quick-grid {{ display: grid; grid-template-columns: repeat(4, 1fr); gap: 7px; }}
.quick-grid-3 {{ display: grid; grid-template-columns: repeat(3, 1fr); gap: 7px; }}
.quick-grid .btn, .quick-grid-3 .btn {{ min-height: 44px; font-size: 12px; padding: 0 6px; }}
.section-label {{ font-size: 11px; font-weight: 700; color: var(--muted); text-transform: uppercase; letter-spacing: 0.5px; margin-top: 2px; }}

/* Touchpad tab */
.pad-wrap {{ display: flex; flex-direction: column; gap: 10px; flex: 1; min-height: 0; }}
#touchpad {{
  flex: 1; min-height: 280px; background: radial-gradient(circle at center, #1E1E26 0%, #121217 100%);
  border: 1.5px solid var(--border); border-radius: 16px; touch-action: none;
  display: flex; flex-direction: column; align-items: center; justify-content: center;
  color: #52525B; font-size: 13px; text-align: center; padding: 16px; user-select: none; -webkit-user-select: none;
}}
.mouse-row {{ display: grid; grid-template-columns: 1fr auto 1fr; gap: 8px; }}
.sens-row {{ display: flex; align-items: center; gap: 10px; font-size: 12px; color: var(--muted); padding: 0 4px; }}
.sens-row input {{ flex: 1; accent-color: var(--cyan); }}

/* D-Pad & Keyboard-Only Gaps tab */
.dpad {{ display: grid; grid-template-columns: repeat(3, 1fr); gap: 7px; max-width: 270px; margin: 0 auto; width: 100%; }}
.sym-grid {{ display: grid; grid-template-columns: repeat(7, 1fr); gap: 6px; }}
.sym-grid .btn {{ min-height: 44px; font-size: 16px; font-family: ui-monospace, SFMono-Regular, monospace; padding: 0; }}
.glossary-card {{
  background: var(--surface); border: 1px solid var(--border); border-radius: 14px;
  padding: 12px; display: flex; flex-direction: column; gap: 8px;
}}
.glossary-title {{ display: flex; align-items: center; justify-content: space-between; font-size: 13px; font-weight: 700; }}
.glossary-meta {{ font-size: 11px; color: var(--muted); font-weight: 500; }}
.glossary-check {{
  display: flex; align-items: center; gap: 8px; font-size: 12px; color: var(--fg); cursor: pointer;
}}
.glossary-check input {{ width: 16px; height: 16px; accent-color: var(--cyan); flex-shrink: 0; }}
.glossary-field-label {{ font-size: 11px; color: var(--muted); font-weight: 600; }}
.glossary-textarea {{
  width: 100%; resize: vertical; background: #0F0F13; color: var(--fg);
  border: 1px solid var(--border); border-radius: 10px; padding: 8px 10px;
  font-size: 13px; line-height: 1.35; font-family: inherit; outline: none;
}}
.glossary-textarea:focus {{ border-color: var(--cyan); }}
.glossary-mono {{ font-family: ui-monospace, SFMono-Regular, monospace; font-size: 12px; }}

/* Bottom navigation */
nav {{
  display: grid; grid-template-columns: repeat(3, 1fr); gap: 4px;
  background: var(--surface); border-top: 1px solid var(--border); padding: 6px 10px;
  flex-shrink: 0;
}}
nav button {{
  background: transparent; border: none; color: var(--muted); border-radius: 10px;
  padding: 7px 4px; font-size: 11px; font-weight: 700; display: flex; flex-direction: column;
  align-items: center; gap: 2px; cursor: pointer;
}}
nav button span.ico {{ font-size: 18px; line-height: 1; }}
nav button.active {{ background: rgba(6,182,212,0.16); color: var(--cyan); }}

/* Auth Gate modal */
#authModal {{
  position: fixed; inset: 0; background: rgba(9,9,11,0.96); z-index: 80;
  display: none; align-items: center; justify-content: center; padding: 20px;
}}
#authModal.show {{ display: flex; }}
.auth-card {{
  width: 100%; max-width: 360px; background: var(--surface); border: 1px solid var(--border);
  border-radius: 16px; padding: 18px; display: flex; flex-direction: column; gap: 12px;
}}
.auth-card h2 {{ margin: 0; font-size: 17px; }}
.auth-card p {{ margin: 0; font-size: 13px; color: var(--muted); line-height: 1.45; }}
.auth-card input {{
  width: 100%; height: 44px; border-radius: 10px; border: 1px solid var(--border);
  background: #0F0F13; color: #FDE047; padding: 0 12px; font-family: ui-monospace, monospace; font-size: 14px;
}}
</style>
</head>
<body>
  <div class="topbar">
    <div class="brand">
      <span id="connDot" class="dot"></span>
      <span>PocketHID</span>
    </div>
    <div id="statusBadge" class="pill-status">{safe_pc} • v{safe_ver}</div>
  </div>

  <div id="a2hsBanner" class="a2hs-banner">
    <span>📲 <b>Cài như App iPhone (0đ):</b> bấm nút <b>Chia sẻ (↑)</b> ở Safari → <b>Thêm vào MH chính</b></span>
    <button id="dismissA2hs" aria-label="Đóng">✕</button>
  </div>

  <div id="toast" class="toast"></div>

  <main>
    <!-- TAB 1: VOICE + AGENT -->
    <section id="tab-voice" class="tab-panel active">
      <div class="seg">
        <button id="modeDictBtn" class="active-dict">🎙 Gõ văn bản</button>
        <button id="modeAgentBtn">⚡ Lệnh Agent</button>
      </div>

      <div id="confirmBar" class="confirm-bar">
        <span id="confirmLabel" class="confirm-label">⚠️ Xác nhận lệnh?</span>
        <div style="display:flex;gap:6px;">
          <button id="confirmYesBtn" class="btn btn-green" style="min-height:36px;padding:0 12px;">✓ Chạy</button>
          <button id="confirmNoBtn" class="btn btn-danger" style="min-height:36px;padding:0 10px;">✕</button>
        </div>
      </div>

      <div id="voiceCard" class="voice-card">
        <div class="voice-header">
          <span id="voiceHint">Chạm ô dưới → bấm nút 🎙 trên bàn phím iPhone</span>
          <select id="pauseSelect" class="pause-select" aria-label="Tự gửi khi ngừng nói">
            <option value="1500">Tự gửi 1.5s</option>
            <option value="3000">Tự gửi 3.0s</option>
            <option value="5000">Tự gửi 5.0s</option>
            <option value="0" selected>Thủ công (không tự gửi)</option>
          </select>
        </div>
        <textarea id="voiceInput" autocomplete="off" autocorrect="on" spellcheck="true"
          placeholder="Chạm vào đây rồi bấm Micro (🎙) góc dưới bàn phím iPhone... Chữ sẽ hiện trực tiếp tại con trỏ PC!"></textarea>
        <div class="voice-actions">
          <button id="sendNowBtn" class="btn btn-primary">⏎ Gửi ngay lên PC</button>
          <button id="clearBtn" class="btn btn-danger">✕ Hủy</button>
        </div>
      </div>

      <div class="section-label">Thao tác nhanh 1 tay</div>
      <div class="quick-grid">
        <button class="btn" data-agent="mở windows v">Win+V</button>
        <button class="btn" data-agent="sao chép">Ctrl+C</button>
        <button class="btn" data-agent="dán">Ctrl+V</button>
        <button class="btn" data-agent="hoàn tác">Ctrl+Z</button>
        <button class="btn" data-agent="xuống hàng">↵ Enter</button>
        <button class="btn" data-agent="xuống hàng không gửi">⇧↵ Mềm</button>
        <button class="btn" data-agent="khoảng cách">␣ Cách</button>
        <button class="btn" data-agent="xóa từ">⌫ Xóa từ</button>
      </div>

      <div class="section-label">Điều khiển Mic trên PC từ xa</div>
      <div class="quick-grid-3">
        <button id="pcMicBtn" class="btn btn-purple">🎙 Mic PC</button>
        <button id="pcAgentBtn" class="btn btn-agent">⚡ Lệnh PC</button>
        <button class="btn" data-agent="chuyển cửa sổ">Alt+Tab</button>
      </div>
    </section>

    <!-- TAB 2: MULTI-TOUCH TRACKPAD -->
    <section id="tab-mouse" class="tab-panel">
      <div class="pad-wrap">
        <div id="touchpad">
          <div style="font-size:28px;margin-bottom:6px;">🖱</div>
          <div><b>1 ngón:</b> Di chuột / Chạm = Click trái</div>
          <div style="margin-top:4px;"><b>2 ngón:</b> Vuốt dọc = Cuộn trang / Chạm = Click phải</div>
        </div>
        <div class="sens-row">
          <span>Tốc độ chuột</span>
          <input id="sensSlider" type="range" min="0.8" max="2.8" step="0.1" value="1.5" />
          <span id="sensVal">1.5x</span>
        </div>
        <div class="mouse-row">
          <button id="leftClickBtn" class="btn btn-primary">Chuột trái</button>
          <button id="dragLockBtn" class="btn">Kéo giữ</button>
          <button id="rightClickBtn" class="btn">Chuột phải</button>
        </div>
        <div class="quick-grid-3">
          <button id="scrollUpBtn" class="btn">⬆ Cuộn lên</button>
          <button id="dblClickBtn" class="btn">Click đúp</button>
          <button id="scrollDownBtn" class="btn">⬇ Cuộn xuống</button>
        </div>
      </div>
    </section>

    <!-- TAB 3: KEYBOARD-ONLY GAPS & SYSTEM -->
    <section id="tab-keys" class="tab-panel">
      <div class="section-label">Điều hướng chính xác</div>
      <div class="dpad">
        <button class="btn" data-agent="đầu dòng">Home</button>
        <button class="btn" data-agent="lên">↑</button>
        <button class="btn" data-agent="lên trang">PgUp</button>
        <button class="btn" data-agent="trái">←</button>
        <button class="btn" data-agent="xuống hàng">↵</button>
        <button class="btn" data-agent="phải">→</button>
        <button class="btn" data-agent="cuối dòng">End</button>
        <button class="btn" data-agent="xuống">↓</button>
        <button class="btn" data-agent="xuống trang">PgDn</button>
      </div>

      <div class="section-label">Ký tự đặc biệt</div>
      <div class="sym-grid">
        <button class="btn" data-agent="a còng">@</button>
        <button class="btn" data-agent="dấu thăng">#</button>
        <button class="btn" data-agent="gạch chéo">/</button>
        <button class="btn" data-agent="gạch ngược">\\</button>
        <button class="btn" data-agent="gạch dưới">_</button>
        <button class="btn" data-agent="dấu sao">*</button>
        <button class="btn" data-agent="dấu bằng">=</button>
      </div>

      <div class="section-label">Phím tắt hay dùng</div>
      <div class="quick-grid">
        <button class="btn" data-agent="thụt lề">Tab</button>
        <button class="btn" data-agent="lùi lề">⇧Tab</button>
        <button class="btn" data-agent="thoát">Esc</button>
        <button class="btn" data-agent="đổi bộ gõ">VI/EN</button>
        <button class="btn" data-agent="chọn tất cả">Ctrl+A</button>
        <button class="btn" data-agent="lưu">Ctrl+S</button>
        <button class="btn" data-agent="chụp màn hình">Chụp MH</button>
        <button class="btn" data-agent="về màn hình chính">Desktop</button>
        <button class="btn" data-agent="tăng âm lượng">🔊 +</button>
        <button class="btn" data-agent="giảm âm lượng">🔉 -</button>
        <button class="btn" data-agent="tắt tiếng">🔇 Mute</button>
        <button class="btn" data-agent="xóa nguyên dòng">Xóa dòng</button>
      </div>

      <div class="glossary-card">
        <div class="glossary-title">
          <span>📖 Từ điển &amp; Ngữ cảnh PC</span>
          <span id="glossaryMeta" class="glossary-meta"></span>
        </div>
        <label class="glossary-check">
          <input id="glossaryEnabled" type="checkbox" checked />
          <span>Tự sửa từ nghe nhầm 0 ms</span>
        </label>
        <label class="glossary-check">
          <input id="domainContextEnabled" type="checkbox" checked />
          <span>Nhớ ngữ cảnh cửa sổ &amp; 3 câu</span>
        </label>
        <label class="glossary-field-label" for="glossaryKeywords">Từ khóa ưu tiên (ngăn bằng dấu phẩy)</label>
        <textarea id="glossaryKeywords" class="glossary-textarea" rows="2" placeholder="Tiny LLM, Context Window, PocketHID..."></textarea>
        <label class="glossary-field-label" for="glossaryAliases">Từ nghe nhầm → từ đúng (mỗi dòng 1 cặp)</label>
        <textarea id="glossaryAliases" class="glossary-textarea glossary-mono" rows="3" placeholder="nghe nhầm = từ đúng"></textarea>
        <button id="saveGlossaryBtn" class="btn btn-primary" style="width:100%;">💾 Lưu &amp; Đồng bộ PC</button>
      </div>

      <div style="margin-top:auto;padding-top:8px;">
        <button id="reauthBtn" class="btn" style="width:100%;">🔑 Đổi Token / Ghép đôi lại</button>
      </div>
    </section>
  </main>

  <nav>
    <button class="active" data-tab="voice"><span class="ico">🎙</span><span>Giọng nói</span></button>
    <button data-tab="mouse"><span class="ico">🖱</span><span>Chuột</span></button>
    <button data-tab="keys"><span class="ico">⌨</span><span>Phím nhanh</span></button>
  </nav>

  <div id="authModal">
    <div class="auth-card">
      <h2>🔑 Kết nối PocketHID PC</h2>
      <p>Mở <b>PocketHID Desktop → ⚙ Mã QR &amp; Cài đặt → tab 🍎 iPhone (Safari)</b> rồi quét mã QR, hoặc dán Token 32 ký tự bên dưới.</p>
      <input id="tokenInput" type="text" placeholder="Dán Token LAN..." autocomplete="off" />
      <button id="saveTokenBtn" class="btn btn-primary">Kết nối ngay</button>
    </div>
  </div>

<script>
(() => {{
  const TOKEN_KEY = "pockethid_lan_token";
  const SENS_KEY = "pockethid_mouse_sens";
  const PAUSE_KEY = "pockethid_pause_ms";

  let token = "";
  let mode = "dictation"; // "dictation" | "agent"
  const savedPause = localStorage.getItem(PAUSE_KEY);
  const allowedPauses = new Set([0, 1500, 3000, 5000]);
  let pauseMs = (savedPause !== null && allowedPauses.has(Number(savedPause))) ? Number(savedPause) : 0;
  let mouseSens = Number(localStorage.getItem(SENS_KEY) || 1.5);
  let pauseTimer = null;
  let lastPartialSent = "";
  let lastPartialSentAt = 0;
  let dragLocked = false;

  const $ = (id) => document.getElementById(id);
  const connDot = $("connDot");
  const statusBadge = $("statusBadge");
  const toastEl = $("toast");
  const voiceCard = $("voiceCard");
  const voiceInput = $("voiceInput");
  const voiceHint = $("voiceHint");
  const pauseSelect = $("pauseSelect");
  const modeDictBtn = $("modeDictBtn");
  const modeAgentBtn = $("modeAgentBtn");
  const confirmBar = $("confirmBar");
  const confirmLabel = $("confirmLabel");
  const authModal = $("authModal");
  const tokenInput = $("tokenInput");
  const glossaryEnabled = $("glossaryEnabled");
  const domainContextEnabled = $("domainContextEnabled");
  const glossaryKeywords = $("glossaryKeywords");
  const glossaryAliases = $("glossaryAliases");
  const glossaryMeta = $("glossaryMeta");
  const saveGlossaryBtn = $("saveGlossaryBtn");

  let toastTimer = null;
  function showToast(msg) {{
    toastEl.textContent = msg;
    toastEl.classList.add("show");
    clearTimeout(toastTimer);
    toastTimer = setTimeout(() => toastEl.classList.remove("show"), 2200);
  }}

  function readTokenFromHash() {{
    const hash = window.location.hash || "";
    const m = hash.match(/token=([^&]+)/i);
    return m ? decodeURIComponent(m[1]).trim() : "";
  }}

  function isStandalone() {{
    return Boolean(window.navigator.standalone) || window.matchMedia("(display-mode: standalone)").matches;
  }}

  function bootstrapToken() {{
    const hashToken = readTokenFromHash();
    if (hashToken) {{
      token = hashToken;
      try {{ localStorage.setItem(TOKEN_KEY, token); }} catch (_e) {{}}
      // In standalone Home Screen mode, clean hash immediately.
      // In regular Safari, keep #token in hash so "Add to Home Screen" preserves login!
      if (isStandalone()) {{
        try {{ history.replaceState(null, "", "/iphone"); }} catch (_e) {{}}
      }}
    }} else {{
      try {{ token = (localStorage.getItem(TOKEN_KEY) || "").trim(); }} catch (_e) {{ token = ""; }}
    }}
  }}

  async function api(path, method = "GET", body = null) {{
    if (!token) {{
      authModal.classList.add("show");
      throw new Error("missing_token");
    }}
    const opts = {{
      method,
      headers: {{ "X-PocketHID-Token": token }},
      cache: "no-store",
    }};
    if (body !== null) {{
      opts.headers["Content-Type"] = "application/json; charset=utf-8";
      opts.body = JSON.stringify(body);
    }}
    const res = await fetch(path, opts);
    if (res.status === 401) {{
      connDot.className = "dot err";
      authModal.classList.add("show");
      throw new Error("unauthorized");
    }}
    return await res.json();
  }}

  function renderGlossaryForm(data) {{
    if (!data || typeof data !== "object") return;
    if ("glossary_enabled" in data) glossaryEnabled.checked = Boolean(data.glossary_enabled);
    if ("domain_context_enabled" in data) domainContextEnabled.checked = Boolean(data.domain_context_enabled);
    const kws = Array.isArray(data.user_keywords) ? data.user_keywords : [];
    glossaryKeywords.value = kws.join(", ");
    const aliases = (data.user_aliases && typeof data.user_aliases === "object") ? data.user_aliases : {{}};
    glossaryAliases.value = Object.entries(aliases).map(([k, v]) => `${{k}} = ${{v}}`).join("\\n");
    const ts = Number(data.updated_at || 0);
    glossaryMeta.textContent = ts > 0 ? new Date(ts * 1000).toLocaleTimeString("vi-VN", {{ hour: "2-digit", minute: "2-digit" }}) : "";
  }}

  async function loadGlossary() {{
    try {{
      const g = await api("/glossary", "GET");
      if (g && g.ok) renderGlossaryForm(g);
    }} catch (_e) {{}}
  }}

  async function saveGlossary() {{
    const rawKws = (glossaryKeywords.value || "").split(/[,\\n]+/);
    const seen = new Set();
    const userKeywords = [];
    for (const part of rawKws) {{
      const clean = part.trim();
      if (clean && !seen.has(clean.toLowerCase())) {{
        seen.add(clean.toLowerCase());
        userKeywords.push(clean);
      }}
    }}
    const userAliases = {{}};
    const lines = (glossaryAliases.value || "").split(/\\r?\\n/);
    for (const line of lines) {{
      const idx = line.indexOf("=");
      if (idx <= 0) continue;
      const src = line.slice(0, idx).trim();
      const dst = line.slice(idx + 1).trim();
      if (src && dst) userAliases[src] = dst;
    }}
    const payload = {{
      glossary_enabled: Boolean(glossaryEnabled.checked),
      domain_context_enabled: Boolean(domainContextEnabled.checked),
      user_keywords: userKeywords,
      user_aliases: userAliases,
      updated_at: Math.floor(Date.now() / 1000),
    }};
    try {{
      const res = await api("/glossary", "POST", payload);
      if (res && res.ok) {{
        if (res.glossary) renderGlossaryForm(res.glossary);
        if (res.action === "keep_local") {{
          showToast("ℹ️ Đã giữ bản từ điển mới hơn trên PC");
        }} else {{
          showToast("✅ Đã lưu & đồng bộ PC");
        }}
      }} else {{
        showToast("❌ Không đồng bộ được từ điển");
      }}
    }} catch (_e) {{
      showToast("❌ Lỗi lưu từ điển lên PC");
    }}
  }}

  async function checkHealthAndRegister() {{
    try {{
      const h = await api("/health", "GET");
      if (h && h.ok) {{
        connDot.className = "dot ok";
        statusBadge.textContent = `LAN v${{h.version || "{safe_ver}"}}`;
        authModal.classList.remove("show");
        await api("/phone/register", "POST", {{ device_name: "iPhone Safari" }});
        loadGlossary();
      }}
    }} catch (_e) {{
      connDot.className = "dot err";
    }}
  }}

  function setMode(nextMode) {{
    clearTimeout(pauseTimer);
    pauseTimer = null;
    mode = nextMode;
    if (mode === "agent") {{
      modeDictBtn.className = "";
      modeAgentBtn.className = "active-agent";
      voiceCard.classList.add("agent-mode");
      voiceHint.textContent = "⚡ Nói lệnh Windows (vd: mở windows v, xuống hàng không gửi, xóa 2 từ)";
      $("sendNowBtn").className = "btn btn-agent";
      $("sendNowBtn").textContent = "⚡ Chạy lệnh ngay";
    }} else {{
      modeDictBtn.className = "active-dict";
      modeAgentBtn.className = "";
      voiceCard.classList.remove("agent-mode");
      voiceHint.textContent = "Chạm ô dưới → bấm nút 🎙 trên bàn phím iPhone (gõ trực tiếp vào PC!)";
      $("sendNowBtn").className = "btn btn-primary";
      $("sendNowBtn").textContent = "⏎ Gửi ngay lên PC";
    }}
  }}

  function sendPartialThrottled(text) {{
    if (mode !== "dictation") return;
    const now = Date.now();
    if (text === lastPartialSent || (now - lastPartialSentAt) < 150) return;
    lastPartialSent = text;
    lastPartialSentAt = now;
    api("/phone/status", "POST", {{ state: "listening", partial_text: text }}).catch(() => {{}});
  }}

  async function commitCurrentInput() {{
    clearTimeout(pauseTimer);
    pauseTimer = null;
    const text = (voiceInput.value || "").trim();
    if (!text) return;
    voiceInput.value = "";
    lastPartialSent = "";

    try {{
      if (mode === "agent") {{
        const res = await api("/agent/execute", "POST", {{ text }});
        if (res.action === "agent_confirm") {{
          confirmLabel.textContent = `⚠️ Xác nhận bấm ${{res.summary}}?`;
          confirmBar.classList.add("show");
          showToast(`⚠️ Cần xác nhận: ${{res.summary}}`);
        }} else if (res.action === "agent_blocked") {{
          showToast(`🛑 ${{res.reason || "Đã chặn lệnh nguy hiểm"}}`);
        }} else if (res.action === "agent_executed") {{
          confirmBar.classList.remove("show");
          showToast(`⚡ ${{res.summary}}`);
        }} else {{
          showToast("⚡ Chưa hiểu lệnh");
        }}
      }} else {{
        const res = await api("/inject/text", "POST", {{ text, auto_commands: true }});
        if (res.action === "command") {{
          showToast(`✓ Lệnh: ${{res.command}}`);
        }} else if (res.action === "text") {{
          showToast("✓ Đã gõ lên PC");
        }}
      }}
    }} catch (_e) {{
      showToast("❌ Mất kết nối tới PC");
    }}
  }}

  voiceInput.addEventListener("input", () => {{
    const val = voiceInput.value || "";
    clearTimeout(pauseTimer);
    if (!val.trim()) {{
      lastPartialSent = "";
      return;
    }}
    sendPartialThrottled(val);
    const effDelay = mode === "agent"
      ? (pauseMs > 0 ? Math.min(pauseMs, 1100) : 0)
      : pauseMs;
    if (effDelay > 0) {{
      pauseTimer = setTimeout(() => {{ commitCurrentInput(); }}, effDelay);
    }}
  }});

  $("sendNowBtn").addEventListener("click", () => commitCurrentInput());
  $("clearBtn").addEventListener("click", () => {{
    clearTimeout(pauseTimer);
    voiceInput.value = "";
    lastPartialSent = "";
    api("/phone/status", "POST", {{ state: "idle", partial_text: "" }}).catch(() => {{}});
    showToast("Đã hủy");
  }});

  pauseSelect.value = String(pauseMs);
  pauseSelect.addEventListener("change", () => {{
    const parsed = Number(pauseSelect.value);
    pauseMs = Number.isFinite(parsed) && parsed >= 0 ? parsed : 0;
    try {{ localStorage.setItem(PAUSE_KEY, String(pauseMs)); }} catch (_e) {{}}
    if (pauseMs === 0) {{
      clearTimeout(pauseTimer);
      pauseTimer = null;
    }}
  }});

  saveGlossaryBtn.addEventListener("click", () => saveGlossary());

  modeDictBtn.addEventListener("click", () => setMode("dictation"));
  modeAgentBtn.addEventListener("click", () => setMode("agent"));

  $("confirmYesBtn").addEventListener("click", async () => {{
    confirmBar.classList.remove("show");
    try {{
      const res = await api("/agent/confirm", "POST", {{}});
      showToast(`⚡ Đã chạy ${{res.summary || ""}}`);
    }} catch (_e) {{}}
  }});
  $("confirmNoBtn").addEventListener("click", async () => {{
    confirmBar.classList.remove("show");
    api("/agent/dismiss", "POST", {{}}).catch(() => {{}});
    showToast("Đã hủy lệnh");
  }});

  document.querySelectorAll("[data-agent]").forEach((btn) => {{
    btn.addEventListener("click", async () => {{
      const phrase = btn.getAttribute("data-agent") || "";
      if (!phrase) return;
      try {{
        const res = await api("/agent/execute", "POST", {{ text: phrase }});
        if (res.action === "agent_executed") showToast(`⚡ ${{res.summary}}`);
        else if (res.action === "agent_confirm") {{
          confirmLabel.textContent = `⚠️ Xác nhận bấm ${{res.summary}}?`;
          confirmBar.classList.add("show");
        }}
      }} catch (_e) {{
        showToast("❌ Không gửi được lệnh");
      }}
    }});
  }});

  $("pcMicBtn").addEventListener("click", async () => {{
    try {{
      const res = await api("/trigger/toggle", "POST", {{}});
      showToast(res.state === "recording" ? "🎙 PC đang nghe..." : "⏳ Đang xử lý Mic PC");
    }} catch (_e) {{ showToast("❌ Lỗi Mic PC"); }}
  }});
  $("pcAgentBtn").addEventListener("click", async () => {{
    try {{
      const res = await api("/trigger/agent", "POST", {{}});
      showToast(res.state === "recording" ? "⚡ Agent PC đang nghe..." : "⏳ Đang xử lý lệnh");
    }} catch (_e) {{ showToast("❌ Lỗi Agent PC"); }}
  }});

  // Multi-touch Trackpad
  const pad = $("touchpad");
  const sensSlider = $("sensSlider");
  const sensVal = $("sensVal");
  sensSlider.value = String(mouseSens);
  sensVal.textContent = mouseSens.toFixed(1) + "x";
  sensSlider.addEventListener("input", () => {{
    mouseSens = Number(sensSlider.value || 1.5);
    sensVal.textContent = mouseSens.toFixed(1) + "x";
    try {{ localStorage.setItem(SENS_KEY, String(mouseSens)); }} catch (_e) {{}}
  }});

  let pendingDx = 0, pendingDy = 0, pendingWheel = 0, flushScheduled = false;
  function flushMouse() {{
    flushScheduled = false;
    const dx = Math.round(pendingDx);
    const dy = Math.round(pendingDy);
    const wheel = Math.round(pendingWheel);
    pendingDx -= dx; pendingDy -= dy; pendingWheel -= wheel;
    if (dx === 0 && dy === 0 && wheel === 0) return;
    api("/mouse", "POST", {{ dx, dy, wheel }}).catch(() => {{}});
  }}
  function queueMouse(dx, dy, wheel = 0) {{
    pendingDx += dx; pendingDy += dy; pendingWheel += wheel;
    if (!flushScheduled) {{
      flushScheduled = true;
      setTimeout(flushMouse, 18);
    }}
  }}
  function sendMouseAction(action) {{
    api("/mouse", "POST", {{ action }}).catch(() => {{}});
  }}

  let touchStartTime = 0, maxTouches = 0, totalMoved = 0;
  let lastX = 0, lastY = 0, lastTwoY = 0;
  pad.addEventListener("touchstart", (e) => {{
    e.preventDefault();
    touchStartTime = Date.now();
    maxTouches = Math.max(maxTouches, e.touches.length);
    totalMoved = 0;
    if (e.touches.length === 1) {{
      lastX = e.touches[0].clientX; lastY = e.touches[0].clientY;
    }} else if (e.touches.length >= 2) {{
      lastTwoY = (e.touches[0].clientY + e.touches[1].clientY) / 2;
    }}
  }}, {{ passive: false }});

  pad.addEventListener("touchmove", (e) => {{
    e.preventDefault();
    maxTouches = Math.max(maxTouches, e.touches.length);
    if (e.touches.length === 1) {{
      const dx = (e.touches[0].clientX - lastX) * mouseSens;
      const dy = (e.touches[0].clientY - lastY) * mouseSens;
      lastX = e.touches[0].clientX; lastY = e.touches[0].clientY;
      totalMoved += Math.abs(dx) + Math.abs(dy);
      queueMouse(dx, dy, 0);
    }} else if (e.touches.length >= 2) {{
      const curY = (e.touches[0].clientY + e.touches[1].clientY) / 2;
      const dy = curY - lastTwoY;
      lastTwoY = curY;
      totalMoved += Math.abs(dy);
      queueMouse(0, 0, Math.round(dy * 3.5));
    }}
  }}, {{ passive: false }});

  pad.addEventListener("touchend", (e) => {{
    e.preventDefault();
    if (e.touches.length === 0) {{
      const dt = Date.now() - touchStartTime;
      if (dt < 260 && totalMoved < 14) {{
        if (maxTouches >= 2) sendMouseAction("right_click");
        else sendMouseAction("left_click");
      }}
      maxTouches = 0;
    }}
  }}, {{ passive: false }});

  $("leftClickBtn").addEventListener("click", () => sendMouseAction("left_click"));
  $("rightClickBtn").addEventListener("click", () => sendMouseAction("right_click"));
  $("dblClickBtn").addEventListener("click", () => sendMouseAction("double_click"));
  $("scrollUpBtn").addEventListener("click", () => api("/mouse", "POST", {{ wheel: 240 }}).catch(() => {{}}));
  $("scrollDownBtn").addEventListener("click", () => api("/mouse", "POST", {{ wheel: -240 }}).catch(() => {{}}));
  $("dragLockBtn").addEventListener("click", () => {{
    dragLocked = !dragLocked;
    sendMouseAction(dragLocked ? "left_down" : "left_up");
    $("dragLockBtn").className = dragLocked ? "btn btn-agent" : "btn";
    $("dragLockBtn").textContent = dragLocked ? "Đang giữ..." : "Kéo giữ";
  }});

  // Bottom tabs
  document.querySelectorAll("nav button[data-tab]").forEach((btn) => {{
    btn.addEventListener("click", () => {{
      const name = btn.getAttribute("data-tab");
      document.querySelectorAll("nav button").forEach((b) => b.classList.toggle("active", b === btn));
      document.querySelectorAll(".tab-panel").forEach((p) => p.classList.toggle("active", p.id === `tab-${{name}}`));
      if (name === "keys" && token) loadGlossary();
    }});
  }});

  // Auth modal
  $("saveTokenBtn").addEventListener("click", () => {{
    const entered = (tokenInput.value || "").trim();
    if (!entered) return;
    token = entered;
    try {{ localStorage.setItem(TOKEN_KEY, token); }} catch (_e) {{}}
    checkHealthAndRegister();
  }});
  $("reauthBtn").addEventListener("click", () => {{
    tokenInput.value = token;
    authModal.classList.add("show");
  }});

  // iOS Safari Add-to-Home-Screen hint banner
  const isIos = /iPad|iPhone|iPod/.test(navigator.userAgent) || (navigator.platform === "MacIntel" && navigator.maxTouchPoints > 1);
  if (isIos && !isStandalone()) {{
    $("a2hsBanner").style.display = "flex";
  }}
  $("dismissA2hs").addEventListener("click", () => {{ $("a2hsBanner").style.display = "none"; }});

  if ("serviceWorker" in navigator) {{
    navigator.serviceWorker.register("/iphone/sw.js").catch(() => {{}});
  }}

  bootstrapToken();
  if (token) {{
    checkHealthAndRegister();
    setInterval(() => {{
      if (!document.hidden && token) {{
        api("/health", "GET").then((h) => {{
          if (h && h.ok) connDot.className = "dot ok";
        }}).catch(() => {{ connDot.className = "dot err"; }});
      }}
    }}, 15000);
  }} else {{
    authModal.classList.add("show");
  }}
}})();
</script>
</body>
</html>
"""
    return page.encode("utf-8")
