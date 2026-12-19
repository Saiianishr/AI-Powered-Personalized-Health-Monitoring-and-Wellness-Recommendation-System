import os
from pathlib import Path
from dotenv import load_dotenv

# Load .env file
BASE_DIR = Path(__file__).resolve().parent
load_dotenv(BASE_DIR / ".env")


class Config:
    """Base configuration class."""
    SECRET_KEY = os.getenv("SECRET_KEY", "fallback-insecure-key-change-me")
    FLASK_ENV = os.getenv("FLASK_ENV", "production")
    DEBUG = os.getenv("DEBUG", "False").lower() in ("true", "1", "yes")

    # Base paths
    BASE_DIR = BASE_DIR
    IS_VERCEL = bool(os.environ.get("VERCEL") or os.environ.get("VERCEL_ENV"))
    SERVERLESS_DIR = Path("/tmp/vitalis")
    DATA_DIR = SERVERLESS_DIR / "data" if IS_VERCEL else BASE_DIR / os.getenv("DATA_DIR", "data")
    MODEL_DIR = SERVERLESS_DIR / "models" if IS_VERCEL else BASE_DIR / os.getenv("MODEL_DIR", "models/production")
    REGISTRY_PATH = (
        SERVERLESS_DIR / "models" / "model_registry.json"
        if IS_VERCEL
        else BASE_DIR / os.getenv("REGISTRY_PATH", "models/model_registry.json")
    )
    LOG_DIR = SERVERLESS_DIR / "logs" if IS_VERCEL else BASE_DIR / "logs"

    # SQLite on Vercel is ephemeral under /tmp; use DATABASE_URL for persistent storage.
    _raw_db_url = os.getenv("DATABASE_URL")
    if IS_VERCEL and _raw_db_url and _raw_db_url.lower().startswith("sqlite:"):
        SQLALCHEMY_DATABASE_URI = "sqlite:////tmp/vitalis/wellness.db"
    elif _raw_db_url and _raw_db_url != "sqlite:///wellness.db":
        if _raw_db_url.startswith("postgres://"):
            _raw_db_url = _raw_db_url.replace("postgres://", "postgresql://", 1)
        SQLALCHEMY_DATABASE_URI = _raw_db_url
    else:
        instance_db = (
            Path("/tmp/vitalis/wellness.db")
            if IS_VERCEL
            else BASE_DIR / "instance" / "wellness.db"
        )
        SQLALCHEMY_DATABASE_URI = f"sqlite:///{instance_db.as_posix()}"

    SQLALCHEMY_TRACK_MODIFICATIONS = False
    SQLALCHEMY_ENGINE_OPTIONS = {
        "pool_recycle": 280,
        "pool_pre_ping": True,
    }

    # Public Base URL (Canonical external URL for OAuth callbacks and links)
    VITALIS_PUBLIC_BASE_URL = (
        os.getenv("VITALIS_PUBLIC_BASE_URL", "").strip().rstrip("/")
        or (
            f"https://{os.getenv('VERCEL_URL', '').strip().rstrip('/')}"
            if IS_VERCEL and os.getenv("VERCEL_URL", "").strip()
            else ""
        )
    )

    # Google Authentication
    GOOGLE_CLIENT_ID = os.getenv("GOOGLE_CLIENT_ID", "").strip()
    GOOGLE_CLIENT_SECRET = os.getenv("GOOGLE_CLIENT_SECRET", "").strip()
    GOOGLE_REDIRECT_URI = os.getenv("GOOGLE_REDIRECT_URI", "").strip()
    GOOGLE_OAUTH_CONFIGURED = bool(os.getenv("GOOGLE_CLIENT_ID", "").strip() and os.getenv("GOOGLE_CLIENT_SECRET", "").strip())

    # Apple Authentication (Sign in with Apple)
    APPLE_CLIENT_ID = os.getenv("APPLE_CLIENT_ID", "").strip()
    APPLE_TEAM_ID = os.getenv("APPLE_TEAM_ID", "").strip()
    APPLE_KEY_ID = os.getenv("APPLE_KEY_ID", "").strip()
    APPLE_PRIVATE_KEY = os.getenv("APPLE_PRIVATE_KEY", "").strip()
    APPLE_REDIRECT_URI = os.getenv("APPLE_REDIRECT_URI", "").strip()
    APPLE_OAUTH_CONFIGURED = bool(
        os.getenv("APPLE_CLIENT_ID", "").strip()
        and os.getenv("APPLE_TEAM_ID", "").strip()
        and os.getenv("APPLE_KEY_ID", "").strip()
        and os.getenv("APPLE_PRIVATE_KEY", "").strip()
    )

    # Reverse Proxy / ProxyFix settings (for production deployments behind Nginx, Cloudflare, AWS, Render)
    ENABLE_PROXY_FIX = os.getenv("ENABLE_PROXY_FIX", "False").lower() in ("true", "1", "yes")
    PROXY_FIX_X_FOR = int(os.getenv("PROXY_FIX_X_FOR", "1"))
    PROXY_FIX_X_PROTO = int(os.getenv("PROXY_FIX_X_PROTO", "1"))
    PROXY_FIX_X_HOST = int(os.getenv("PROXY_FIX_X_HOST", "1"))
    PROXY_FIX_X_PORT = int(os.getenv("PROXY_FIX_X_PORT", "1"))
    PROXY_FIX_X_PREFIX = int(os.getenv("PROXY_FIX_X_PREFIX", "1"))

    # Phone & SMS / OTP Authentication
    SMS_PROVIDER = os.getenv("SMS_PROVIDER", "mock").lower().strip()
    TWILIO_ACCOUNT_SID = os.getenv("TWILIO_ACCOUNT_SID", "").strip()
    TWILIO_AUTH_TOKEN = os.getenv("TWILIO_AUTH_TOKEN", "").strip()
    TWILIO_PHONE_NUMBER = os.getenv("TWILIO_PHONE_NUMBER", "").strip()
    TWILIO_CONFIGURED = bool(
        os.getenv("TWILIO_ACCOUNT_SID", "").strip()
        and os.getenv("TWILIO_AUTH_TOKEN", "").strip()
        and os.getenv("TWILIO_PHONE_NUMBER", "").strip()
    )

    # Gmail SMTP & Email OTP Authentication
    MAIL_SERVER = os.getenv("MAIL_SERVER", "smtp.gmail.com").strip()
    MAIL_PORT = int(os.getenv("MAIL_PORT", "587"))
    MAIL_USE_TLS = os.getenv("MAIL_USE_TLS", "True").lower() in ("true", "1", "yes")
    MAIL_USE_SSL = os.getenv("MAIL_USE_SSL", "False").lower() in ("true", "1", "yes")
    MAIL_USERNAME = os.getenv("MAIL_USERNAME", "").strip()
    MAIL_PASSWORD = os.getenv("MAIL_PASSWORD", "").strip()
    MAIL_DEFAULT_SENDER = os.getenv("MAIL_DEFAULT_SENDER", "").strip() or os.getenv("MAIL_USERNAME", "").strip()
    MAIL_CONFIGURED = bool(
        os.getenv("MAIL_USERNAME", "").strip()
        and os.getenv("MAIL_PASSWORD", "").strip()
    )
    REQUIRE_EMAIL_OTP = os.getenv("REQUIRE_EMAIL_OTP", "True").lower() in ("true", "1", "yes")

    # Firebase Web & Admin Authentication
    FIREBASE_API_KEY = os.getenv("FIREBASE_API_KEY", "").strip()
    FIREBASE_AUTH_DOMAIN = os.getenv("FIREBASE_AUTH_DOMAIN", "").strip()
    FIREBASE_PROJECT_ID = os.getenv("FIREBASE_PROJECT_ID", "").strip()
    FIREBASE_STORAGE_BUCKET = os.getenv("FIREBASE_STORAGE_BUCKET", "").strip()
    FIREBASE_MESSAGING_SENDER_ID = os.getenv("FIREBASE_MESSAGING_SENDER_ID", "").strip()
    FIREBASE_APP_ID = os.getenv("FIREBASE_APP_ID", "").strip()
    FIREBASE_ADMIN_CREDENTIALS = os.getenv("FIREBASE_ADMIN_CREDENTIALS", "").strip()
    FIREBASE_CONFIGURED = bool(
        os.getenv("FIREBASE_API_KEY", "").strip()
        and os.getenv("FIREBASE_PROJECT_ID", "").strip()
    )

    # Session & Security
    SESSION_COOKIE_HTTPONLY = True
    SESSION_COOKIE_SAMESITE = "Lax"
    SESSION_COOKIE_SECURE = False  # Set to True when HTTPS is enabled in production
    PERMANENT_SESSION_LIFETIME = 86400 * 7  # 7 days

    # Wellness Score Component Weights
    WEIGHT_ACTIVITY = float(os.getenv("WEIGHT_ACTIVITY", "0.25"))
    WEIGHT_HYDRATION = float(os.getenv("WEIGHT_HYDRATION", "0.20"))
    WEIGHT_SLEEP = float(os.getenv("WEIGHT_SLEEP", "0.20"))
    WEIGHT_TASKS = float(os.getenv("WEIGHT_TASKS", "0.20"))
    WEIGHT_CONSISTENCY = float(os.getenv("WEIGHT_CONSISTENCY", "0.15"))

    # Anomaly Detection
    ENABLE_ANOMALY_DETECTION = os.getenv("ENABLE_ANOMALY_DETECTION", "True").lower() in ("true", "1")

    # YouTube Recipe Integration
    YOUTUBE_API_KEY = os.getenv("YOUTUBE_API_KEY", "").strip()

    # Timezone Configuration (India / Asia-Kolkata by default)
    USER_TIMEZONE = os.getenv("USER_TIMEZONE", "Asia/Kolkata")

    # Logging
    LOG_LEVEL = os.getenv("LOG_LEVEL", "INFO")


