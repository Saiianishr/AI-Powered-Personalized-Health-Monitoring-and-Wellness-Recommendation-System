"""
Vitalis AI Email Service for Gmail SMTP and Verification Delivery.
Provides:
- Gmail SMTP transport over TLS (port 587) or SSL (port 465) using Google App Passwords
- Secure fallback and MockEmailProvider for automated testing and offline development
- Multi-part MIME generation with high-fidelity HTML templates and plaintext fallbacks
- Strict privacy controls: credentials are never logged or exposed to clients
"""

import smtplib
import ssl
import logging
import socket
from email.mime.multipart import MIMEMultipart
from email.mime.text import MIMEText
from abc import ABC, abstractmethod
from typing import Tuple, Optional, List, Dict, Any
from flask import current_app

logger = logging.getLogger("vitalis.email")


class BaseEmailProvider(ABC):
    """Abstract Base Class for email delivery transports."""

    @abstractmethod
    def send_email(
        self,
        to_email: str,
        subject: str,
        html_content: str,
        text_content: Optional[str] = None
    ) -> Tuple[bool, str]:
        """
        Send an email to the specified recipient.
        Returns (success: bool, error_message: str).
        """
        pass


class GmailSMTPProvider(BaseEmailProvider):
    """
    Production-grade Gmail SMTP provider using Google App Passwords.
    Transports over STARTTLS (port 587) or SSL (port 465).
    """

    def __init__(
        self,
        username: str = "",
        password: str = "",
        sender: str = "",
        server: str = "smtp.gmail.com",
        port: int = 587,
        use_tls: bool = True,
        use_ssl: bool = False,
        timeout: int = 10,
    ):
        self.username = (username or "").strip()
        self.password = (password or "").strip()
        self.sender = (sender or "").strip() or self.username
        self.server = (server or "smtp.gmail.com").strip()
        self.port = port
        self.use_tls = use_tls
        self.use_ssl = use_ssl
        self.timeout = timeout

    def send_email(
        self,
        to_email: str,
        subject: str,
        html_content: str,
        text_content: Optional[str] = None
    ) -> Tuple[bool, str]:
        if not (self.username and self.password):
            logger.error("Gmail SMTP configuration incomplete: MAIL_USERNAME or MAIL_PASSWORD missing.")
            return False, "Email service is not configured. Please contact support or configure credentials."

        clean_to = (to_email or "").strip().lower()
        if not clean_to or "@" not in clean_to:
            return False, "Invalid recipient email address."

        msg = MIMEMultipart("alternative")
        msg["Subject"] = subject
        msg["From"] = f"Vitalis AI <{self.sender}>"
        msg["To"] = clean_to

        # Attach text and HTML versions
        if text_content:
            msg.attach(MIMEText(text_content, "plain", "utf-8"))
        if html_content:
            msg.attach(MIMEText(html_content, "html", "utf-8"))

        try:
            if self.use_ssl or self.port == 465:
                # SSL Direct Connection (Port 465)
                context = ssl.create_default_context()
                with smtplib.SMTP_SSL(self.server, self.port, context=context, timeout=self.timeout) as smtp:
                    smtp.login(self.username, self.password)
                    smtp.send_message(msg)
            else:
                # STARTTLS Connection (Port 587 default)
                context = ssl.create_default_context()
                with smtplib.SMTP(self.server, self.port, timeout=self.timeout) as smtp:
                    smtp.ehlo()
                    if self.use_tls:
                        smtp.starttls(context=context)
                        smtp.ehlo()
                    smtp.login(self.username, self.password)
                    smtp.send_message(msg)

            masked_email = EmailService.mask_email(clean_to)
            logger.info(f"Verification email dispatched successfully via Gmail SMTP to {masked_email}")
            return True, ""

        except smtplib.SMTPAuthenticationError as auth_err:
            # Never log credential values!
            logger.error(f"Gmail SMTP authentication rejected: code={auth_err.smtp_code}")
            return (
                False,
                "Gmail authentication failed. Please verify your Google App Password in .env."
            )
        except smtplib.SMTPRecipientsRefused:
            return False, "The recipient address was rejected by the mail server."
        except (smtplib.SMTPException, socket.timeout, socket.gaierror, ConnectionError, OSError) as net_err:
            logger.error(f"Gmail SMTP transport failure: {type(net_err).__name__}")
            return False, "Failed to deliver email due to a mail server connection error. Please try again."
        except Exception as e:
            logger.error(f"Unexpected mail delivery error: {type(e).__name__}")
            return False, "An unexpected error occurred while sending the verification email."


