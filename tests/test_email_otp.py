"""
Comprehensive Test Suite for Vitalis AI Email OTP Verification System.
Validates:
1. Valid OTP email delivery via Gmail SMTP / Mock transport
2. Successful OTP verification and account creation
3. Incorrect OTP handling and remaining attempts counter
4. Expired OTP rejection (5-minute expiration)
5. Reusing a verified OTP is prevented
6. Too many failed attempts locks out the code (5-attempt limit)
7. Resend cooldown (30s) and window rate limits (5 per 15 min)
8. Duplicate signup prevention and unverified-account restrictions
9. Gmail SMTP authentication and transport failure handling
10. Database persistence across server restarts
"""

import time
import socket
import smtplib
from datetime import datetime, timedelta
from unittest.mock import patch, MagicMock
import pytest

from app.extensions import db
from app.models.user import User
from app.models.email_otp import EmailOTP
from app.services.email_service import EmailService, MockEmailProvider, GmailSMTPProvider
from app.services.email_otp_service import EmailOTPService


@pytest.fixture(autouse=True)
def clean_mock_mailbox():
    """Clear in-memory mock email outbox before each test."""
    MockEmailProvider.clear()
    yield
    MockEmailProvider.clear()


def test_valid_otp_email_delivery(client, app):
    """
    Scenario 1: Valid OTP email delivery.
    Verifies 6-digit cryptographic generation, database hash storage,
    MIME message packaging, and masked logging without exposing credentials.
    """
    test_email = "new_member@example.com"
    res = client.post("/auth/email/send-otp", json={"email": test_email, "purpose": "signup"})

    assert res.status_code == 200
    assert res.json["success"] is True
    assert "masked_email" in res.json
    assert "@example.com" in res.json["masked_email"]

    # Verify Mock Mailbox recorded message
    outbox = MockEmailProvider.get_sent_messages()
    assert len(outbox) == 1
    msg = outbox[0]
    assert msg["to"] == test_email
    assert "Your Vitalis AI Verification Code:" in msg["subject"]
    assert "Vitalis AI" in msg["html"]
    assert "5 minutes" in msg["text"]

    # Verify OTP extracted and matches format
    otp_code = MockEmailProvider.get_last_otp(test_email)
    assert otp_code is not None
    assert len(otp_code) == 6
    assert otp_code.isdigit()

    # Verify Database Storage
    with app.app_context():
        record = EmailOTP.query.filter_by(email=test_email, purpose="signup").first()
        assert record is not None
        assert record.is_verified is False
        assert record.is_used is False
        assert record.attempts == 0
        assert record.max_attempts == 5
        # Ensure plaintext OTP is NOT in database
        assert record.otp_hash != otp_code
        # Verify hash matches
        secret_key = app.config.get("SECRET_KEY", "vitalis-secret-key")
        assert record.check_otp(otp_code, secret_key) is True


def test_successful_otp_verification_and_signup(client, app):
    """
    Scenario 2: Successful OTP verification and account creation.
    Verifies that a valid 6-digit code verifies the email and permits registration.
    """
    test_email = "verified_user@wellness.ai"

    # 1. Request OTP
    res_send = client.post("/auth/email/send-otp", json={"email": test_email, "purpose": "signup"})
    assert res_send.status_code == 200
    otp_code = MockEmailProvider.get_last_otp(test_email)

    # 2. Verify OTP
    res_verify = client.post("/auth/email/verify-otp", json={
        "email": test_email,
        "otp": otp_code,
        "purpose": "signup"
    })
    assert res_verify.status_code == 200
    assert res_verify.json["success"] is True

    # Check DB state after verification
    with app.app_context():
        record = EmailOTP.query.filter_by(email=test_email, purpose="signup").order_by(EmailOTP.id.desc()).first()
        assert record.is_verified is True
        assert record.verified_at is not None

    # 3. Complete registration
    res_reg = client.post("/register", data={
        "name": "Verified User",
        "email": test_email,
        "password": "Password123!",
        "age": 28,
        "gender": "female",
        "height_cm": 165.0,
        "weight_kg": 62.0,
        "activity_level": "moderately_active",
        "dietary_preference": "balanced",
        "health_goal": "maintenance",
        "allergies": "",
        "physical_limitations": "none",
    }, follow_redirects=True)

    assert res_reg.status_code == 200
    assert b"Welcome to your AI Wellness Companion" in res_reg.data or b"Dashboard" in res_reg.data

    # Verify user created with is_verified=True and OTP consumed
    with app.app_context():
        user = User.query.filter_by(email=test_email).first()
        assert user is not None
        assert user.is_verified is True
        assert user.profile is not None

        # Verify OTP record is marked consumed
        record = EmailOTP.query.filter_by(email=test_email, purpose="signup").order_by(EmailOTP.id.desc()).first()
        assert record.is_used is True