class DevelopmentConfig(Config):
    ENV = "development"
    DEBUG = True
    SESSION_COOKIE_SECURE = False
    # Local default base URL if not explicitly specified in environment
    VITALIS_PUBLIC_BASE_URL = os.getenv("VITALIS_PUBLIC_BASE_URL", "http://127.0.0.1:5000").strip().rstrip("/") or "http://127.0.0.1:5000"


class ProductionConfig(Config):
    ENV = "production"
    FLASK_ENV = "production"
    DEBUG = False
    SESSION_COOKIE_SECURE = True
    # In production, VITALIS_PUBLIC_BASE_URL is mandatory and must use HTTPS
    VITALIS_PUBLIC_BASE_URL = os.getenv("VITALIS_PUBLIC_BASE_URL", "").strip().rstrip("/")


class TestingConfig(Config):
    ENV = "testing"
    TESTING = True
    DEBUG = True
    SQLALCHEMY_DATABASE_URI = "sqlite:///:memory:"
    WTF_CSRF_ENABLED = False
    SECRET_KEY = "test-secret-key-12345"
    MODEL_DIR = BASE_DIR / "models" / "test_production"
    VITALIS_PUBLIC_BASE_URL = "http://127.0.0.1:5000"
    GOOGLE_REDIRECT_URI = "http://127.0.0.1:5000/auth/google/callback"
    USER_TIMEZONE = "UTC"
    MAIL_CONFIGURED = False
    REQUIRE_EMAIL_OTP = False
    MAIL_USERNAME = "test@wellness.ai"
    MAIL_PASSWORD = "mock-app-password"
    MAIL_DEFAULT_SENDER = "test@wellness.ai"
    FIREBASE_CONFIGURED = False
    FIREBASE_API_KEY = "test-api-key"
    FIREBASE_PROJECT_ID = "test-project"


