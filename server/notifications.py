"""Optional caregiver webhook notification module (Discord / Slack / generic HTTPS JSON).

Designed for non-blocking safety alerting when the caregiver browser is closed
(SSE unavailable), with strict SSRF validation and zero dependency on external SDKs.
"""
from __future__ import annotations

import ipaddress
import logging
import os
import re
import socket
import threading
from typing import Any
from urllib.parse import urlparse

import httpx

from server.config import taipei_now_iso

logger = logging.getLogger("smartmed.notifications")

_BLOCKED_HOSTNAMES = {
    "localhost",
    "localhost.localdomain",
    "metadata.google.internal",
    "metadata",
    "instance-data",
}

_SEVERITY_ZH = {
    "CRITICAL": "危急警示",
    "HIGH": "高風險提醒",
    "MODERATE": "注意提醒",
    "INFO": "系統測試",
}


def _allow_private_webhooks() -> bool:
    return os.getenv("SMARTMED_ALLOW_PRIVATE_WEBHOOK", "0").strip().lower() in ("1", "true", "yes")


def _is_forbidden_ip(ip_str: str) -> bool:
    try:
        addr = ipaddress.ip_address(ip_str)
    except ValueError:
        return True
    if isinstance(addr, ipaddress.IPv6Address) and addr.ipv4_mapped is not None:
        addr = addr.ipv4_mapped
    return (
        not addr.is_global
        or addr.is_private
        or addr.is_loopback
        or addr.is_link_local
        or addr.is_multicast
        or addr.is_reserved
        or addr.is_unspecified
    )


def _is_obfuscated_ip_host(host: str) -> bool:
    """Detect decimal (2130706433), hex (0x7f000001), or octal (0177.0.0.1) IP encodings."""
    if not host:
        return True
    if re.fullmatch(r"(?:0x[0-9a-f]+|\d+)", host):
        return True
    parts = host.split(".")
    if len(parts) <= 4 and all(re.fullmatch(r"(?:0x[0-9a-f]+|0[0-7]+|\d+)", p) for p in parts):
        # Either literal IPv4 (checked by ipaddress) or octal/hex/short-form IPv4
        return True
    return False


def validate_webhook_url(raw_url: str | None) -> str:
    """Validate and normalize a caregiver webhook URL, rejecting SSRF targets."""
    url = (raw_url or "").strip()
    if not url:
        return ""
    if len(url) > 512:
        raise ValueError("通知網址過長，請確認後再試。")

    parsed = urlparse(url)
    allow_private = _allow_private_webhooks()

    if parsed.scheme not in ("https", "http"):
        raise ValueError("通知網址必須以 https:// 開頭。")
    if parsed.scheme != "https" and not allow_private:
        raise ValueError("為確保隱私與連線安全，通知網址必須使用 https://。")
    if parsed.username or parsed.password:
        raise ValueError("通知網址不可包含帳號或密碼資訊。")

    host = (parsed.hostname or "").strip().lower().rstrip(".")
    if not host:
        raise ValueError("通知網址缺少有效的主機名稱。")

    if not allow_private:
        if host in _BLOCKED_HOSTNAMES or host.endswith(".local") or host.endswith(".localhost") or host.endswith(".internal"):
            raise ValueError("通知網址不可指向本機或內部網路位址。")
        # Check literal IP addresses immediately
        is_literal_ip = False
        try:
            ipaddress.ip_address(host)
            is_literal_ip = True
        except ValueError:
            is_literal_ip = False

        if is_literal_ip:
            if _is_forbidden_ip(host):
                raise ValueError("通知網址不可指向內部或保留網路位址。")
        else:
            if _is_obfuscated_ip_host(host) or "." not in host:
                raise ValueError("通知網址主機名稱格式無效，不可指向內部或非公開位址。")

    return url


