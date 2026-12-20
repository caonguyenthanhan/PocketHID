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

# Unified Lucide-style inline SVG icon set (1.8px stroke, currentColor, zero xmlns to stay offline/regex-clean)
_SVG_PATHS: dict[str, str] = {
    "mic": '<path d="M12 2a3 3 0 0 0-3 3v7a3 3 0 0 0 6 0V5a3 3 0 0 0-3-3Z"/><path d="M19 10v2a7 7 0 0 1-14 0v-2"/><line x1="12" x2="12" y1="19" y2="22"/>',
    "zap": '<path d="M4 14a1 1 0 0 1-.78-1.63l9.9-10.2a.5.5 0 0 1 .86.46l-1.92 6.02A1 1 0 0 0 13 10h7a1 1 0 0 1 .78 1.63l-9.9 10.2a.5.5 0 0 1-.86-.46l1.92-6.02A1 1 0 0 0 11 14z"/>',
    "send": '<path d="M14.536 21.686a.5.5 0 0 0 .937-.024l6.5-19a.496.496 0 0 0-.635-.635l-19 6.5a.5.5 0 0 0-.024.937l7.93 3.18a2 2 0 0 1 1.112 1.11z"/><path d="m21.854 2.147-10.94 10.939"/>',
    "x": '<path d="M18 6 6 18"/><path d="m6 6 12 12"/>',
    "check": '<path d="M20 6 9 17l-5-5"/>',
    "check-circle": '<circle cx="12" cy="12" r="10"/><path d="m9 12 2 2 4-4"/>',
    "clock": '<circle cx="12" cy="12" r="10"/><polyline points="12 6 12 12 16 14"/>',
    "wifi-off": '<path d="M12 20h.01"/><path d="M8.5 16.429a5 5 0 0 1 7 0"/><path d="M5 12.859a10 10 0 0 1 5.17-2.69"/><path d="M19 12.859a10 10 0 0 0-2.007-1.523"/><path d="M2 8.82a15 15 0 0 1 4.177-2.643"/><path d="M22 8.82a15 15 0 0 0-11.288-3.764"/><path d="m2 2 20 20"/>',
    "alert-triangle": '<path d="m21.73 18-8-14a2 2 0 0 0-3.48 0l-8 14A2 2 0 0 0 4 21h16a2 2 0 0 0 1.73-3"/><path d="M12 9v4"/><path d="M12 17h.01"/>',
    "enter": '<polyline points="9 10 4 15 9 20"/><path d="M20 4v7a4 4 0 0 1-4 4H4"/>',
    "wrap-text": '<line x1="3" x2="21" y1="6" y2="6"/><path d="M3 12h15a3 3 0 1 1 0 6h-4"/><polyline points="16 16 14 18 16 20"/><line x1="3" x2="10" y1="18" y2="18"/>',
    "space": '<path d="M22 17v1c0 .5-.5 1-1 1H3c-.5 0-1-.5-1-1v-1"/>',
    "delete": '<path d="M10 5a2 2 0 0 0-1.344.519l-6.328 5.74a1 1 0 0 0 0 1.481l6.328 5.741A2 2 0 0 0 10 19h10a2 2 0 0 0 2-2V7a2 2 0 0 0-2-2z"/><path d="m12 9 6 6"/><path d="m18 9-6 6"/>',
    "mouse": '<rect x="5" y="2" width="14" height="20" rx="7"/><path d="M12 6v4"/>',
    "keyboard": '<path d="M10 8h.01"/><path d="M12 12h.01"/><path d="M14 8h.01"/><path d="M16 12h.01"/><path d="M18 8h.01"/><path d="M6 8h.01"/><path d="M7 16h10"/><path d="M8 12h.01"/><rect width="20" height="16" x="2" y="4" rx="2"/>',
    "arrow-up": '<path d="m5 12 7-7 7 7"/><path d="M12 19V5"/>',
    "arrow-down": '<path d="M12 5v14"/><path d="m19 12-7 7-7-7"/>',
    "arrow-left": '<path d="m12 19-7-7 7-7"/><path d="M19 12H5"/>',
    "arrow-right": '<path d="M5 12h14"/><path d="m12 5 7 7-7 7"/>',
    "volume-2": '<path d="M11 4.702a.705.705 0 0 0-1.203-.498L6.413 7.587A1.4 1.4 0 0 1 5.416 8H3a1 1 0 0 0-1 1v6a1 1 0 0 0 1 1h2.416a1.4 1.4 0 0 1 .997.413l3.383 3.384A.705.705 0 0 0 11 19.298z"/><path d="M16 9a5 5 0 0 1 0 6"/><path d="M19.364 18.364a9 9 0 0 0 0-12.728"/>',
    "volume-1": '<path d="M11 4.702a.705.705 0 0 0-1.203-.498L6.413 7.587A1.4 1.4 0 0 1 5.416 8H3a1 1 0 0 0-1 1v6a1 1 0 0 0 1 1h2.416a1.4 1.4 0 0 1 .997.413l3.383 3.384A.705.705 0 0 0 11 19.298z"/><path d="M16 9a5 5 0 0 1 0 6"/>',
    "volume-x": '<path d="M11 4.702a.705.705 0 0 0-1.203-.498L6.413 7.587A1.4 1.4 0 0 1 5.416 8H3a1 1 0 0 0-1 1v6a1 1 0 0 0 1 1h2.416a1.4 1.4 0 0 1 .997.413l3.383 3.384A.705.705 0 0 0 11 19.298z"/><line x1="22" x2="16" y1="9" y2="15"/><line x1="16" x2="22" y1="9" y2="15"/>',
    "book-open": '<path d="M12 7v14"/><path d="M3 18a1 1 0 0 1-1-1V4a1 1 0 0 1 1-1h5a4 4 0 0 1 4 4 4 4 0 0 1 4-4h5a1 1 0 0 1 1 1v13a1 1 0 0 1-1 1h-6a3 3 0 0 0-3 3 3 3 0 0 0-3-3z"/>',
    "save": '<path d="M15.2 3a2 2 0 0 1 1.4.6l3.8 3.8a2 2 0 0 1 .6 1.4V19a2 2 0 0 1-2 2H5a2 2 0 0 1-2-2V5a2 2 0 0 1 2-2z"/><path d="M17 21v-7a1 1 0 0 0-1-1H8a1 1 0 0 0-1 1v7"/><path d="M7 3v4a1 1 0 0 0 1 1h7"/>',
    "key-round": '<path d="M2.586 17.414A2 2 0 0 0 2 18.828V21a1 1 0 0 0 1 1h3a1 1 0 0 0 1-1v-1a1 1 0 0 1 1-1h1a1 1 0 0 0 1-1v-1a1 1 0 0 1 1-1h.172a2 2 0 0 0 1.414-.586l.814-.814a6.5 6.5 0 1 0-4-4z"/><circle cx="16.5" cy="7.5" r=".5" fill="currentColor"/>',
    "share": '<path d="M4 12v8a2 2 0 0 0 2 2h12a2 2 0 0 0 2-2v-8"/><polyline points="16 6 12 2 8 6"/><line x1="12" x2="12" y1="2" y2="15"/>',
}