config_by_name = {
    "development": DevelopmentConfig,
    "production": ProductionConfig,
    "testing": TestingConfig,
    "default": DevelopmentConfig,
}


def get_google_redirect_uri(base_url: str = None) -> str:
    """
    Centralized canonical Google OAuth redirect URI helper.
    Derives canonical callback URL:
    1. If explicit base_url passed, normalize and use it.
    2. If in active request context with saved session redirect_uri, use it for exact match.
    3. If accessed via an external forwarded tunnel / host (e.g. VS Code devtunnels, ngrok, reverse proxy)
       and the configured base URL is localhost/127.0.0.1 or empty, dynamically adapt to the reachable external host
       so mobile phones and remote devices are never stranded on an unreachable 127.0.0.1.
    4. If VITALIS_PUBLIC_BASE_URL is configured (or in production), use it.
    5. Fallback to http://127.0.0.1:5000/auth/google/callback.
    """
    if base_url:
        return f"{base_url.strip().rstrip('/')}/auth/google/callback"

    # Attempt to read from active Flask context
    try:
        from flask import current_app, request, has_request_context, session

        # If inside request and callback has saved redirect_uri from login, use it for exact match
        if has_request_context() and session and session.get("google_oauth_redirect_uri"):
            return session.get("google_oauth_redirect_uri")

        if current_app:
            cfg = current_app.config
            public_base = (cfg.get("VITALIS_PUBLIC_BASE_URL") or "").strip().rstrip("/")
            is_prod = (
                cfg.get("ENV") == "production"
                or (not cfg.get("DEBUG") and not cfg.get("TESTING") and cfg.get("FLASK_ENV") == "production")
            )

            # In production, explicit HTTPS public base URL is strictly enforced
            if is_prod:
                if not public_base:
                    raise ValueError(
                        "Production configuration error: VITALIS_PUBLIC_BASE_URL must be configured with HTTPS in production."
                    )
                return f"{public_base}/auth/google/callback"

            # In development / testing:
            # Check if accessed via external host/tunnel (e.g. VS Code Port Forwarding devtunnels.ms, ngrok, LAN)
            if has_request_context():
                forwarded_host = request.headers.get("X-Forwarded-Host")
                forwarded_proto = request.headers.get("X-Forwarded-Proto")

                req_host = (forwarded_host.split(",")[0].strip() if forwarded_host else request.host)
                req_proto = (forwarded_proto.split(",")[0].strip() if forwarded_proto else request.scheme) or "http"

                is_local_base = (not public_base) or ("127.0.0.1" in public_base) or ("localhost" in public_base)
                is_external_req = req_host and ("127.0.0.1" not in req_host) and ("localhost" not in req_host)

                if is_local_base and is_external_req:
                    return f"{req_proto}://{req_host}/auth/google/callback"

            # If public_base is set and non-local, or request is local
            if public_base:
                return f"{public_base}/auth/google/callback"

            explicit = (cfg.get("GOOGLE_REDIRECT_URI") or "").strip()
            if explicit:
                return explicit
    except (ImportError, RuntimeError):
        pass

    env_base = os.getenv("VITALIS_PUBLIC_BASE_URL", "").strip().rstrip("/")
    if env_base:
        return f"{env_base}/auth/google/callback"

    env_explicit = os.getenv("GOOGLE_REDIRECT_URI", "").strip()
    if env_explicit:
        return env_explicit

    return "http://127.0.0.1:5000/auth/google/callback"