class MockEmailProvider(BaseEmailProvider):
    """
    In-memory mock email provider for local development and automated testing.
    Keeps full dispatch history accessible via test inspections.
    """
    _sent_box: List[Dict[str, Any]] = []
    _last_otp_by_email: Dict[str, str] = {}

    def send_email(
        self,
        to_email: str,
        subject: str,
        html_content: str,
        text_content: Optional[str] = None
    ) -> Tuple[bool, str]:
        clean_to = (to_email or "").strip().lower()
        record = {
            "to": clean_to,
            "subject": subject,
            "html": html_content,
            "text": text_content or "",
        }
        MockEmailProvider._sent_box.append(record)

        # Extract 6-digit OTP if present
        import re
        match = re.search(r"\b(\d{6})\b", text_content or html_content)
        if match:
            MockEmailProvider._last_otp_by_email[clean_to] = match.group(1)

        masked = EmailService.mask_email(clean_to)
        logger.info(f"[MOCK_EMAIL] Simulated delivery to {masked}: subject='{subject}'")
        return True, ""

    @classmethod
    def get_sent_messages(cls) -> List[Dict[str, Any]]:
        return list(cls._sent_box)

    @classmethod
    def get_last_otp(cls, email: str) -> Optional[str]:
        return cls._last_otp_by_email.get(email.strip().lower())

    @classmethod
    def clear(cls) -> None:
        cls._sent_box.clear()
        cls._last_otp_by_email.clear()


