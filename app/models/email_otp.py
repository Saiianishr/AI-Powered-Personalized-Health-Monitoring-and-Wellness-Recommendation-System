from datetime import datetime
import secrets
import hashlib
from app.extensions import db


class EmailOTP(db.Model):
    """
    Database-backed model for secure Email One-Time Password (OTP) verification.
    Stores cryptographically hashed OTP tokens, expiration times, rate-limiting
    attempt counters, and purpose tracking across server restarts.
    """
    __tablename__ = "email_otps"

    id = db.Column(db.Integer, primary_key=True)
    email = db.Column(db.String(120), nullable=False, index=True)
    otp_hash = db.Column(db.String(255), nullable=False)
    purpose = db.Column(db.String(50), nullable=False, default="signup")
    attempts = db.Column(db.Integer, nullable=False, default=0)
    max_attempts = db.Column(db.Integer, nullable=False, default=5)
    is_verified = db.Column(db.Boolean, nullable=False, default=False)
    is_used = db.Column(db.Boolean, nullable=False, default=False)
    expires_at = db.Column(db.DateTime, nullable=False)
    verified_at = db.Column(db.DateTime, nullable=True)
    created_at = db.Column(db.DateTime, nullable=False, default=datetime.utcnow)

    @classmethod
    def hash_otp(cls, email: str, otp: str, secret_key: str) -> str:
        """
        Derive cryptographic SHA-256 hash using normalized email, candidate OTP,
        and application secret key as salt. Plaintext OTPs are never stored.
        """
        salt = secret_key or "vitalis-default-secret-salt"
        normalized_email = (email or "").strip().lower()
        clean_otp = str(otp).strip()
        payload = f"{normalized_email}:{clean_otp}:{salt}".encode("utf-8")
        return hashlib.sha256(payload).hexdigest()

    def check_otp(self, candidate_otp: str, secret_key: str) -> bool:
        """
        Validate candidate OTP against stored hash using constant-time digest comparison
        to eliminate timing attacks.
        """
        expected_hash = self.hash_otp(self.email, candidate_otp, secret_key)
        return secrets.compare_digest(self.otp_hash, expected_hash)

    def is_expired(self) -> bool:
        """Returns True if the OTP token has passed its 5-minute lifetime."""
        return datetime.utcnow() > self.expires_at

    def to_dict(self) -> dict:
        return {
            "id": self.id,
            "email": self.email,
            "purpose": self.purpose,
            "attempts": self.attempts,
            "max_attempts": self.max_attempts,
            "is_verified": self.is_verified,
            "is_used": self.is_used,
            "expires_at": self.expires_at.isoformat() if self.expires_at else None,
            "verified_at": self.verified_at.isoformat() if self.verified_at else None,
            "created_at": self.created_at.isoformat() if self.created_at else None,
        }
