"""
Email service – sends OTP codes via SMTP for account verification.
Uses aiosmtplib for non-blocking email delivery.
"""

from __future__ import annotations

import hashlib
import random
import string
from datetime import datetime, timedelta, timezone

import aiosmtplib
from email.mime.multipart import MIMEMultipart
from email.mime.text import MIMEText

import structlog

from app.config import get_settings

logger = structlog.get_logger(__name__)


def generate_otp(length: int = 6) -> str:
    """Generate a numeric OTP code."""
    return "".join(random.choices(string.digits, k=length))


def hash_otp(otp: str) -> str:
    """Store OTP as-is (plain text) for easy lookup."""
    return otp


async def send_otp_email(to_email: str, otp: str, purpose: str = "verify") -> bool:
    """
    Send OTP email via SMTP.
    Returns True if sent successfully, False otherwise.
    """
    settings = get_settings()

    if not settings.smtp_host:
        logger.warning("smtp_not_configured", to=to_email)
        # In development, log the OTP instead of failing
        logger.info("dev_otp_code", email=to_email, otp=otp, purpose=purpose)
        return True

    subject = _get_subject(purpose)
    html_body = _build_otp_html(otp, purpose)

    msg = MIMEMultipart("alternative")
    msg["From"] = f"{settings.smtp_from_name} <{settings.smtp_from_email}>"
    msg["To"] = to_email
    msg["Subject"] = subject
    msg.attach(MIMEText(html_body, "html"))

    try:
        await aiosmtplib.send(
            msg,
            hostname=settings.smtp_host,
            port=settings.smtp_port,
            username=settings.smtp_user,
            password=settings.smtp_password,
            use_tls=settings.smtp_use_tls,
            timeout=10,
        )
        logger.info("otp_email_sent", to=to_email, purpose=purpose)
        return True
    except Exception as e:
        logger.error("otp_email_failed", to=to_email, error=str(e))
        return False


def _get_subject(purpose: str) -> str:
    if purpose == "verify_email":
        return "Personal-GPT – Verify Your Email"
    elif purpose == "reset_password":
        return "Personal-GPT – Password Reset Code"
    return "Personal-GPT – Your Verification Code"


def _build_otp_html(otp: str, purpose: str) -> str:
    """Build a clean HTML email with the OTP code."""
    action_text = "verify your email address" if purpose == "verify_email" else "reset your password"
    return f"""
<!DOCTYPE html>
<html>
<head><meta charset="utf-8"></head>
<body style="font-family: -apple-system, BlinkMacSystemFont, 'Segoe UI', Roboto, sans-serif; background: #1a1a2e; padding: 40px 20px;">
  <div style="max-width: 420px; margin: 0 auto; background: #16213e; border-radius: 12px; padding: 40px; border: 1px solid #0f3460;">
    <h2 style="color: #10b981; margin: 0 0 8px; font-size: 20px;">Personal-GPT</h2>
    <p style="color: #94a3b8; margin: 0 0 24px; font-size: 14px;">Your verification code</p>

    <p style="color: #e2e8f0; font-size: 14px; line-height: 1.6;">
      Use the following code to {action_text}:
    </p>

    <div style="background: #0f3460; border-radius: 8px; padding: 20px; text-align: center; margin: 20px 0;">
      <span style="font-size: 32px; font-weight: bold; letter-spacing: 8px; color: #10b981; font-family: monospace;">
        {otp}
      </span>
    </div>

    <p style="color: #94a3b8; font-size: 13px; line-height: 1.5;">
      This code expires in 10 minutes. If you didn't request this, you can safely ignore this email.
    </p>

    <hr style="border: none; border-top: 1px solid #0f3460; margin: 24px 0;">
    <p style="color: #64748b; font-size: 11px; margin: 0;">
      Personal-GPT &middot; Secure AI Knowledge Assistant
    </p>
  </div>
</body>
</html>
"""