class EmailService:
    """Core manager for email dispatch, OTP templating, and provider selection."""

    @staticmethod
    def mask_email(email_str: str) -> str:
        """
        Mask email for user privacy in logs and UI.
        Example: 'alexander@example.com' -> 'al•••••••r@example.com'
        """
        if not email_str or "@" not in email_str:
            return email_str or ""
        user, domain = email_str.split("@", 1)
        if len(user) <= 2:
            masked_user = user[0] + "•"
        elif len(user) <= 4:
            masked_user = user[:1] + "••" + user[-1:]
        else:
            masked_user = user[:2] + "•" * (len(user) - 3) + user[-1:]
        return f"{masked_user}@{domain}"

    @classmethod
    def get_provider(cls) -> BaseEmailProvider:
        """Returns active email transport provider based on environment and config."""
        # Always use mock provider in testing mode
        if current_app.config.get("TESTING"):
            return MockEmailProvider()

        # Check if Gmail credentials are provided
        if current_app.config.get("MAIL_CONFIGURED"):
            return GmailSMTPProvider(
                username=current_app.config.get("MAIL_USERNAME", ""),
                password=current_app.config.get("MAIL_PASSWORD", ""),
                sender=current_app.config.get("MAIL_DEFAULT_SENDER", ""),
                server=current_app.config.get("MAIL_SERVER", "smtp.gmail.com"),
                port=current_app.config.get("MAIL_PORT", 587),
                use_tls=current_app.config.get("MAIL_USE_TLS", True),
                use_ssl=current_app.config.get("MAIL_USE_SSL", False),
            )

        # Fallback to Mock provider for local dev without credentials
        return MockEmailProvider()

    @classmethod
    def send_otp_email(cls, to_email: str, otp: str, purpose: str = "signup") -> Tuple[bool, str]:
        """
        Constructs and delivers a secure, responsive HTML OTP email.
        Returns: (success: bool, error_message: str)
        """
        clean_email = to_email.strip().lower()

        purpose_labels = {
            "signup": "Account Registration",
            "verify_email": "Email Verification",
            "login": "Sign In Verification",
            "reset_password": "Password Reset",
        }
        purpose_label = purpose_labels.get(purpose, "Verification")

        subject = f"Your Vitalis AI Verification Code: {otp}"

        text_content = (
            f"Vitalis AI - {purpose_label}\n\n"
            f"Your 6-digit verification code is:\n\n"
            f"    {otp}\n\n"
            f"This code will expire in 5 minutes.\n\n"
            f"For your security, never share this code with anyone. "
            f"If you did not request this verification code, please ignore this email.\n\n"
            f"— The Vitalis AI Security Team\n"
        )

        html_content = f"""<!DOCTYPE html>
<html lang="en">
<head>
  <meta charset="utf-8">
  <meta name="viewport" content="width=device-width, initial-scale=1.0">
  <title>{subject}</title>
</head>
<body style="margin: 0; padding: 0; background-color: #090d16; font-family: -apple-system, BlinkMacSystemFont, 'Segoe UI', Roboto, Helvetica, Arial, sans-serif; color: #f8fafc;">
  <table role="presentation" width="100%" cellspacing="0" cellpadding="0" style="background-color: #090d16; padding: 40px 15px;">
    <tr>
      <td align="center">
        <table role="presentation" width="100%" style="max-width: 520px; background-color: #0f172a; border-radius: 16px; border: 1px solid rgba(255, 255, 255, 0.08); overflow: hidden; box-shadow: 0 16px 36px rgba(0,0,0,0.5);">
          <!-- Header -->
          <tr>
            <td style="padding: 32px 32px 20px; text-align: center; border-bottom: 1px solid rgba(255, 255, 255, 0.06);">
              <div style="display: inline-block; width: 44px; height: 44px; line-height: 44px; border-radius: 12px; background: rgba(16, 185, 129, 0.15); color: #10b981; font-size: 22px; font-weight: bold; margin-bottom: 12px;">
                ✦
              </div>
              <h1 style="margin: 0; font-size: 22px; font-weight: 700; color: #f8fafc; letter-spacing: -0.02em;">Vitalis AI</h1>
              <p style="margin: 4px 0 0; font-size: 13px; color: #94a3b8; text-transform: uppercase; letter-spacing: 0.08em; font-weight: 600;">{purpose_label}</p>
            </td>
          </tr>

          <!-- Content Body -->
          <tr>
            <td style="padding: 32px;">
              <p style="margin: 0 0 16px; font-size: 15px; line-height: 1.6; color: #cbd5e1;">
                Hello,
              </p>
              <p style="margin: 0 0 24px; font-size: 15px; line-height: 1.6; color: #cbd5e1;">
                Please use the one-time verification code below to confirm your email address. This code is valid for <strong>5 minutes</strong>.
              </p>

              <!-- OTP Code Display Card -->
              <table role="presentation" width="100%" cellspacing="0" cellpadding="0" style="margin: 20px 0 28px;">
                <tr>
                  <td align="center" style="background: #090d16; border: 1px solid rgba(16, 185, 129, 0.35); border-radius: 12px; padding: 20px 24px;">
                    <span style="font-family: 'SF Mono', Consolas, Monaco, monospace; font-size: 36px; font-weight: 800; letter-spacing: 10px; color: #10b981; display: inline-block; padding-left: 10px;">
                      {otp}
                    </span>
                  </td>
                </tr>
              </table>

              <!-- Security Warning -->
              <div style="background: rgba(245, 158, 11, 0.08); border-left: 3px solid #f59e0b; border-radius: 6px; padding: 12px 14px; margin-bottom: 24px;">
                <p style="margin: 0; font-size: 12.5px; color: #fcd34d; line-height: 1.5;">
                  <strong>Security Reminder:</strong> Never share this code with anyone. Vitalis AI representatives will never ask for your verification code.
                </p>
              </div>

              <p style="margin: 0; font-size: 13px; line-height: 1.5; color: #64748b;">
                If you did not initiate this request, you can safely ignore this email. No account changes have been made.
              </p>
            </td>
          </tr>

          <!-- Footer -->
          <tr>
            <td style="padding: 20px 32px; background: rgba(0, 0, 0, 0.25); text-align: center; border-top: 1px solid rgba(255, 255, 255, 0.04);">
              <p style="margin: 0; font-size: 11.5px; color: #475569;">
                &copy; Vitalis AI Health & Wellness Platform. Automated security transmission.
              </p>
            </td>
          </tr>
        </table>
      </td>
    </tr>
  </table>
</body>
</html>
"""

        provider = cls.get_provider()
        return provider.send_email(
            to_email=clean_email,
            subject=subject,
            html_content=html_content,
            text_content=text_content,
        )