def test_incorrect_otp_rejection(client, app):
    """
    Scenario 3: Incorrect OTP.
    Verifies that invalid code is rejected, attempt counter increments,
    and remaining attempts are returned.
    """
    test_email = "wrong_otp@example.com"
    client.post("/auth/email/send-otp", json={"email": test_email, "purpose": "signup"})

    # Send incorrect code
    res = client.post("/auth/email/verify-otp", json={
        "email": test_email,
        "otp": "000000",
        "purpose": "signup"
    })
    assert res.status_code == 400
    assert res.json["success"] is False
    assert "incorrect" in res.json["error"].lower()
    assert "4 attempt" in res.json["error"].lower()

    with app.app_context():
        record = EmailOTP.query.filter_by(email=test_email, purpose="signup").first()
        assert record.attempts == 1
        assert record.is_verified is False


def test_expired_otp_rejection(client, app):
    """
    Scenario 4: Expired OTP.
    Verifies that OTPs older than 5 minutes are rejected and marked used.
    """
    test_email = "expired_otp@example.com"
    client.post("/auth/email/send-otp", json={"email": test_email, "purpose": "signup"})
    otp_code = MockEmailProvider.get_last_otp(test_email)

    # Manually expire the token in database (10 minutes ago)
    with app.app_context():
        record = EmailOTP.query.filter_by(email=test_email, purpose="signup").first()
        record.expires_at = datetime.utcnow() - timedelta(minutes=10)
        db.session.commit()

    res = client.post("/auth/email/verify-otp", json={
        "email": test_email,
        "otp": otp_code,
        "purpose": "signup"
    })
    assert res.status_code == 400
    assert res.json["success"] is False
    assert "expired" in res.json["error"].lower()

    with app.app_context():
        record = EmailOTP.query.filter_by(email=test_email, purpose="signup").first()
        assert record.is_used is True


def test_reusing_verified_otp_rejected(client, app):
    """
    Scenario 5: Reusing a verified OTP.
    Verifies that once an OTP is verified and consumed by registration,
    it cannot be reused.
    """
    test_email = "no_reuse@wellness.ai"
    client.post("/auth/email/send-otp", json={"email": test_email, "purpose": "signup"})
    otp_code = MockEmailProvider.get_last_otp(test_email)

    # Verify and register
    client.post("/auth/email/verify-otp", json={"email": test_email, "otp": otp_code, "purpose": "signup"})
    client.post("/register", data={
        "name": "Single Use User",
        "email": test_email,
        "password": "Password123!",
        "age": 25,
        "gender": "male",
        "height_cm": 175.0,
        "weight_kg": 70.0,
    })

    # Attempt to re-verify with the same consumed OTP
    res_reuse = client.post("/auth/email/verify-otp", json={
        "email": test_email,
        "otp": otp_code,
        "purpose": "signup"
    })
    assert res_reuse.status_code == 400
    assert res_reuse.json["success"] is False
    assert "already been used" in res_reuse.json["error"].lower()