def _verify_resolved_host_safe(url: str) -> None:
    """DNS-rebinding guard executed right before outbound HTTP dispatch."""
    if _allow_private_webhooks():
        return
    parsed = urlparse(url)
    host = (parsed.hostname or "").strip().lower().rstrip(".")
    if not host:
        raise ValueError("無效的通知主機名稱。")
    infos = socket.getaddrinfo(host, parsed.port or 443, type=socket.SOCK_STREAM)
    if not infos:
        raise ValueError("無法解析通知主機位址。")
    for info in infos:
        ip_str = info[4][0]
        if _is_forbidden_ip(ip_str):
            raise ValueError("通知目標位址指向受限制的內部網路，已阻擋發送。")


def mask_webhook_url(url: str | None) -> str:
    """Return a safe display preview without exposing webhook secrets/tokens."""
    cleaned = (url or "").strip()
    if not cleaned:
        return ""
    parsed = urlparse(cleaned)
    host = parsed.hostname or ""
    if not host:
        return "已設定外部通知"
    return f"{parsed.scheme}://{host}/..."


def build_webhook_payload(
    url: str,
    *,
    event_type: str,
    severity: str,
    title_zh: str,
    message_zh: str,
    elder_name: str = "",
) -> dict[str, Any]:
    """Build provider-compatible payload (Discord, Slack, or generic JSON)."""
    parsed = urlparse(url)
    host = (parsed.hostname or "").lower()
    path = (parsed.path or "").lower()
    sev_upper = (severity or "MODERATE").upper()
    sev_zh = _SEVERITY_ZH.get(sev_upper, "用藥提醒")
    elder_prefix = f"對象：{elder_name}\n" if elder_name else ""
    now_iso = taipei_now_iso()
    full_text = f"【智藥管家｜{sev_zh}】{title_zh}\n{elder_prefix}{message_zh}\n時間：{now_iso.replace('T', ' ')[:16]}"

    if host in ("discord.com", "discordapp.com", "canary.discord.com", "ptb.discord.com") and "/api/webhooks/" in path:
        return {"content": full_text}
    if host == "hooks.slack.com":
        return {"text": full_text}
    return {
        "source": "smartmed",
        "event_type": event_type,
        "severity": sev_upper,
        "severity_zh": sev_zh,
        "elder_name": elder_name,
        "title_zh": title_zh,
        "message_zh": message_zh,
        "timestamp": now_iso,
    }


def resolve_effective_webhook_url(user_webhook_url: str | None) -> str:
    """Prefer per-device webhook URL, falling back to server-wide env var."""
    per_user = (user_webhook_url or "").strip()
    if per_user:
        return per_user
    return os.getenv("SMARTMED_CAREGIVER_WEBHOOK_URL", "").strip()


def send_webhook_sync(
    url: str,
    *,
    event_type: str,
    severity: str,
    title_zh: str,
    message_zh: str,
    elder_name: str = "",
    timeout_seconds: float = 5.0,
) -> tuple[bool, str]:
    """Validate and synchronously POST a caregiver alert webhook."""
    try:
        validated = validate_webhook_url(url)
        if not validated:
            return False, "尚未設定通知網址。"
        _verify_resolved_host_safe(validated)
    except Exception as exc:
        return False, str(exc)

    payload = build_webhook_payload(
        validated,
        event_type=event_type,
        severity=severity,
        title_zh=title_zh,
        message_zh=message_zh,
        elder_name=elder_name,
    )
    try:
        with httpx.Client(timeout=timeout_seconds, follow_redirects=False) as client:
            resp = client.post(
                validated,
                json=payload,
                headers={"Content-Type": "application/json", "User-Agent": "SmartMed-Caregiver-Notifier/2.0"},
            )
        if 200 <= resp.status_code < 300:
            return True, "通知已成功送出。"
        return False, f"通知服務回應錯誤狀態（HTTP {resp.status_code}）。"
    except httpx.TimeoutException:
        return False, "通知服務連線逾時，請稍後再試。"
    except Exception:
        return False, "無法連線至通知服務，請檢查網址與網路狀態。"


