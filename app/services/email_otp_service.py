"""
Vitalis AI Email OTP Verification Service.
Manages:
- Cryptographic 6-digit OTP generation using Python's secrets module
- SHA-256 salted hashing with secret key for database storage
- Gmail SMTP delivery with automatic development/test fallback
- 5-minute token expiration, 5-attempt brute force lockout, and 30s resend cooldown
- Database persistence in `email_otps` table across server restarts
- State invalidation on re-request and single-use enforcement upon verification
"""

import time
import secrets
import logging
from datetime import datetime, timedelta
from typing import Tuple, Optional, Dict, Any
from flask import current_app, session
from app.extensions import db
from app.models.email_otp import EmailOTP
from app.models.user import User
from app.services.email_service import EmailService, MockEmailProvider

logger = logging.getLogger("vitalis.email_otp")


class EmailOTPService:
    """Core manager for database-backed Email OTP generation and verification."""

    COOLDOWN_SECONDS = 30
    EXPIRATION_SECONDS = 300  # 5 minutes
    MAX_ATTEMPTS = 5
    MAX_SENDS_PER_WINDOW = 5
    WINDOW_SECONDS = 900  # 15 minutes

    @staticmethod
    def normalize_email(email_input: str) -> Optional[str]:
        """Normalize and validate recipient email address."""
        if not email_input or not isinstance(email_input, str):
            return None
        cleaned = email_input.strip().lower()
        if "@" not in cleaned or "." not in cleaned.split("@")[-1]:
            return None
        if len(cleaned) < 5 or len(cleaned) > 120:
            return None
        return cleaned

    @classmethod
    def send_otp(
        cls,
        email_input: str,
        purpose: str = "signup"
    ) -> Tuple[bool, str, Optional[str], Optional[str]]:
        """
        Generate, store securely, and dispatch a 6-digit email OTP.
        Returns: (success: bool, message: str, masked_email: Optional[str], dev_code: Optional[str])
        """
        normalized = cls.normalize_email(email_input)
        if not normalized:
            return False, "Please provide a valid email address.", None, None

        # Check existing user for signup purpose to prevent duplicate registrations
        if purpose == "signup":
            existing = User.query.filter_by(email=normalized).first()
            if existing:
                return (
                    False,
                    "An account with this email already exists. Please log in.",
                    EmailService.mask_email(normalized),
                    None
                )

        now = datetime.utcnow()
        window_start = now - timedelta(seconds=cls.WINDOW_SECONDS)
        cooldown_threshold = now - timedelta(seconds=cls.COOLDOWN_SECONDS)

        # 1. Check resend cooldown based on most recent OTP in database
        latest_otp = (
            EmailOTP.query.filter_by(email=normalized, purpose=purpose)
            .order_by(EmailOTP.id.desc())
            .first()
        )
        if latest_otp and latest_otp.created_at > cooldown_threshold:
            elapsed = (now - latest_otp.created_at).total_seconds()
            remaining = max(1, int(cls.COOLDOWN_SECONDS - elapsed))
            return (
                False,
                f"Please wait {remaining} seconds before requesting a new verification code.",
                EmailService.mask_email(normalized),
                None
            )

        # 2. Check window rate limit (max 5 requests per 15 minutes per email)
        recent_sends_count = (
            EmailOTP.query.filter(
                EmailOTP.email == normalized,
                EmailOTP.created_at >= window_start
            ).count()
        )
        if recent_sends_count >= cls.MAX_SENDS_PER_WINDOW:
            return (
                False,
                "Too many code requests for this email. Please wait a few minutes before trying again.",
                EmailService.mask_email(normalized),
                None
            )

        # 3. Invalidate/retire any previous active OTPs for this (email, purpose)
        active_previous = EmailOTP.query.filter_by(
            email=normalized,
            purpose=purpose,
            is_used=False
        ).all()
        for old in active_previous:
            old.is_used = True

        # 4. Generate cryptographically secure 6-digit OTP code (100000 - 999999)
        otp = f"{secrets.randbelow(900000) + 100000:06d}"

        # 5. Compute cryptographic SHA-256 hash using salt
        secret_key = current_app.config.get("SECRET_KEY", "vitalis-secret-key")
        otp_hash = EmailOTP.hash_otp(normalized, otp, secret_key)

        # 6. Save persistent record to database
        expires_at = now + timedelta(seconds=cls.EXPIRATION_SECONDS)
        new_otp = EmailOTP(
            email=normalized,
            otp_hash=otp_hash,
            purpose=purpose,
            attempts=0,
            max_attempts=cls.MAX_ATTEMPTS,
            is_verified=False,
            is_used=False,
            expires_at=expires_at,
            created_at=now,
        )
        db.session.add(new_otp)

        try:
            db.session.commit()
        except Exception as e:
            db.session.rollback()
            logger.error(f"Failed to persist EmailOTP token: {e}")
            return False, "Failed to initialize verification. Please try again.", None, None

        # 7. Dispatch via active email provider (Gmail SMTP or Mock)
        sent_ok, err_msg = EmailService.send_otp_email(normalized, otp, purpose=purpose)

        if not sent_ok:
            # Clean up the newly created record if delivery failed
            db.session.delete(new_otp)
            try:
                db.session.commit()
            except Exception:
                db.session.rollback()
            return False, err_msg or "Failed to deliver email. Please try again.", None, None

        masked = EmailService.mask_email(normalized)

        # Expose dev_code only in debug/test mode when using mock provider
        is_debug_or_test = current_app.config.get("DEBUG") or current_app.config.get("TESTING")
        provider = EmailService.get_provider()
        is_mock = isinstance(provider, MockEmailProvider)
        dev_code = otp if (is_debug_or_test and is_mock) else None

        return True, "Verification code sent to your email address.", masked, dev_code

    @classmethod
    def verify_otp(
        cls,
        email_input: str,
        candidate_otp: str,
        purpose: str = "signup"
    ) -> Tuple[bool, str]:
        """
        Verify candidate OTP against persistent database hash.
        Validates:
        - Email normalization
        - Existence of active OTP
        - Expiration (5 min)
        - Max attempt lockout (5 tries)
        - Secret digest equality
        - Replay / Reuse prevention
        """
        normalized = cls.normalize_email(email_input)
        if not normalized:
            return False, "Invalid email address."

        clean_candidate = str(candidate_otp or "").strip()
        if not clean_candidate or not clean_candidate.isdigit() or len(clean_candidate) != 6:
            return False, "Please enter a valid 6-digit verification code."

        # Locate latest OTP record for this email and purpose
        otp_record = (
            EmailOTP.query.filter_by(email=normalized, purpose=purpose)
            .order_by(EmailOTP.id.desc())
            .first()
        )

        if not otp_record:
            return False, "No verification code requested for this email. Please request a new code."

        # Replay defense: verify not already used
        if otp_record.is_used:
            return False, "This verification code has already been used. Please request a new code."

        # Expiration check
        if otp_record.is_expired():
            otp_record.is_used = True
            db.session.commit()
            return False, "Verification code has expired. Please request a new code."

        # Max attempts / lockout check
        if otp_record.attempts >= otp_record.max_attempts:
            otp_record.is_used = True
            db.session.commit()
            return False, "Too many failed attempts. This code is locked. Please request a new code."

        # Cryptographic constant-time digest comparison
        secret_key = current_app.config.get("SECRET_KEY", "vitalis-secret-key")
        is_valid = otp_record.check_otp(clean_candidate, secret_key)

        if not is_valid:
            otp_record.attempts += 1
            remaining = otp_record.max_attempts - otp_record.attempts
            if remaining <= 0:
                otp_record.is_used = True
                db.session.commit()
                return False, "Too many failed attempts. This code is locked. Please request a new code."
            db.session.commit()
            return False, f"Incorrect verification code. {remaining} attempt(s) remaining."

        # Verification succeeded!
        otp_record.is_verified = True
        otp_record.verified_at = datetime.utcnow()
        db.session.commit()

        # Session tracking for frictionless multi-step form completion
        session["verified_signup_email"] = normalized
        session["verified_signup_at"] = time.time()

        return True, "Email verified successfully."

    @classmethod
    def is_email_verified_for_signup(cls, email_input: str) -> bool:
        """
        Authoritative server-side verification check.
        Inspects database to confirm that this email was verified via OTP within the last 15 minutes
        and has not already been consumed.
        """
        normalized = cls.normalize_email(email_input)
        if not normalized:
            return False

        # Session fast-path verification (must match normalized email)
        session_email = session.get("verified_signup_email")
        session_at = session.get("verified_signup_at", 0)
        now_ts = time.time()
        if session_email == normalized and (now_ts - session_at) < 900:
            # Also confirm active DB record exists
            db_record = (
                EmailOTP.query.filter_by(
                    email=normalized,
                    purpose="signup",
                    is_verified=True,
                    is_used=False
                )
                .order_by(EmailOTP.id.desc())
                .first()
            )
            if db_record and not db_record.is_expired():
                return True

        # Database check directly
        db_record = (
            EmailOTP.query.filter_by(
                email=normalized,
                purpose="signup",
                is_verified=True,
                is_used=False
            )
            .order_by(EmailOTP.id.desc())
            .first()
        )
        if db_record and not db_record.is_expired():
            return True

        return False

    @classmethod
    def consume_verification_for_signup(cls, email_input: str) -> bool:
        """
        Marks the verified OTP as consumed (is_used=True) upon successful account creation,
        preventing any reuse.
        """
        normalized = cls.normalize_email(email_input)
        if not normalized:
            return False

        record = (
            EmailOTP.query.filter_by(
                email=normalized,
                purpose="signup",
                is_verified=True,
                is_used=False
            )
            .order_by(EmailOTP.id.desc())
            .first()
        )
        if record:
            record.is_used = True
            db.session.commit()

        session.pop("verified_signup_email", None)
        session.pop("verified_signup_at", None)
        return True