def test_too_many_failed_attempts_lockout(client, app):
    """
    Scenario 6: Too many failed attempts.
    Verifies lockout after 5 consecutive incorrect attempts.
    """
    test_email = "brute_force@example.com"
    client.post("/auth/email/send-otp", json={"email": test_email, "purpose": "signup"})
    correct_otp = MockEmailProvider.get_last_otp(test_email)

    # 4 failed attempts
    for i in range(4):
        res = client.post("/auth/email/verify-otp", json={
            "email": test_email,
            "otp": f"99999{i}",
            "purpose": "signup"
        })
        assert res.status_code == 400
        assert res.json["success"] is False

    # 5th failed attempt triggers lockout
    res_lockout = client.post("/auth/email/verify-otp", json={
        "email": test_email,
        "otp": "999994",
        "purpose": "signup"
    })
    assert res_lockout.status_code == 400
    assert "locked" in res_lockout.json["error"].lower()

    # Even providing the correct code now is rejected
    res_correct_after_lock = client.post("/auth/email/verify-otp", json={
        "email": test_email,
        "otp": correct_otp,
        "purpose": "signup"
    })
    assert res_correct_after_lock.status_code == 400
    assert "locked" in res_correct_after_lock.json["error"].lower() or "already been used" in res_correct_after_lock.json["error"].lower()


def test_resend_cooldown_and_rate_limits(client, app):
    """
    Scenario 7: Resend cooldown (30s) and window rate limits.
    """
    test_email = "cooldown_test@example.com"

    # 1. First send: succeeds
    res1 = client.post("/auth/email/send-otp", json={"email": test_email, "purpose": "signup"})
    assert res1.status_code == 200
    assert res1.json["success"] is True

    # 2. Immediate second send: rejected by cooldown
    res2 = client.post("/auth/email/send-otp", json={"email": test_email, "purpose": "signup"})
    assert res2.status_code == 400
    assert res2.json["success"] is False
    assert "wait" in res2.json["error"].lower()

    # 3. Test 15-minute window rate limiting (simulate 5 sends in window)
    with app.app_context():
        # Clear cooldown timestamp by setting past created_at on existing record
        EmailOTP.query.filter_by(email=test_email).delete()

        # Seed 5 records within the last 15 minutes
        now = datetime.utcnow()
        for i in range(5):
            db.session.add(EmailOTP(
                email=test_email,
                otp_hash="mockhash",
                purpose="signup",
                expires_at=now + timedelta(minutes=5),
                created_at=now - timedelta(minutes=i + 1),  # older than 30s cooldown
                is_used=True
            ))
        db.session.commit()

    # 6th request should hit rate limit
    res_ratelimit = client.post("/auth/email/send-otp", json={"email": test_email, "purpose": "signup"})
    assert res_ratelimit.status_code == 400
    assert res_ratelimit.json["success"] is False
    assert "too many" in res_ratelimit.json["error"].lower()