def dispatch_webhook_async(
    url: str | None,
    *,
    event_type: str,
    severity: str,
    title_zh: str,
    message_zh: str,
    elder_name: str = "",
) -> bool:
    """Fire-and-forget webhook dispatch on a daemon thread; never blocks API requests."""
    if os.getenv("SMARTMED_ENABLE_WEBHOOKS", "1").strip().lower() in ("0", "false", "no"):
        return False
    effective = resolve_effective_webhook_url(url)
    if not effective:
        return False

    def _worker() -> None:
        ok, msg = send_webhook_sync(
            effective,
            event_type=event_type,
            severity=severity,
            title_zh=title_zh,
            message_zh=message_zh,
            elder_name=elder_name,
        )
        if not ok:
            logger.warning("Caregiver webhook dispatch failed (%s): %s", event_type, msg)

    t = threading.Thread(target=_worker, name=f"smartmed-webhook-{event_type}", daemon=True)
    t.start()
    return True


_BUG_CATEGORY_ZH = {
    "crash": "系統閃退",
    "ocr": "藥單辨識錯誤",
    "pill_verify": "藥丸核對異常",
    "ui": "畫面排版異常",
    "network": "連線或同步問題",
    "other": "其他建議",
}


def _normalize_discord_url(url: str) -> str:
    return re.sub(r"^https://discordapp\.com/api/webhooks/", "https://discord.com/api/webhooks/", url, flags=re.IGNORECASE)


def build_bug_report_payload(
    url: str,
    *,
    report_id: int,
    reporter_name: str = "",
    category: str = "other",
    screen_name: str = "",
    description: str = "",
    app_version: str = "",
    device_model: str = "",
    android_sdk: str = "",
    log_excerpt: str = "",
) -> dict[str, Any]:
    cat_label = _BUG_CATEGORY_ZH.get(category, category or "其他建議")
    title = f"SmartMed 測試錯誤回報 #{report_id}（{cat_label}）"
    color = 0xB8292F if category == "crash" else 0xD97706
    fields = [
        {"name": "回報人", "value": (reporter_name or "匿名組員")[:60], "inline": True},
        {"name": "問題分類", "value": cat_label, "inline": True},
        {"name": "版本 / 頁面", "value": f"{app_version or '未知'} · {screen_name or '未指定'}"[:120], "inline": True},
        {"name": "裝置資訊", "value": f"{device_model or '未知'}（Android {android_sdk or '?'}）"[:120], "inline": False},
        {"name": "問題描述", "value": (description or "（無文字說明）")[:1000], "inline": False},
    ]
    if log_excerpt:
        fields.append({"name": "精簡錯誤紀錄", "value": f"```\n{log_excerpt[:900]}\n```", "inline": False})

    host = (urlparse(url).hostname or "").lower()
    if "discord.com" in host or "discordapp.com" in host:
        return {
            "username": "SmartMed 測試回報",
            "embeds": [
                {
                    "title": title,
                    "color": color,
                    "fields": fields,
                    "footer": {"text": f"SmartMed 2.0 · {taipei_now_iso()}"},
                }
            ],
        }
    if "hooks.slack.com" in host:
        return {
            "text": f"*{title}*\n回報人：{reporter_name or '匿名組員'}\n裝置：{device_model or '未知'} (Android {android_sdk or '?'})\n內容：{(description or log_excerpt)[:600]}",
        }
    return {
        "source": "smartmed-beta-feedback",
        "report_id": report_id,
        "category": category,
        "reporter_name": reporter_name,
        "screen_name": screen_name,
        "description": description,
        "app_version": app_version,
        "device_model": device_model,
        "android_sdk": android_sdk,
        "log_excerpt": log_excerpt[:1500],
        "timestamp": taipei_now_iso(),
    }