def validate_oauth_config(cfg) -> None:
    """
    Validate environment-aware OAuth and public base URL configuration.

    In production:
    - VITALIS_PUBLIC_BASE_URL is mandatory and cannot be empty.
    - VITALIS_PUBLIC_BASE_URL must use https:// scheme.
    - Cannot use 0.0.0.0 (listen address is not an externally accessible URL).

    In development / testing:
    - HTTP and localhost / 127.0.0.1 or local network IPs are allowed.
    """
    if isinstance(cfg, dict):
        env = cfg.get("ENV") or cfg.get("FLASK_ENV")
        is_prod = (env == "production" or cfg.get("CONFIG_NAME") == "production") and not cfg.get("DEBUG") and not cfg.get("TESTING")
        base_url = cfg.get("VITALIS_PUBLIC_BASE_URL", "")
    else:
        env = getattr(cfg, "ENV", getattr(cfg, "FLASK_ENV", "development"))
        config_name = getattr(cfg, "CONFIG_NAME", "")
        is_prod = (env == "production" or config_name == "production") and not getattr(cfg, "DEBUG", False) and not getattr(cfg, "TESTING", False)
        base_url = getattr(cfg, "VITALIS_PUBLIC_BASE_URL", "")

    if is_prod:
        if not base_url or not str(base_url).strip():
            if os.environ.get("VERCEL") or os.environ.get("VERCEL_ENV"):
                return
            raise ValueError(
                "Production configuration error: VITALIS_PUBLIC_BASE_URL is required in production and must not be empty. "
                "Example: VITALIS_PUBLIC_BASE_URL=https://vitalis.yourdomain.com"
            )
        base_url_str = str(base_url).strip().rstrip("/")
        if "0.0.0.0" in base_url_str:
            raise ValueError(
                "Production configuration error: VITALIS_PUBLIC_BASE_URL cannot use 0.0.0.0 (listen address is not a valid public URL)."
            )
        if not base_url_str.startswith("https://"):
            raise ValueError(
                f"Production configuration error: VITALIS_PUBLIC_BASE_URL must use HTTPS in production. "
                f"Received: '{base_url_str}'. Example: VITALIS_PUBLIC_BASE_URL=https://vitalis.yourdomain.com"
            )