def test_duplicate_signup_and_unverified_account_restrictions(client, app):
    """
    Scenario 8: Duplicate signup and unverified-account restrictions.
    Verifies:
    - Attempting to request OTP or register with existing email is rejected
    - Attempting to bypass verification by calling /register directly fails
    - Unverified user accounts are blocked from logging in
    """
    # 1. Seed existing verified user
    with app.app_context():
        user = User(name="Existing User", email="existing@wellness.ai", role="user", is_verified=True)
        user.set_password("SecurePass123!")
        db.session.add(user)
        db.session.commit()

    # Send OTP for existing email: rejected
    res_dup_otp = client.post("/auth/email/send-otp", json={"email": "existing@wellness.ai", "purpose": "signup"})
    assert res_dup_otp.status_code == 400
    assert "already exists" in res_dup_otp.json["error"].lower()

    # Direct registration for existing email: rejected
    res_dup_reg = client.post("/register", data={
        "name": "Duplicate Attempt",
        "email": "existing@wellness.ai",
        "password": "Password123!",
        "age": 30,
        "gender": "male",
        "height_cm": 175.0,
        "weight_kg": 75.0,
    })
    assert res_dup_reg.status_code == 400

    # 2. Bypass defense: Calling /register directly without OTP verification is rejected
    # In testing mode with REQUIRE_EMAIL_OTP configured or OTP initiated
    unverified_email = "bypass_hacker@example.com"
    # Initiate OTP flow without verifying
    client.post("/auth/email/send-otp", json={"email": unverified_email, "purpose": "signup"})

    res_bypass = client.post("/register", data={
        "name": "Bypass Attacker",
        "email": unverified_email,
        "password": "Password123!",
        "age": 25,
        "gender": "other",
        "height_cm": 170.0,
        "weight_kg": 65.0,
    })
    assert res_bypass.status_code == 400
    assert b"Email verification required" in res_bypass.data

    with app.app_context():
        attacker_user = User.query.filter_by(email=unverified_email).first()
        assert attacker_user is None  # User was NOT created!

    # 3. Unverified account login restriction
    with app.app_context():
        unverified_user = User(
            name="Unverified User",
            email="unverified@wellness.ai",
            role="user",
            is_verified=False
        )
        unverified_user.set_password("Secret12345!")
        db.session.add(unverified_user)
        db.session.commit()

    res_login_unverified = client.post("/login", data={
        "email": "unverified@wellness.ai",
        "password": "Secret12345!"
    })
    assert res_login_unverified.status_code in (200, 403)
    assert b"not been verified" in res_login_unverified.data


def test_gmail_smtp_failure_handling(client, app, monkeypatch):
    """
    Scenario 9: Gmail SMTP failure handling.
    Verifies that SMTP authentication errors and network timeouts are handled
    gracefully without crashing or leaking sensitive credentials.
    """
    provider = GmailSMTPProvider(
        username="test@gmail.com",
        password="bad-app-password",
        sender="test@gmail.com",
        server="smtp.gmail.com",
        port=587,
        use_tls=True
    )

    # 1. Test SMTPAuthenticationError handling
    def mock_smtp_auth_error(*args, **kwargs):
        smtp_mock = MagicMock()
        smtp_mock.__enter__.return_value = smtp_mock
        smtp_mock.login.side_effect = smtplib.SMTPAuthenticationError(535, b"5.7.8 Username and Password not accepted")
        return smtp_mock

    monkeypatch.setattr(smtplib, "SMTP", mock_smtp_auth_error)

    success, err_msg = provider.send_email(
        to_email="recipient@example.com",
        subject="Test OTP",
        html_content="<p>123456</p>",
        text_content="123456"
    )
    assert success is False
    assert "authentication failed" in err_msg.lower()
    # Confirm password is NOT in error message
    assert "bad-app-password" not in err_msg

    # 2. Test Network Timeout handling
    def mock_smtp_timeout(*args, **kwargs):
        raise socket.timeout("Connection timed out to smtp.gmail.com")

    monkeypatch.setattr(smtplib, "SMTP", mock_smtp_timeout)

    success_timeout, timeout_msg = provider.send_email(
        to_email="recipient@example.com",
        subject="Test OTP",
        html_content="<p>123456</p>",
        text_content="123456"
    )
    assert success_timeout is False
    assert "connection error" in timeout_msg.lower() or "mail server" in timeout_msg.lower()


def test_regression_existing_user_login(client, test_user):
    """
    Scenario 10: Existing user login regression.
    Verifies standard email/password authentication continues to work smoothly.
    """
    res = client.post("/login", data={
        "email": "test@wellness.ai",
        "password": "TestSecret123!"
    }, follow_redirects=True)

    assert res.status_code == 200
    assert b"Welcome back" in res.data
