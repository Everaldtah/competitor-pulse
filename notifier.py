"""
Alert sender for competitor-pulse — emails and webhooks.
"""

import os
import json
import smtplib
from email.mime.text import MIMEText
from email.mime.multipart import MIMEMultipart
from typing import Dict

import httpx


async def send_change_alert(to_email: str, target_name: str, url: str, change: Dict):
    smtp_user = os.getenv("SMTP_USER", "")
    smtp_pass = os.getenv("SMTP_PASS", "")

    if not smtp_user or not smtp_pass:
        print(f"[alert] SMTP not configured — would alert {to_email} about change to {target_name}")
        return

    subject = f"[CompetitorPulse] Change detected: {target_name}"
    html = _build_html(target_name, url, change)
    text = _build_text(target_name, url, change)

    msg = MIMEMultipart("alternative")
    msg["Subject"] = subject
    msg["From"] = os.getenv("FROM_EMAIL", smtp_user)
    msg["To"] = to_email
    msg.attach(MIMEText(text, "plain"))
    msg.attach(MIMEText(html, "html"))

    try:
        with smtplib.SMTP(os.getenv("SMTP_HOST", "smtp.gmail.com"), int(os.getenv("SMTP_PORT", 587))) as s:
            s.starttls()
            s.login(smtp_user, smtp_pass)
            s.sendmail(msg["From"], to_email, msg.as_string())
        print(f"[alert] Sent change alert to {to_email} for {target_name}")
    except Exception as e:
        print(f"[alert] Failed to send alert: {e}")


async def send_webhook(webhook_url: str, change: Dict):
    try:
        async with httpx.AsyncClient(timeout=10) as client:
            payload = {
                "event": "change_detected",
                "target_id": change.get("target_id"),
                "target_name": change.get("target_name"),
                "url": change.get("url"),
                "detected_at": change.get("detected_at"),
                "lines_added": change.get("lines_added"),
                "lines_removed": change.get("lines_removed"),
                "change_id": change.get("change_id"),
            }
            await client.post(webhook_url, json=payload)
            print(f"[webhook] Sent to {webhook_url}")
    except Exception as e:
        print(f"[webhook] Failed: {e}")


def _build_text(target_name: str, url: str, change: Dict) -> str:
    return (
        f"Change detected on {target_name}\n"
        f"URL: {url}\n"
        f"Detected: {change.get('detected_at')}\n"
        f"Lines added: {change.get('lines_added', 0)}\n"
        f"Lines removed: {change.get('lines_removed', 0)}\n\n"
        f"Diff preview:\n{change.get('diff_preview', '')[:500]}"
    )


def _build_html(target_name: str, url: str, change: Dict) -> str:
    diff_lines = change.get("diff_preview", "").splitlines()[:30]
    diff_html = ""
    for line in diff_lines:
        if line.startswith("+") and not line.startswith("+++"):
            diff_html += f'<div style="background:#c6f6d5;padding:2px 4px;font-family:monospace;font-size:.8rem">{line}</div>'
        elif line.startswith("-") and not line.startswith("---"):
            diff_html += f'<div style="background:#fed7d7;padding:2px 4px;font-family:monospace;font-size:.8rem">{line}</div>'
        else:
            diff_html += f'<div style="padding:2px 4px;font-family:monospace;font-size:.8rem;color:#718096">{line}</div>'

    return f"""
    <!DOCTYPE html>
    <html>
    <body style="font-family:Arial,sans-serif;max-width:680px;margin:0 auto;padding:20px">
      <div style="border-top:4px solid #e53e3e;border-radius:4px;background:white;overflow:hidden;box-shadow:0 1px 3px rgba(0,0,0,.1)">
        <div style="background:#fff5f5;padding:16px 20px;border-bottom:1px solid #e2e8f0">
          <h2 style="color:#c53030;margin:0">🔔 Change Detected: {target_name}</h2>
          <p style="color:#718096;margin:4px 0 0;font-size:.9rem"><a href="{url}" style="color:#4299e1">{url}</a></p>
        </div>
        <div style="padding:20px">
          <table style="width:100%;border-collapse:collapse;margin-bottom:16px">
            <tr><td style="padding:6px;color:#718096;width:130px">Detected at:</td><td style="padding:6px">{change.get('detected_at','')}</td></tr>
            <tr style="background:#f7fafc"><td style="padding:6px;color:#718096">Lines added:</td><td style="padding:6px;color:#276749;font-weight:bold">+{change.get('lines_added',0)}</td></tr>
            <tr><td style="padding:6px;color:#718096">Lines removed:</td><td style="padding:6px;color:#c53030;font-weight:bold">-{change.get('lines_removed',0)}</td></tr>
          </table>
          <h3 style="color:#4a5568;font-size:.9rem;margin-bottom:8px">Diff Preview:</h3>
          <div style="border:1px solid #e2e8f0;border-radius:4px;overflow:auto;max-height:300px">{diff_html}</div>
        </div>
        <div style="background:#f7fafc;padding:10px 20px;border-top:1px solid #e2e8f0">
          <p style="color:#a0aec0;font-size:.75rem;margin:0">Powered by CompetitorPulse — website change monitoring</p>
        </div>
      </div>
    </body>
    </html>
    """
