"""Shared QR pairing URI protocol and offline QR image renderer.

URI schema (shared 1:1 with Android ``DesktopQrPairing.kt``)::

    pockethid://pair?v=1&name=<URL_ENCODED_PC_NAME>&bt=<MAC_UPPER_COLON>&ip=<LAN_IPV4>&port=<LAN_PORT>&token=<LAN_TOKEN>

Rules:
- Always includes ``v=1`` and ``name=<URL_ENCODED_PC_NAME>``.
- Includes ``bt=<AA:BB:CC:DD:EE:FF>`` only when ``bt_mac`` is a valid, non-zero
  6-byte colon-separated MAC address.
- Includes ``ip``, ``port``, and ``token`` only when ``lan_ip`` is non-empty,
  not ``127.0.0.1`` / ``0.0.0.0``, and ``lan_token`` is non-empty.
"""

from __future__ import annotations

import re
from typing import Any
from urllib.parse import parse_qs, quote, unquote, urlsplit

from PIL import Image
import qrcode

PAIRING_URI_SCHEME: str = "pockethid"
PAIRING_URI_HOST: str = "pair"
PAIRING_URI_VERSION: int = 1
DEFAULT_QR_TARGET_PX: int = 184

_MAC_PATTERN: re.Pattern[str] = re.compile(r"^[0-9A-F]{2}(:[0-9A-F]{2}){5}$")
_INVALID_LAN_IPS: frozenset[str] = frozenset({"", "127.0.0.1", "0.0.0.0"})


def normalize_bt_mac(bt_mac: str) -> str:
    """Validate and normalize a 6-byte colon-separated Bluetooth MAC to uppercase.

    Returns ``""`` if empty, malformed, or all zeros (``00:00:00:00:00:00``).
    """
    if not isinstance(bt_mac, str):
        return ""
    candidate = bt_mac.strip().upper()
    if not _MAC_PATTERN.fullmatch(candidate):
        return ""
    if candidate == "00:00:00:00:00:00":
        return ""
    return candidate


def build_pairing_uri(
    *,
    pc_name: str,
    bt_mac: str = "",
    lan_ip: str = "",
    lan_port: int = 8765,
    lan_token: str = "",
) -> str:
    """Build the canonical ``pockethid://pair`` QR pairing URI.

    Args:
        pc_name: Human-readable PC hostname / display name.
        bt_mac: Optional local Windows Bluetooth MAC address (``AA:BB:CC:DD:EE:FF``).
        lan_ip: Optional PC LAN IPv4 address (loopback/wildcard omitted automatically).
        lan_port: LAN HTTP bridge TCP port (1..65535; included only when LAN fields present).
        lan_token: Shared ``X-PocketHID-Token`` secret (included only with valid ``lan_ip``).

    Returns:
        Canonical pairing URI string ready for QR encoding.
    """
    clean_name = pc_name.strip() if isinstance(pc_name, str) else ""
    if not clean_name:
        clean_name = "PocketHID PC"

    params: list[str] = [
        f"v={PAIRING_URI_VERSION}",
        f"name={quote(clean_name, safe='')}",
    ]

    normalized_mac = normalize_bt_mac(bt_mac)
    if normalized_mac:
        params.append(f"bt={normalized_mac}")

    clean_ip = lan_ip.strip() if isinstance(lan_ip, str) else ""
    clean_token = lan_token.strip() if isinstance(lan_token, str) else ""
    if clean_ip not in _INVALID_LAN_IPS and clean_token:
        if isinstance(lan_port, bool) or not isinstance(lan_port, int) or not (1 <= lan_port <= 65535):
            raise ValueError(f"lan_port must be an integer in 1..65535, got {lan_port!r}.")
        params.append(f"ip={quote(clean_ip, safe='.:')}")
        params.append(f"port={lan_port}")
        params.append(f"token={quote(clean_token, safe='')}")

    return f"{PAIRING_URI_SCHEME}://{PAIRING_URI_HOST}?{'&'.join(params)}"


def parse_pairing_uri(uri: str) -> dict[str, Any]:
    """Parse and validate a ``pockethid://pair`` URI into structured fields.

    Raises:
        ValueError: If the URI has an invalid scheme, host, version, or port.
    """
    if not isinstance(uri, str) or not uri.strip():
        raise ValueError("Pairing URI must be a non-empty string.")

    split = urlsplit(uri.strip())
    if split.scheme.lower() != PAIRING_URI_SCHEME:
        raise ValueError(
            f"Unsupported pairing URI scheme {split.scheme!r}; expected {PAIRING_URI_SCHEME!r}."
        )
    if split.netloc.lower() != PAIRING_URI_HOST:
        raise ValueError(
            f"Unsupported pairing URI host {split.netloc!r}; expected {PAIRING_URI_HOST!r}."
        )

    query = parse_qs(split.query, keep_blank_values=False)

    raw_version = query.get("v", [""])[0].strip()
    try:
        version = int(raw_version)
    except ValueError as exc:
        raise ValueError(f"Invalid pairing URI version: {raw_version!r}.") from exc
    if version != PAIRING_URI_VERSION:
        raise ValueError(
            f"Unsupported pairing URI version {version}; expected {PAIRING_URI_VERSION}."
        )

    raw_name = query.get("name", [""])[0]
    pc_name = unquote(raw_name).strip()

    raw_bt = query.get("bt", [""])[0]
    bt_mac = normalize_bt_mac(unquote(raw_bt)) if raw_bt else ""

    lan_ip = unquote(query.get("ip", [""])[0]).strip()
    lan_token = unquote(query.get("token", [""])[0]).strip()
    raw_port = query.get("port", [""])[0].strip()

    lan_port: int | None = None
    if raw_port:
        try:
            parsed_port = int(raw_port)
        except ValueError as exc:
            raise ValueError(f"Invalid pairing URI port: {raw_port!r}.") from exc
        if not (1 <= parsed_port <= 65535):
            raise ValueError(f"Pairing URI port out of range: {parsed_port}.")
        lan_port = parsed_port

    return {
        "version": version,
        "pc_name": pc_name,
        "bt_mac": bt_mac,
        "lan_ip": lan_ip,
        "lan_port": lan_port,
        "lan_token": lan_token,
    }


def render_pairing_qr_image(
    uri: str,
    *,
    target_px: int = DEFAULT_QR_TARGET_PX,
) -> Image.Image:
    """Render a crisp, high-contrast offline QR code as an exact square RGB Pillow Image.

    Args:
        uri: Non-empty ``pockethid://pair?...`` URI string.
        target_px: Exact output square width and height in pixels (default ``184``).

    Returns:
        ``PIL.Image.Image`` in ``"RGB"`` mode sized ``(target_px, target_px)``.
    """
    if not isinstance(uri, str) or not uri.strip():
        raise ValueError("uri must be a non-empty string.")
    if isinstance(target_px, bool) or not isinstance(target_px, int) or target_px < 64:
        raise ValueError(f"target_px must be an integer >= 64, got {target_px!r}.")

    qr = qrcode.QRCode(
        version=None,
        error_correction=qrcode.constants.ERROR_CORRECT_M,
        box_size=6,
        border=2,
    )
    qr.add_data(uri.strip())
    qr.make(fit=True)

    raw_img = qr.make_image(fill_color="black", back_color="white")
    rgb_img = raw_img.convert("RGB")
    if rgb_img.size != (target_px, target_px):
        rgb_img = rgb_img.resize((target_px, target_px), Image.Resampling.NEAREST)
    return rgb_img