def send_bug_report_webhook_sync(
    url: str | None,
    *,
    report_id: int,
    reporter_name: str = "",
    category: str = "other",
    screen_name: str = "",
    description: str = "",
    app_version: str = "",
    device_model: str = "",
    android_sdk: str = "",
    log_excerpt: str = "",
    timeout_seconds: float = 4.0,
) -> tuple[bool, str]:
    raw = (url or "").strip()
    if not raw:
        return False, "尚未設定錯誤回報通知網址。"
    if os.getenv("SMARTMED_ENABLE_WEBHOOKS", "1").strip().lower() in ("0", "false", "no"):
        return False, "Webhook 通知已停用。"
    try:
        validated = _normalize_discord_url(validate_webhook_url(raw))
        if not validated:
            return False, "尚未設定錯誤回報通知網址。"
        _verify_resolved_host_safe(validated)
    except Exception as exc:
        logger.warning("Bug report webhook validation failed (#%s): %s", report_id, exc)
        return False, str(exc)

    payload = build_bug_report_payload(
        validated,
        report_id=report_id,
        reporter_name=reporter_name,
        category=category,
        screen_name=screen_name,
        description=description,
        app_version=app_version,
        device_model=device_model,
        android_sdk=android_sdk,
        log_excerpt=log_excerpt,
    )
    try:
        with httpx.Client(timeout=timeout_seconds, follow_redirects=False) as client:
            resp = client.post(
                validated,
                json=payload,
                headers={"Content-Type": "application/json", "User-Agent": "SmartMed-Feedback-Notifier/2.0"},
            )
        if 200 <= resp.status_code < 300:
            return True, "通知已送出。"
        logger.warning("Bug report webhook HTTP %s (#%s)", resp.status_code, report_id)
        return False, f"HTTP {resp.status_code}"
    except Exception as exc:
        logger.warning("Bug report webhook error (#%s): %s", report_id, exc)
        return False, str(exc)


def forward_bug_report_to_hub_sync(
    hub_url: str | None,
    ingest_key: str | None,
    report_payload: dict[str, Any],
    timeout_seconds: float = 4.0,
) -> tuple[bool, int | None]:
    base = (hub_url or "").strip().rstrip("/")
    key = (ingest_key or "").strip()
    if not base or not key:
        return False, None
    try:
        with httpx.Client(timeout=timeout_seconds, follow_redirects=False) as client:
            resp = client.post(
                f"{base}/api/bug-reports",
                json=report_payload,
                headers={
                    "Content-Type": "application/json",
                    "X-Bug-Ingest-Key": key,
                    "User-Agent": "SmartMed-CloudRun-Feedback/2.0",
                },
            )
        if 200 <= resp.status_code < 300:
            data = resp.json() if resp.content else {}
            hub_id = data.get("report", {}).get("id") if isinstance(data, dict) else None
            return True, int(hub_id) if isinstance(hub_id, int) else None
        logger.warning("Hub bug report forward HTTP %s", resp.status_code)
        return False, None
    except Exception as exc:
        logger.warning("Hub bug report forward error: %s", exc)
        return False, None


def dispatch_bug_report_webhook_async(
    url: str | None,
    *,
    report_id: int,
    reporter_name: str = "",
    category: str = "other",
    screen_name: str = "",
    description: str = "",
    app_version: str = "",
    device_model: str = "",
    android_sdk: str = "",
    log_excerpt: str = "",
) -> bool:
    """Forward a beta tester bug/crash report to a Discord/Slack/JSON webhook without blocking."""
    raw = (url or "").strip()
    if not raw:
        return False
    if os.getenv("SMARTMED_ENABLE_WEBHOOKS", "1").strip().lower() in ("0", "false", "no"):
        return False

    def _worker() -> None:
        send_bug_report_webhook_sync(
            raw,
            report_id=report_id,
            reporter_name=reporter_name,
            category=category,
            screen_name=screen_name,
            description=description,
            app_version=app_version,
            device_model=device_model,
            android_sdk=android_sdk,
            log_excerpt=log_excerpt,
        )

    t = threading.Thread(target=_worker, name=f"smartmed-bug-hook-{report_id}", daemon=True)
    t.start()
    return True