def _svg(name: str, cls: str = "ico") -> str:
    """Return a crisp 1.8px-stroke Lucide-style inline SVG icon."""
    body = _SVG_PATHS[name]
    return (
        f'<svg class="{cls}" viewBox="0 0 24 24" fill="none" stroke="currentColor" '
        f'stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round" '
        f'aria-hidden="true">{body}</svg>'
    )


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
    img = Image.new("RGBA", (px, px), (11, 17, 32, 255))
    draw = ImageDraw.Draw(img)

    # Subtle cyan outer ring on dark slate
    pad = max(6, px // 18)
    draw.rounded_rectangle(
        (pad, pad, px - pad, px - pad),
        radius=px // 5,
        fill=(19, 28, 46, 255),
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
        "background_color": "#0B1120",
        "theme_color": "#0B1120",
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

    ico_mic = _svg("mic")
    ico_mic_sm = _svg("mic", "ico-sm")
    ico_mic_cyan = _svg("mic", "ico-sm ico-cyan")
    ico_zap = _svg("zap")
    ico_zap_sm = _svg("zap", "ico-sm")
    ico_zap_amber = _svg("zap", "ico-sm ico-amber")
    ico_send = _svg("send", "ico-sm")
    ico_x_sm = _svg("x", "ico-sm")
    ico_check_sm = _svg("check", "ico-sm")
    ico_wait_xs = _svg("clock", "ico-xs")
    ico_ok_xs = _svg("check-circle", "ico-xs")
    ico_err_xs = _svg("wifi-off", "ico-xs")
    ico_warn_sm = _svg("alert-triangle", "ico-sm")
    ico_enter_sm = _svg("enter", "ico-sm")
    ico_wrap_sm = _svg("wrap-text", "ico-sm")
    ico_space_sm = _svg("space", "ico-sm")
    ico_delete_sm = _svg("delete", "ico-sm")
    ico_mouse = _svg("mouse")
    ico_mouse_lg = _svg("mouse", "ico-lg")
    ico_keyboard = _svg("keyboard")
    ico_up_sm = _svg("arrow-up", "ico-sm")
    ico_down_sm = _svg("arrow-down", "ico-sm")
    ico_left_sm = _svg("arrow-left", "ico-sm")
    ico_right_sm = _svg("arrow-right", "ico-sm")
    ico_vol2_sm = _svg("volume-2", "ico-sm")
    ico_vol1_sm = _svg("volume-1", "ico-sm")
    ico_volx_sm = _svg("volume-x", "ico-sm")
    ico_book_sm = _svg("book-open", "ico-sm")
    ico_save_sm = _svg("save", "ico-sm")
    ico_key_sm = _svg("key-round", "ico-sm")
    ico_share_sm = _svg("share", "ico-sm")

    page = f"""<!DOCTYPE html>
<html lang="vi">
<head>
<meta charset="utf-8" />
<meta name="viewport" content="width=device-width, initial-scale=1, maximum-scale=1, user-scalable=no, viewport-fit=cover" />
<meta name="apple-mobile-web-app-capable" content="yes" />
<meta name="apple-mobile-web-app-status-bar-style" content="black-translucent" />
<meta name="apple-mobile-web-app-title" content="PocketHID" />
<meta name="theme-color" content="#0B1120" />
<link rel="manifest" href="/iphone/manifest.webmanifest" />
<link rel="apple-touch-icon" sizes="192x192" href="/iphone/icon-192.png" />
<title>PocketHID — {safe_pc}</title>
<style>
:root {{
  --bg: #0B1120;
  --surface: #111827;
  --card: #131C2E;
  --elevated: #1E293B;
  --border: #334155;
  --border-subtle: #1E293B;
  --fg: #F1F5F9;
  --fg-secondary: #CBD5E1;
  --muted: #94A3B8;
  /* Single primary accent: cyan (#042F2E on #06B6D4 = 5.96:1; #22D3EE on #111827 = 9.82:1) */
  --cyan: #06B6D4;
  --cyan-border: #22D3EE;
  --cyan-text: #22D3EE;
  --cyan-on: #042F2E;
  --cyan-soft: #112A3A;
  /* Semantic status colors only (each verified >= 4.5:1) */
  --emerald-bg: #0B2A24;
  --emerald-border: #059669;
  --emerald-fg: #6EE7B7;
  --emerald-btn: #047857;
  --emerald-btn-border: #10B981;
  --amber-bg: #2B210B;
  --amber-border: #D97706;
  --amber-fg: #FCD34D;
  --amber-icon: #FBBF24;
  --red-bg: #2C1217;
  --red-border: #B91C1C;
  --red-fg: #FCA5A5;
  --font-sans: -apple-system, BlinkMacSystemFont, "SF Pro Text", "Segoe UI", Roboto, sans-serif;
  --font-mono: ui-monospace, SFMono-Regular, Menlo, Consolas, monospace;
}}
* {{ box-sizing: border-box; -webkit-tap-highlight-color: transparent; }}
html, body {{
  margin: 0; padding: 0; width: 100%; height: 100%;
  background: var(--bg); color: var(--fg);
  font-family: var(--font-sans);
  overflow: hidden;
}}
button, input, textarea, select {{ font-family: var(--font-sans); }}
button:focus-visible, input:focus-visible, textarea:focus-visible, select:focus-visible {{
  outline: 2px solid var(--cyan-text);
  outline-offset: 2px;
}}
.font-mono {{ font-family: var(--font-mono); }}
.tabular {{ font-variant-numeric: tabular-nums; }}
.ico {{ width: 18px; height: 18px; flex-shrink: 0; display: block; }}
.ico-sm {{ width: 15px; height: 15px; flex-shrink: 0; display: block; }}
.ico-xs {{ width: 13px; height: 13px; flex-shrink: 0; display: block; }}
.ico-lg {{ width: 28px; height: 28px; flex-shrink: 0; display: block; color: var(--muted); }}
.ico-cyan {{ color: var(--cyan-text); }}
.ico-amber {{ color: var(--amber-icon); }}

body {{
  display: flex; flex-direction: column;
  padding-top: env(safe-area-inset-top);
  padding-bottom: env(safe-area-inset-bottom);
  padding-left: env(safe-area-inset-left);
  padding-right: env(safe-area-inset-right);
}}
.topbar {{
  display: flex; align-items: center; justify-content: space-between; gap: 10px;
  padding: 10px 14px; background: var(--surface); border-bottom: 1px solid var(--border-subtle);
  flex-shrink: 0;
}}
.brand-wrap {{ display: flex; flex-direction: column; gap: 1px; min-width: 0; }}
.brand-name {{ font-weight: 700; font-size: 16px; letter-spacing: -0.01em; color: var(--fg); line-height: 1.2; }}
.brand-meta {{
  font-size: 11px; color: var(--muted); line-height: 1.2;
  white-space: nowrap; overflow: hidden; text-overflow: ellipsis;
}}
.status-badge {{
  display: inline-flex; align-items: center; gap: 5px; flex-shrink: 0;
  padding: 5px 10px; border-radius: 999px; font-size: 12px; font-weight: 600;
  border: 1px solid transparent; white-space: nowrap; line-height: 1;
}}
.status-badge .badge-ico {{ display: none; align-items: center; }}
.status-badge.waiting {{ background: var(--amber-bg); border-color: var(--amber-border); color: var(--amber-fg); }}
.status-badge.waiting .ico-wait {{ display: inline-flex; }}
.status-badge.connected {{ background: var(--emerald-bg); border-color: var(--emerald-border); color: var(--emerald-fg); }}
.status-badge.connected .ico-ok {{ display: inline-flex; }}
.status-badge.disconnected {{ background: var(--red-bg); border-color: var(--red-border); color: var(--red-fg); }}
.status-badge.disconnected .ico-err {{ display: inline-flex; }}

.a2hs-banner {{
  display: none; align-items: center; justify-content: space-between; gap: 8px;
  padding: 8px 12px; background: #0C324B; color: #E0F2FE; font-size: 12px; line-height: 1.4;
  border-bottom: 1px solid #0284C7; flex-shrink: 0;
}}
.a2hs-lead {{ display: inline-flex; align-items: center; gap: 8px; min-width: 0; }}
.a2hs-banner button {{
  background: transparent; border: none; color: #E0F2FE; min-width: 36px; min-height: 36px;
  border-radius: 8px; display: inline-flex; align-items: center; justify-content: center; cursor: pointer; flex-shrink: 0;
}}

.toast {{
  position: fixed; top: calc(env(safe-area-inset-top) + 60px); left: 50%; transform: translateX(-50%);
  background: var(--elevated); color: var(--fg); border: 1px solid var(--cyan-border);
  padding: 8px 14px; border-radius: 999px; font-size: 13px; font-weight: 600;
  z-index: 60; opacity: 0; pointer-events: none; transition: opacity 0.18s ease;
  max-width: 90vw; white-space: nowrap; overflow: hidden; text-overflow: ellipsis;
  box-shadow: 0 8px 24px rgba(0, 0, 0, 0.45);
}}
.toast.show {{ opacity: 1; }}

main {{
  flex: 1; overflow-y: auto; -webkit-overflow-scrolling: touch;
  padding: 14px 12px 16px; display: flex; flex-direction: column; gap: 14px;
}}
.tab-panel {{ display: none; flex-direction: column; gap: 14px; flex: 1; }}
.tab-panel.active {{ display: flex; }}

.seg {{
  display: grid; grid-template-columns: 1fr 1fr; gap: 4px;
  background: var(--surface); padding: 4px; border-radius: 12px; border: 1px solid var(--border);
}}
.seg button {{
  height: 44px; border: 1px solid transparent; border-radius: 9px; font-size: 14px; font-weight: 600;
  background: transparent; color: var(--muted); cursor: pointer;
  display: inline-flex; align-items: center; justify-content: center; gap: 6px;
  transition: background 0.14s ease, color 0.14s ease;
}}
.seg button.active {{
  background: var(--cyan); border-color: var(--cyan-border); color: var(--cyan-on); font-weight: 700;
}}

.voice-card {{
  background: var(--card); border: 1px solid var(--border); border-radius: 14px; padding: 12px;
  display: flex; flex-direction: column; gap: 10px;
}}
.voice-card.agent-mode {{ border-color: var(--cyan-text); }}
.voice-header {{
  display: flex; align-items: center; justify-content: space-between; gap: 8px;
  font-size: 12px; font-weight: 600; color: var(--fg-secondary);
}}
.pause-select {{
  background: var(--elevated); color: var(--fg); border: 1px solid var(--border);
  border-radius: 8px; min-height: 36px; padding: 4px 10px; font-size: 12px; font-weight: 600;
  flex-shrink: 0;
}}
#voiceInput {{
  width: 100%; min-height: 104px; max-height: 180px; resize: none;
  background: var(--bg); color: var(--fg); border: 1px solid var(--border);
  border-radius: 10px; padding: 12px; font-family: var(--font-sans); font-size: 16px; line-height: 1.45;
  outline: none;
}}
#voiceInput::placeholder {{
  font-family: var(--font-sans); color: var(--muted); opacity: 1;
}}
#voiceInput:focus {{ border-color: var(--cyan-border); box-shadow: 0 0 0 2px rgba(6, 182, 212, 0.2); }}

.voice-actions {{ display: grid; grid-template-columns: 1fr auto; gap: 8px; }}
.btn {{
  min-height: 44px; border: 1px solid var(--border); border-radius: 10px;
  background: var(--elevated); color: var(--fg); font-size: 13px; font-weight: 600;
  padding: 0 12px; cursor: pointer; display: inline-flex; align-items: center; justify-content: center; gap: 6px;
  user-select: none; -webkit-user-select: none;
  transition: transform 0.08s ease, background 0.14s ease, border-color 0.14s ease;
}}
.btn:active {{ transform: scale(0.98); background: #263449; }}
.btn-primary {{ background: var(--cyan); border-color: var(--cyan-border); color: var(--cyan-on); font-weight: 700; }}
.btn-primary:active {{ background: #22D3EE; }}
.btn:disabled {{ opacity: 0.45; cursor: not-allowed; pointer-events: none; }}
.btn-danger {{ background: var(--red-bg); border-color: var(--red-border); color: var(--red-fg); }}
.btn-danger:active {{ background: #3B1820; }}
.btn-confirm {{ background: var(--emerald-btn); border-color: var(--emerald-btn-border); color: #FFFFFF; font-weight: 700; }}
.btn-confirm:active {{ background: #059669; }}
#sendNowBtn .ico-zap-wrap {{ display: none; }}
#sendNowBtn.is-agent .ico-send-wrap {{ display: none; }}
#sendNowBtn.is-agent .ico-zap-wrap {{ display: inline-flex; }}
.ico-send-wrap, .ico-zap-wrap {{ display: inline-flex; align-items: center; }}

.confirm-bar {{
  display: none; align-items: center; justify-content: space-between; gap: 8px;
  background: var(--amber-bg); border: 1px solid var(--amber-border); border-radius: 12px; padding: 10px 12px;
}}
.confirm-bar.show {{ display: flex; }}
.confirm-label-wrap {{ display: inline-flex; align-items: center; gap: 7px; font-size: 13px; font-weight: 600; color: var(--amber-fg); min-width: 0; }}
.confirm-actions {{ display: flex; gap: 6px; flex-shrink: 0; }}
.confirm-actions .btn {{ min-height: 40px; padding: 0 12px; }}

.section-group {{ display: flex; flex-direction: column; gap: 8px; }}
.section-label {{
  font-size: 11px; font-weight: 700; color: var(--muted);
  text-transform: uppercase; letter-spacing: 0.06em; padding: 0 2px;
}}
.quick-grid {{ display: grid; grid-template-columns: repeat(4, minmax(0, 1fr)); gap: 8px; }}
.quick-grid-actions {{ display: grid; grid-template-columns: 0.92fr 1.32fr 0.86fr 0.96fr; gap: 8px; }}
.quick-grid-3 {{ display: grid; grid-template-columns: repeat(3, minmax(0, 1fr)); gap: 8px; }}
.quick-grid .btn, .quick-grid-actions .btn, .quick-grid-3 .btn {{ min-height: 46px; font-size: 12px; padding: 0 5px; gap: 4px; white-space: nowrap; }}
.quick-grid .btn .ico-sm, .quick-grid-actions .btn .ico-sm {{ width: 13px; height: 13px; }}
.quick-grid .btn.font-mono, .quick-grid-3 .btn.font-mono {{ font-size: 12px; font-weight: 600; }}

/* Touchpad tab */
.pad-wrap {{ display: flex; flex-direction: column; gap: 10px; flex: 1; min-height: 0; }}
#touchpad {{
  flex: 1; min-height: 280px;
  background: radial-gradient(circle at center, #162033 0%, var(--surface) 100%);
  border: 1px solid var(--border); border-radius: 14px; touch-action: none;
  display: flex; flex-direction: column; align-items: center; justify-content: center; gap: 6px;
  color: var(--muted); font-size: 13px; text-align: center; padding: 16px;
  user-select: none; -webkit-user-select: none;
}}
#touchpad strong {{ color: var(--fg-secondary); font-weight: 600; }}
.mouse-row {{ display: grid; grid-template-columns: 1fr auto 1fr; gap: 8px; }}
.sens-row {{ display: flex; align-items: center; gap: 10px; font-size: 12px; color: var(--fg-secondary); padding: 0 2px; }}
.sens-row input {{ flex: 1; accent-color: var(--cyan); min-height: 32px; }}

/* D-Pad, shortcuts & glossary tab */
.dpad {{ display: grid; grid-template-columns: repeat(3, 1fr); gap: 8px; max-width: 280px; margin: 0 auto; width: 100%; }}
.sym-grid {{ display: grid; grid-template-columns: repeat(7, 1fr); gap: 6px; }}
.sym-grid .btn {{ min-height: 44px; font-size: 15px; font-family: var(--font-mono); padding: 0; }}
.glossary-card {{
  background: var(--card); border: 1px solid var(--border); border-radius: 14px;
  padding: 12px; display: flex; flex-direction: column; gap: 9px;
}}
.glossary-title {{ display: flex; align-items: center; justify-content: space-between; gap: 8px; font-size: 13px; font-weight: 700; color: var(--fg); }}
.glossary-title-lead {{ display: inline-flex; align-items: center; gap: 7px; }}
.glossary-meta {{ font-size: 11px; color: var(--muted); font-weight: 500; }}
.glossary-check {{
  display: flex; align-items: center; gap: 8px; min-height: 28px;
  font-size: 13px; color: var(--fg-secondary); cursor: pointer;
}}
.glossary-check input {{ width: 17px; height: 17px; accent-color: var(--cyan); flex-shrink: 0; }}
.glossary-field-label {{ font-size: 12px; color: var(--fg-secondary); font-weight: 600; }}
.glossary-textarea {{
  width: 100%; resize: vertical; background: var(--bg); color: var(--fg);
  border: 1px solid var(--border); border-radius: 10px; padding: 9px 11px;
  font-size: 14px; line-height: 1.4; font-family: var(--font-sans); outline: none;
}}
.glossary-textarea::placeholder {{ font-family: var(--font-sans); color: var(--muted); opacity: 1; }}
.glossary-textarea:focus {{ border-color: var(--cyan-border); box-shadow: 0 0 0 2px rgba(6, 182, 212, 0.2); }}
.glossary-mono {{ font-family: var(--font-mono); font-size: 13px; }}
.glossary-mono::placeholder {{ font-family: var(--font-mono); }}

/* Bottom navigation */
nav {{
  display: grid; grid-template-columns: repeat(3, 1fr); gap: 6px;
  background: var(--surface); border-top: 1px solid var(--border-subtle); padding: 6px 10px;
  flex-shrink: 0;
}}
nav button {{
  background: transparent; border: 1px solid transparent; color: var(--muted); border-radius: 10px;
  min-height: 48px; padding: 6px 4px; font-size: 11px; font-weight: 600;
  display: flex; flex-direction: column; align-items: center; justify-content: center; gap: 3px; cursor: pointer;
}}
nav button.active {{
  background: var(--cyan-soft); border-color: rgba(34, 211, 238, 0.28); color: var(--cyan-text);
}}

/* Auth Gate modal */
#authModal {{
  position: fixed; inset: 0; background: rgba(11, 17, 32, 0.94); z-index: 80;
  display: none; align-items: center; justify-content: center; padding: 20px;
}}
#authModal.show {{ display: flex; }}
.auth-card {{
  width: 100%; max-width: 360px; background: var(--card); border: 1px solid var(--border);
  border-radius: 14px; padding: 18px; display: flex; flex-direction: column; gap: 12px;
}}
.auth-title {{ display: inline-flex; align-items: center; gap: 8px; margin: 0; font-size: 17px; color: var(--fg); }}
.auth-card p {{ margin: 0; font-size: 13px; color: var(--fg-secondary); line-height: 1.5; }}
.auth-card input {{
  width: 100%; height: 44px; border-radius: 10px; border: 1px solid var(--border);
  background: var(--bg); color: var(--fg); padding: 0 12px;
  font-family: var(--font-mono); font-size: 14px;
}}
.auth-card input::placeholder {{ font-family: var(--font-sans); color: var(--muted); opacity: 1; }}
</style>
</head>
<body>
  <header class="topbar">
    <div class="brand-wrap">
      <span class="brand-name">PocketHID</span>
      <span id="deviceMeta" class="brand-meta font-mono tabular" data-pc="{safe_pc}" data-version="{safe_ver}">{safe_pc} · v{safe_ver}</span>
    </div>
    <div id="connBadge" class="status-badge waiting" role="status" aria-live="polite">
      <span class="badge-ico ico-wait">{ico_wait_xs}</span>
      <span class="badge-ico ico-ok">{ico_ok_xs}</span>
      <span class="badge-ico ico-err">{ico_err_xs}</span>
      <span id="connLabel">Chờ kết nối</span>
    </div>
  </header>

  <div id="a2hsBanner" class="a2hs-banner">
    <span class="a2hs-lead">{ico_share_sm}<span><b>Cài như ứng dụng iPhone:</b> bấm <b>Chia sẻ</b> trên Safari, chọn <b>Thêm vào MH chính</b>.</span></span>
    <button id="dismissA2hs" aria-label="Đóng">{ico_x_sm}</button>
  </div>

  <div id="toast" class="toast" role="status" aria-live="polite"></div>

  <main>
    <!-- TAB 1: VOICE + AGENT -->
    <section id="tab-voice" class="tab-panel active">
      <div class="seg" role="tablist" aria-label="Chế độ nhập">
        <button id="modeDictBtn" class="active" role="tab" aria-selected="true">{ico_mic_sm}<span>Gõ văn bản</span></button>
        <button id="modeAgentBtn" role="tab" aria-selected="false">{ico_zap_sm}<span>Lệnh Agent</span></button>
      </div>

      <div id="confirmBar" class="confirm-bar" role="alertdialog" aria-live="assertive">
        <span class="confirm-label-wrap">{ico_warn_sm}<span id="confirmLabel">Xác nhận lệnh?</span></span>
        <div class="confirm-actions">
          <button id="confirmYesBtn" class="btn btn-confirm">{ico_check_sm}<span>Chạy</span></button>
          <button id="confirmNoBtn" class="btn btn-danger" aria-label="Từ chối">{ico_x_sm}</button>
        </div>
      </div>

      <div id="voiceCard" class="voice-card">
        <div class="voice-header">
          <label id="voiceHint" for="voiceInput">Nhập giọng nói hoặc văn bản</label>
          <select id="pauseSelect" class="pause-select" aria-label="Chế độ gửi">
            <option value="1500">Tự gửi 1.5s</option>
            <option value="3000">Tự gửi 3.0s</option>
            <option value="5000">Tự gửi 5.0s</option>
            <option value="0" selected>Gửi thủ công</option>
          </select>
        </div>
        <textarea id="voiceInput" autocomplete="off" autocorrect="on" spellcheck="true"
          placeholder="Nói hoặc nhập nội dung, sau đó bấm Gửi đến máy tính."></textarea>
        <div class="voice-actions">
          <button id="sendNowBtn" class="btn btn-primary">
            <span class="ico-send-wrap">{ico_send}</span>
            <span class="ico-zap-wrap">{ico_zap_sm}</span>
            <span id="sendNowLabel">Gửi đến máy tính</span>
          </button>
          <button id="clearBtn" class="btn btn-danger">{ico_x_sm}<span>Hủy</span></button>
        </div>
      </div>

      <div class="section-group">
        <div class="section-label">Thao tác nhanh một tay</div>
        <div class="quick-grid">
          <button class="btn font-mono" data-agent="mở windows v">Win+V</button>
          <button class="btn font-mono" data-agent="sao chép">Ctrl+C</button>
          <button class="btn font-mono" data-agent="dán">Ctrl+V</button>
          <button class="btn font-mono" data-agent="hoàn tác">Ctrl+Z</button>
        </div>
        <div class="quick-grid-actions">
          <button class="btn" data-agent="xuống hàng">{ico_enter_sm}<span>Enter</span></button>
          <button class="btn" data-agent="xuống hàng không gửi">{ico_wrap_sm}<span>Xuống dòng</span></button>
          <button class="btn" data-agent="khoảng cách">{ico_space_sm}<span>Cách</span></button>
          <button class="btn" data-agent="xóa từ">{ico_delete_sm}<span>Xóa từ</span></button>
        </div>
      </div>

      <div class="section-group">
        <div class="section-label">Điều khiển Mic trên PC từ xa</div>
        <div class="quick-grid-3">
          <button id="pcMicBtn" class="btn">{ico_mic_cyan}<span>Mic PC</span></button>
          <button id="pcAgentBtn" class="btn">{ico_zap_amber}<span>Lệnh PC</span></button>
          <button class="btn font-mono" data-agent="chuyển cửa sổ">Alt+Tab</button>
        </div>
      </div>
    </section>

    <!-- TAB 2: MULTI-TOUCH TRACKPAD -->
    <section id="tab-mouse" class="tab-panel">
      <div class="pad-wrap">
        <div id="touchpad">
          {ico_mouse_lg}
          <div><strong>1 ngón:</strong> Di chuột / Chạm để click trái</div>
          <div><strong>2 ngón:</strong> Vuốt dọc để cuộn / Chạm để click phải</div>
        </div>
        <div class="sens-row">
          <label for="sensSlider">Tốc độ chuột</label>
          <input id="sensSlider" type="range" min="0.8" max="2.8" step="0.1" value="1.5" />
          <span id="sensVal" class="font-mono tabular">1.5x</span>
        </div>
        <div class="mouse-row">
          <button id="leftClickBtn" class="btn btn-primary">Chuột trái</button>
          <button id="dragLockBtn" class="btn">Kéo giữ</button>
          <button id="rightClickBtn" class="btn">Chuột phải</button>
        </div>
        <div class="quick-grid-3">
          <button id="scrollUpBtn" class="btn">{ico_up_sm}<span>Cuộn lên</span></button>
          <button id="dblClickBtn" class="btn">Click đúp</button>
          <button id="scrollDownBtn" class="btn">{ico_down_sm}<span>Cuộn xuống</span></button>
        </div>
      </div>
    </section>

    <!-- TAB 3: KEYBOARD-ONLY GAPS & SYSTEM -->
    <section id="tab-keys" class="tab-panel">
      <div class="section-group">
        <div class="section-label">Điều hướng chính xác</div>
        <div class="dpad">
          <button class="btn font-mono" data-agent="đầu dòng">Home</button>
          <button class="btn" data-agent="lên" aria-label="Lên">{ico_up_sm}</button>
          <button class="btn font-mono" data-agent="lên trang">PgUp</button>
          <button class="btn" data-agent="trái" aria-label="Trái">{ico_left_sm}</button>
          <button class="btn" data-agent="xuống hàng" aria-label="Enter">{ico_enter_sm}</button>
          <button class="btn" data-agent="phải" aria-label="Phải">{ico_right_sm}</button>
          <button class="btn font-mono" data-agent="cuối dòng">End</button>
          <button class="btn" data-agent="xuống" aria-label="Xuống">{ico_down_sm}</button>
          <button class="btn font-mono" data-agent="xuống trang">PgDn</button>
        </div>
      </div>

      <div class="section-group">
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
      </div>

      <div class="section-group">
        <div class="section-label">Phím tắt hay dùng</div>
        <div class="quick-grid">
          <button class="btn font-mono" data-agent="thụt lề">Tab</button>
          <button class="btn font-mono" data-agent="lùi lề">Shift+Tab</button>
          <button class="btn font-mono" data-agent="thoát">Esc</button>
          <button class="btn font-mono" data-agent="đổi bộ gõ">VI/EN</button>
          <button class="btn font-mono" data-agent="chọn tất cả">Ctrl+A</button>
          <button class="btn font-mono" data-agent="lưu">Ctrl+S</button>
          <button class="btn" data-agent="chụp màn hình">Chụp MH</button>
          <button class="btn" data-agent="về màn hình chính">Desktop</button>
          <button class="btn" data-agent="tăng âm lượng">{ico_vol2_sm}<span>+</span></button>
          <button class="btn" data-agent="giảm âm lượng">{ico_vol1_sm}<span>-</span></button>
          <button class="btn" data-agent="tắt tiếng">{ico_volx_sm}<span>Mute</span></button>
          <button class="btn" data-agent="xóa nguyên dòng">Xóa dòng</button>
        </div>
      </div>

      <div class="glossary-card">
        <div class="glossary-title">
          <span class="glossary-title-lead">{ico_book_sm}<span>Từ điển &amp; Ngữ cảnh PC</span></span>
          <span id="glossaryMeta" class="glossary-meta font-mono tabular"></span>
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
        <label class="glossary-field-label" for="glossaryAliases">Từ nghe nhầm sang từ đúng (mỗi dòng 1 cặp)</label>
        <textarea id="glossaryAliases" class="glossary-textarea glossary-mono" rows="3" placeholder="nghe nhầm = từ đúng"></textarea>
        <button id="saveGlossaryBtn" class="btn btn-primary" style="width:100%;">{ico_save_sm}<span>Lưu &amp; Đồng bộ PC</span></button>
      </div>

      <div style="margin-top:auto;padding-top:4px;">
        <button id="reauthBtn" class="btn" style="width:100%;">{ico_key_sm}<span>Đổi Token / Ghép đôi lại</span></button>
      </div>
    </section>
  </main>

  <nav aria-label="Điều hướng chính">
    <button class="active" data-tab="voice" aria-current="page">{ico_mic}<span>Giọng nói</span></button>
    <button data-tab="mouse">{ico_mouse}<span>Chuột</span></button>
    <button data-tab="keys">{ico_keyboard}<span>Phím nhanh</span></button>
  </nav>

  <div id="authModal" role="dialog" aria-modal="true" aria-labelledby="authModalTitle">
    <div class="auth-card">
      <h2 id="authModalTitle" class="auth-title">{ico_key_sm}<span>Kết nối PocketHID PC</span></h2>
      <p>Mở <b>PocketHID Desktop</b>, vào <b>Mã QR &amp; Cài đặt</b> rồi chọn <b>iPhone (Safari)</b> để quét mã QR, hoặc dán Token 32 ký tự bên dưới.</p>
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
  let connState = "waiting";
  let isSending = false;
  let draftId = 0;
  let inFlightDraft = null; // {{ id: number, raw: string, text: string, mode: "dictation" | "agent", replaced: boolean }} | null
  let failedDraft = null; // {{ id: number, raw: string, text: string, mode: "dictation" | "agent" }} | null
  let pendingAutoSendAfterInFlight = false;
  let pendingConfirm = null; // {{ plan_id: string, source: string }} | null

  const $ = (id) => document.getElementById(id);
  const deviceMeta = $("deviceMeta");
  const pcName = deviceMeta.dataset.pc || "PocketHID PC";
  const defaultVer = deviceMeta.dataset.version || "2.3.0";
  const connBadge = $("connBadge");
  const connLabel = $("connLabel");
  const toastEl = $("toast");
  const voiceCard = $("voiceCard");
  const voiceInput = $("voiceInput");
  const voiceHint = $("voiceHint");
  const pauseSelect = $("pauseSelect");
  const modeDictBtn = $("modeDictBtn");
  const modeAgentBtn = $("modeAgentBtn");
  const sendNowBtn = $("sendNowBtn");
  const sendNowLabel = $("sendNowLabel");
  const clearBtn = $("clearBtn");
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

  function clearPauseTimer() {{
    if (pauseTimer !== null) {{
      clearTimeout(pauseTimer);
      pauseTimer = null;
    }}
  }}

  function schedulePauseTimer(delayMs) {{
    clearPauseTimer();
    if (delayMs > 0 && connState !== "disconnected" && !failedDraft && (voiceInput.value || "").trim()) {{
      pauseTimer = setTimeout(() => {{
        pauseTimer = null;
        if (isSending) {{
          pendingAutoSendAfterInFlight = true;
          return;
        }}
        commitCurrentInput();
      }}, delayMs);
    }}
  }}

  function syncSendButton() {{
    const defaultLabel = mode === "agent" ? "Chạy lệnh" : "Gửi đến máy tính";
    const retryLabel = failedDraft
      ? (failedDraft.mode === "agent" ? "Thử lại lệnh" : "Thử lại gửi văn bản")
      : defaultLabel;
    if (isSending) {{
      sendNowBtn.disabled = true;
      clearBtn.disabled = true;
      sendNowLabel.textContent = "Đang gửi...";
    }} else if (connState === "disconnected") {{
      sendNowBtn.disabled = true;
      clearBtn.disabled = false;
      sendNowLabel.textContent = failedDraft ? "Thử lại khi có mạng" : defaultLabel;
    }} else if (failedDraft) {{
      sendNowBtn.disabled = false;
      clearBtn.disabled = false;
      sendNowLabel.textContent = retryLabel;
    }} else {{
      sendNowBtn.disabled = false;
      clearBtn.disabled = false;
      sendNowLabel.textContent = defaultLabel;
    }}
  }}

  function setConnState(state) {{
    connState = state;
    if (state === "connected") {{
      connBadge.className = "status-badge connected";
      connLabel.textContent = "Đã kết nối";
    }} else if (state === "disconnected") {{
      connBadge.className = "status-badge disconnected";
      connLabel.textContent = "Mất kết nối";
    }} else {{
      connBadge.className = "status-badge waiting";
      connLabel.textContent = "Chờ kết nối";
    }}
    syncSendButton();
  }}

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
      // In regular Safari, keep #token in hash so "Add to Home Screen" preserves login.
      if (isStandalone()) {{
        try {{ history.replaceState(null, "", "/iphone"); }} catch (_e) {{}}
      }}
    }} else {{
      try {{ token = (localStorage.getItem(TOKEN_KEY) || "").trim(); }} catch (_e) {{ token = ""; }}
    }}
  }}

  async function api(path, method = "GET", body = null) {{
    if (!token) {{
      setConnState("waiting");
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
      setConnState("disconnected");
      authModal.classList.add("show");
      throw new Error("unauthorized");
    }}
    if (!res.ok) {{
      let errData = null;
      try {{ errData = await res.json(); }} catch (_e) {{}}
      const err = new Error((errData && (errData.message || errData.error)) || `http_${{res.status}}`);
      err.status = res.status;
      err.code = (errData && errData.error) || "";
      err.action = (errData && errData.action) || "";
      throw err;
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
          showToast("Đã giữ bản từ điển mới hơn trên PC");
        }} else {{
          showToast("Đã lưu và đồng bộ PC");
        }}
      }} else {{
        showToast("Không đồng bộ được từ điển");
      }}
    }} catch (_e) {{
      showToast("Lỗi lưu từ điển lên PC");
    }}
  }}

  async function checkHealthAndRegister() {{
    setConnState("waiting");
    try {{
      const h = await api("/health", "GET");
      if (h && h.ok) {{
        setConnState("connected");
        deviceMeta.textContent = `${{pcName}} · v${{h.version || defaultVer}}`;
        authModal.classList.remove("show");
        await api("/phone/register", "POST", {{ device_name: "iPhone Safari" }});
        loadGlossary();
      }}
    }} catch (_e) {{
      setConnState("disconnected");
    }}
  }}

  function updateVoiceCopy() {{
    if (mode === "agent") {{
      voiceHint.textContent = "Lệnh điều khiển Windows";
      voiceInput.placeholder = pauseMs === 0
        ? "Nói hoặc nhập lệnh Windows, sau đó bấm Chạy lệnh."
        : "Ví dụ: mở windows v, xóa 2 từ; tự chạy sau khi ngừng nói.";
    }} else {{
      voiceHint.textContent = "Nhập giọng nói hoặc văn bản";
      voiceInput.placeholder = pauseMs === 0
        ? "Nói hoặc nhập nội dung, sau đó bấm Gửi đến máy tính."
        : "Nói hoặc nhập nội dung; tự gửi sau khi ngừng nói.";
    }}
  }}

  function setMode(nextMode) {{
    if (isSending) return;
    clearPauseTimer();
    mode = nextMode;
    if (mode === "agent") {{
      modeDictBtn.className = "";
      modeDictBtn.setAttribute("aria-selected", "false");
      modeAgentBtn.className = "active";
      modeAgentBtn.setAttribute("aria-selected", "true");
      voiceCard.classList.add("agent-mode");
      sendNowBtn.className = "btn btn-primary is-agent";
    }} else {{
      modeDictBtn.className = "active";
      modeDictBtn.setAttribute("aria-selected", "true");
      modeAgentBtn.className = "";
      modeAgentBtn.setAttribute("aria-selected", "false");
      voiceCard.classList.remove("agent-mode");
      sendNowBtn.className = "btn btn-primary";
    }}
    syncSendButton();
    updateVoiceCopy();
  }}

  function sendPartialThrottled(text) {{
    if (mode !== "dictation" || isSending) return;
    const now = Date.now();
    if (text === lastPartialSent || (now - lastPartialSentAt) < 150) return;
    lastPartialSent = text;
    lastPartialSentAt = now;
    api("/phone/status", "POST", {{ state: "listening", partial_text: text, source: "pwa_typing" }}).catch(() => {{}});
  }}

  async function commitCurrentInput() {{
    clearPauseTimer();
    if (isSending) {{
      pendingAutoSendAfterInFlight = true;
      return;
    }}
    const retryDraft = (failedDraft && failedDraft.id === draftId) ? failedDraft : null;
    if (failedDraft && !retryDraft) {{
      failedDraft = null;
    }}
    const targetMode = retryDraft ? retryDraft.mode : mode;
    const sentRaw = retryDraft ? retryDraft.raw : (voiceInput.value || "");
    const sentText = retryDraft ? retryDraft.text : sentRaw.trim();
    if (!sentText) return;

    if (connState === "disconnected") {{
      if (!failedDraft) {{
        failedDraft = {{ id: draftId, raw: sentRaw, text: sentText, mode: targetMode }};
      }}
      syncSendButton();
      showToast("Mất kết nối — đã giữ bản nháp");
      return;
    }}

    const activeDraft = {{
      id: retryDraft ? retryDraft.id : draftId,
      raw: sentRaw,
      text: sentText,
      mode: targetMode,
      replaced: false,
    }};
    inFlightDraft = activeDraft;
    isSending = true;
    let requestSucceeded = false;
    pendingAutoSendAfterInFlight = false;
    syncSendButton();
    try {{
      let res = null;
      if (targetMode === "agent") {{
        res = await api("/agent/execute", "POST", {{ text: sentText, manual: true }});
        if (!res || res.ok === false) {{
          const err = new Error((res && (res.message || res.error)) || "send_failed");
          err.code = (res && res.error) || "";
          throw err;
        }}
        if (res.action === "agent_confirm") {{
          pendingConfirm = res.plan_id ? {{ plan_id: String(res.plan_id), source: "phone" }} : null;
          confirmLabel.textContent = `Xác nhận bấm ${{res.summary}}?`;
          confirmBar.classList.add("show");
          showToast(`Cần xác nhận: ${{res.summary}}`);
        }} else if (res.action === "agent_blocked") {{
          pendingConfirm = null;
          confirmBar.classList.remove("show");
          showToast(res.reason || "Đã chặn lệnh nguy hiểm");
        }} else if (res.action === "agent_executed") {{
          pendingConfirm = null;
          confirmBar.classList.remove("show");
          showToast(`Đã chạy: ${{res.summary}}`);
        }} else {{
          pendingConfirm = null;
          showToast("Chưa hiểu lệnh");
        }}
      }} else {{
        res = await api("/inject/text", "POST", {{ text: sentText, auto_commands: true, manual: true }});
        if (!res || res.ok === false) {{
          const err = new Error((res && (res.message || res.error)) || "send_failed");
          err.code = (res && res.error) || "";
          throw err;
        }}
        if (res.saved_fallback) {{
          showToast("Chưa chèn — đã lưu lịch sử");
        }} else if (res.action === "command") {{
          showToast(`Lệnh: ${{res.command}}`);
        }} else if (res.action === "text") {{
          showToast("Đã gửi đến máy tính");
        }}
      }}
      requestSucceeded = true;
      failedDraft = null;
      if (activeDraft.replaced) {{
        // Draft was cleared or replaced while request was in flight: keep new draft completely intact
        pendingAutoSendAfterInFlight = false;
        if (targetMode !== mode && (voiceInput.value || "").trim()) {{
          showToast("Còn văn bản chờ — kiểm tra chế độ trước khi gửi");
        }}
      }} else {{
        const curVal = voiceInput.value || "";
        if (curVal.trim() === sentText) {{
          voiceInput.value = "";
          draftId += 1;
          pendingAutoSendAfterInFlight = false;
        }} else if (curVal.startsWith(sentRaw)) {{
          const remaining = curVal.slice(sentRaw.length).replace(/^\\s+/, "");
          voiceInput.value = remaining;
          draftId += 1;
          if (!remaining.trim()) {{
            pendingAutoSendAfterInFlight = false;
          }} else if (targetMode !== mode) {{
            // P1-01 guard: never auto-send remaining text under a different mode than original
            pendingAutoSendAfterInFlight = false;
            showToast("Còn văn bản chờ — kiểm tra chế độ trước khi gửi");
          }}
        }}
      }}
      lastPartialSent = "";
    }} catch (err) {{
      pendingAutoSendAfterInFlight = false;
      const curOnErr = (voiceInput.value || "").trim();
      const canRetryDraft = Boolean(curOnErr) && !activeDraft.replaced;
      if (!canRetryDraft) {{
        // P1-02 guard: draft was cleared or replaced while request was in flight -> never resurrect stale draft
        failedDraft = null;
      }} else {{
        failedDraft = {{ id: activeDraft.id, raw: sentRaw, text: sentText, mode: targetMode }};
      }}
      const msg = err && err.message ? String(err.message) : "";
      const code = err && err.code ? String(err.code) : "";
      const status = err && typeof err.status === "number" ? err.status : 0;
      if (!curOnErr) {{
        showToast("Gửi lỗi — ô nhập đang trống nên không giữ bản nháp");
      }} else if (activeDraft.replaced) {{
        showToast("Gửi lỗi — nội dung cũ đã thay thế nên không thử lại lệnh cũ");
      }} else if (code === "recording_active") {{
        showToast(msg || "Đang ghi âm trực tiếp — đã giữ bản nháp, hãy gửi sau khi ghi âm xong");
      }} else if (status >= 400 || msg === "unauthorized" || msg === "missing_token" || msg === "send_failed" || msg.startsWith("http_")) {{
        showToast("Gửi lỗi — bản nháp được giữ lại");
      }} else {{
        setConnState("disconnected");
        showToast("Mất kết nối — đã giữ bản nháp");
      }}
    }} finally {{
      inFlightDraft = null;
      isSending = false;
      syncSendButton();
      // NEVER auto-retry after failure or auto-send replaced drafts (prevents duplicate execution).
      if (
        requestSucceeded &&
        !activeDraft.replaced &&
        !failedDraft &&
        (voiceInput.value || "").trim() &&
        pauseMs > 0 &&
        connState !== "disconnected" &&
        targetMode === mode
      ) {{
        pendingAutoSendAfterInFlight = false;
        schedulePauseTimer(pauseMs);
      }} else {{
        pendingAutoSendAfterInFlight = false;
      }}
    }}
  }}

  voiceInput.addEventListener("beforeinput", (ev) => {{
    if (!inFlightDraft || inFlightDraft.replaced) return;
    const prefixLen = inFlightDraft.raw.length;
    const start = (typeof voiceInput.selectionStart === "number") ? voiceInput.selectionStart : null;
    const end = (typeof voiceInput.selectionEnd === "number") ? voiceInput.selectionEnd : start;
    const inputType = (ev && typeof ev.inputType === "string") ? ev.inputType : "";
    const touchesPrefix =
      start !== null && (
        start < prefixLen ||
        (inputType === "deleteContentBackward" && start === end && start <= prefixLen)
      );
    const ambiguousReplace =
      inputType === "historyUndo" ||
      inputType === "historyRedo" ||
      (start === null && (inputType.startsWith("delete") || inputType === "insertReplacementText"));
    if (touchesPrefix || ambiguousReplace) {{
      inFlightDraft.replaced = true;
      draftId += 1;
    }}
  }});

  voiceInput.addEventListener("input", () => {{
    const val = voiceInput.value || "";
    clearPauseTimer();
    if (isSending && inFlightDraft) {{
      if (!inFlightDraft.replaced && (val.length < inFlightDraft.raw.length || !val.startsWith(inFlightDraft.raw))) {{
        inFlightDraft.replaced = true;
        draftId += 1;
      }}
      if (!val.trim()) {{
        lastPartialSent = "";
        pendingAutoSendAfterInFlight = false;
        return;
      }}
      pendingAutoSendAfterInFlight = pauseMs > 0;
      return;
    }}
    draftId += 1;
    if (failedDraft) {{
      failedDraft = null;
      syncSendButton();
    }}
    if (!val.trim()) {{
      lastPartialSent = "";
      pendingAutoSendAfterInFlight = false;
      return;
    }}
    if (connState !== "disconnected") {{
      sendPartialThrottled(val);
    }}
    schedulePauseTimer(pauseMs);
  }});

  sendNowBtn.addEventListener("click", () => commitCurrentInput());
  clearBtn.addEventListener("click", () => {{
    if (isSending) return;
    clearPauseTimer();
    pendingAutoSendAfterInFlight = false;
    voiceInput.value = "";
    lastPartialSent = "";
    draftId += 1;
    failedDraft = null;
    syncSendButton();
    api("/phone/status", "POST", {{ state: "idle", partial_text: "", source: "pwa_typing" }}).catch(() => {{}});
    showToast("Đã xóa bản nháp");
  }});

  pauseSelect.value = String(pauseMs);
  updateVoiceCopy();
  pauseSelect.addEventListener("change", () => {{
    const parsed = Number(pauseSelect.value);
    pauseMs = Number.isFinite(parsed) && parsed >= 0 ? parsed : 0;
    try {{ localStorage.setItem(PAUSE_KEY, String(pauseMs)); }} catch (_e) {{}}
    clearPauseTimer();
    if (pauseMs > 0 && (voiceInput.value || "").trim() && connState !== "disconnected" && !failedDraft) {{
      schedulePauseTimer(pauseMs);
    }} else if (pauseMs === 0) {{
      pendingAutoSendAfterInFlight = false;
    }}
    updateVoiceCopy();
  }});

  saveGlossaryBtn.addEventListener("click", () => saveGlossary());

  modeDictBtn.addEventListener("click", () => setMode("dictation"));
  modeAgentBtn.addEventListener("click", () => setMode("agent"));

  $("confirmYesBtn").addEventListener("click", async () => {{
    confirmBar.classList.remove("show");
    const target = pendingConfirm;
    pendingConfirm = null;
    if (!target || !target.plan_id) {{
      showToast("Không còn lệnh chờ xác nhận");
      return;
    }}
    try {{
      const res = await api("/agent/confirm", "POST", {{
        plan_id: target.plan_id,
        source: target.source || "phone",
      }});
      if (res && res.action === "agent_executed") {{
        showToast(`Đã chạy ${{res.summary || "lệnh"}}`);
      }} else {{
        showToast((res && (res.message || res.reason)) || "Xác nhận không hợp lệ");
      }}
    }} catch (err) {{
      showToast((err && err.message) || "Không xác nhận được lệnh");
    }}
  }});
  $("confirmNoBtn").addEventListener("click", async () => {{
    pendingConfirm = null;
    confirmBar.classList.remove("show");
    api("/agent/dismiss", "POST", {{}}).catch(() => {{}});
    showToast("Đã hủy lệnh");
  }});

  document.querySelectorAll("[data-agent]").forEach((btn) => {{
    btn.addEventListener("click", async () => {{
      const phrase = btn.getAttribute("data-agent") || "";
      if (!phrase) return;
      try {{
        const res = await api("/agent/execute", "POST", {{ text: phrase, manual: true }});
        if (res.action === "agent_executed") {{
          pendingConfirm = null;
          confirmBar.classList.remove("show");
          showToast(`Đã chạy: ${{res.summary}}`);
        }} else if (res.action === "agent_confirm") {{
          pendingConfirm = res.plan_id ? {{ plan_id: String(res.plan_id), source: "phone" }} : null;
          confirmLabel.textContent = `Xác nhận bấm ${{res.summary}}?`;
          confirmBar.classList.add("show");
        }}
      }} catch (err) {{
        showToast((err && err.code === "recording_active" && err.message) || "Không gửi được lệnh");
      }}
    }});
  }});

  $("pcMicBtn").addEventListener("click", async () => {{
    try {{
      const res = await api("/trigger/toggle", "POST", {{}});
      showToast(res.state === "recording" ? "PC đang nghe..." : "Đang xử lý Mic PC");
    }} catch (_e) {{ showToast("Lỗi Mic PC"); }}
  }});
  $("pcAgentBtn").addEventListener("click", async () => {{
    try {{
      const res = await api("/trigger/agent", "POST", {{}});
      showToast(res.state === "recording" ? "Agent PC đang nghe..." : "Đang xử lý lệnh");
    }} catch (_e) {{ showToast("Lỗi Agent PC"); }}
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
    $("dragLockBtn").className = dragLocked ? "btn btn-primary" : "btn";
    $("dragLockBtn").textContent = dragLocked ? "Đang giữ" : "Kéo giữ";
  }});

  // Bottom tabs
  document.querySelectorAll("nav button[data-tab]").forEach((btn) => {{
    btn.addEventListener("click", () => {{
      const name = btn.getAttribute("data-tab");
      document.querySelectorAll("nav button").forEach((b) => {{
        const isCurrent = b === btn;
        b.classList.toggle("active", isCurrent);
        if (isCurrent) b.setAttribute("aria-current", "page");
        else b.removeAttribute("aria-current");
      }});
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
          if (h && h.ok) setConnState("connected");
        }}).catch(() => {{ setConnState("disconnected"); }});
      }}
    }}, 15000);
  }} else {{
    setConnState("waiting");
    authModal.classList.add("show");
  }}
}})();
</script>
</body>
</html>
"""
    return page.encode("utf-8")
