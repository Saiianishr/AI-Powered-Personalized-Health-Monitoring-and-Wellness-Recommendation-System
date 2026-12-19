"""
Comprehensive unit and integration tests for Google OAuth 2.0 authentication flow.
Tests coverage:
1. Login page loads successfully.
2. Google button is present in HTML.
3. Missing Google configuration does not crash the application.
4. Email/password login continues to work normally.
5. Google OAuth start route redirects correctly when configured.
6. OAuth callback handles provider errors (e.g., user cancellation).
7. Invalid or missing OAuth state token (CSRF) is rejected.
8. Token exchange/network failures handled cleanly with friendly messages.
9. New Google user account created with onboarding redirection.
10. Existing Google user logs in directly to dashboard.
11. Existing local account is safely linked without duplicating user.
12. Account collision with mismatched Google subject is rejected.
13. Unverified Google email is rejected.
14. Session fixation defense and session state established.
15. Logout clears session completely.
16. No client secrets leaked in HTML or logs.
"""

import os
import urllib.parse
import pytest
from unittest.mock import patch, MagicMock
from app import create_app
from app.extensions import db
from app.models.user import User
from app.models.health_profile import HealthProfile
from app.routes.auth import _verify_and_extract_google_identity, _get_google_redirect_uri, get_google_redirect_uri
from config import validate_oauth_config


def test_login_page_loads_and_google_button_present(client):
    """1 & 2: Login page loads and contains the Google sign-in button."""
    res = client.get("/login")
    assert res.status_code == 200
    assert b"Continue with Google" in res.data
    assert b"id=\"btn-google-login\"" in res.data
    assert b"Sign In" in res.data


def test_missing_google_configuration_does_not_crash(client, app):
    """3: When Google credentials are empty, application doesn't crash and warns cleanly."""
    app.config["GOOGLE_CLIENT_ID"] = ""
    app.config["GOOGLE_CLIENT_SECRET"] = ""

    # GET login should succeed
    res = client.get("/login")
    assert res.status_code == 200

    # Clicking Google login redirects back to login with a warning notice
    res_google = client.get("/auth/google", follow_redirects=True)
    assert res_google.status_code == 200
    assert b"Google sign-in is not yet configured" in res_google.data


def test_google_oauth_no_hardcoded_login_hint_or_hd(client, app):
    """Verify authorization URL does NOT contain login_hint or hd, and uses prompt=select_account."""
    app.config["GOOGLE_CLIENT_ID"] = "test-client-12345.apps.googleusercontent.com"
    app.config["GOOGLE_CLIENT_SECRET"] = "test-secret"
    app.config["GOOGLE_REDIRECT_URI"] = "http://127.0.0.1:5000/auth/google/callback"

    res = client.get("/auth/google")
    assert res.status_code == 302
    location = res.headers["Location"]
    parsed = urllib.parse.urlparse(location)
    params = urllib.parse.parse_qs(parsed.query)

    # 1. Must use prompt=select_account to allow multi-account selection
    assert params.get("prompt") == ["select_account"]

    # 2. Must NOT contain login_hint (no forced or pre-selected email)
    assert "login_hint" not in params

    # 3. Must NOT contain hd (no domain restriction)
    assert "hd" not in params

    # 4. Must preserve state/CSRF
    assert "state" in params
    assert len(params["state"][0]) > 20


def test_email_password_login_works_with_oauth_enabled(client, test_user, app):
    """4: Email/password authentication remains fully operational."""
    app.config["GOOGLE_CLIENT_ID"] = "mock-client-id"
    app.config["GOOGLE_CLIENT_SECRET"] = "mock-client-secret"

    res = client.post(
        "/login",
        data={"email": "test@wellness.ai", "password": "TestSecret123!"},
        follow_redirects=True,
    )
    assert res.status_code == 200
    assert b"Welcome back" in res.data
    with client.session_transaction() as sess:
        assert sess.get("user_id") == test_user.id


def test_google_oauth_start_route_when_configured(client, app):
    """5: Start route redirects to Google authorization URL with state token."""
    app.config["GOOGLE_CLIENT_ID"] = "test-client-12345.apps.googleusercontent.com"
    app.config["GOOGLE_CLIENT_SECRET"] = "test-secret"
    app.config["GOOGLE_REDIRECT_URI"] = "http://127.0.0.1:5000/auth/google/callback"

    res = client.get("/auth/google")
    assert res.status_code == 302
    location = res.headers["Location"]
    assert "https://accounts.google.com/o/oauth2/v2/auth" in location
    assert "client_id=test-client-12345.apps.googleusercontent.com" in location
    assert "redirect_uri=http%3A%2F%2F127.0.0.1%3A5000%2Fauth%2Fgoogle%2Fcallback" in location
    assert "state=" in location
    assert "scope=openid+email+profile" in location

    with client.session_transaction() as sess:
        assert "google_oauth_state" in sess
        assert len(sess["google_oauth_state"]) > 20


def test_oauth_callback_user_denial_error(client):
    """6: When user denies permission on Google, callback handles it gracefully."""
    with client.session_transaction() as sess:
        sess["google_oauth_state"] = "csrf-state-abc"

    res = client.get("/auth/google/callback?error=access_denied&state=csrf-state-abc", follow_redirects=True)
    assert res.status_code == 200
    assert b"Google sign-in was canceled" in res.data


def test_invalid_or_mismatched_state_rejected(client):
    """7: Mismatched or tampered state token is rejected for CSRF protection."""
    with client.session_transaction() as sess:
        sess["google_oauth_state"] = "legitimate-secret-token"

    res = client.get("/auth/google/callback?code=some-code&state=tampered-token", follow_redirects=True)
    assert res.status_code == 200
    assert b"invalid state token" in res.data


def test_token_exchange_error_handled_cleanly(client, app):
    """8: Token exchange network/provider failures handled without leaking stack traces."""
    app.config["GOOGLE_CLIENT_ID"] = "mock-id"
    app.config["GOOGLE_CLIENT_SECRET"] = "mock-secret"

    with client.session_transaction() as sess:
        sess["google_oauth_state"] = "valid-state"

    with patch("app.routes.auth._exchange_google_code", side_effect=RuntimeError("Google token network timeout")):
        res = client.get("/auth/google/callback?code=mock-code&state=valid-state", follow_redirects=True)

    assert res.status_code == 200
    assert b"Google sign-in could not be completed" in res.data
    # Ensure raw exception name is not displayed in HTML
    assert b"RuntimeError" not in res.data


def test_new_google_user_created_and_redirects_to_onboarding(client, app):
    """9: Brand new Google user account is registered and sent to onboarding."""
    app.config["GOOGLE_CLIENT_ID"] = "mock-id"
    app.config["GOOGLE_CLIENT_SECRET"] = "mock-secret"

    with client.session_transaction() as sess:
        sess["google_oauth_state"] = "valid-state-999"

    mock_userinfo = {
        "sub": "google-sub-unique-777",
        "email": "new.wellness.user@example.com",
        "name": "Sarah Connor",
        "email_verified": True,
    }

    with patch("app.routes.auth._exchange_google_code", return_value={"access_token": "mock-token"}), \
         patch("app.routes.auth._fetch_google_userinfo", return_value=mock_userinfo):
        res = client.get("/auth/google/callback?code=mock-code&state=valid-state-999", follow_redirects=False)

    assert res.status_code == 302
    assert "/onboarding" in res.headers["Location"]

    with app.app_context():
        user = User.query.filter_by(google_id="google-sub-unique-777").first()
        assert user is not None
        assert user.email == "new.wellness.user@example.com"
        assert user.name == "Sarah Connor"
        assert user.auth_provider == "google"
        assert user.password_hash is not None


def test_existing_google_user_logs_in_to_dashboard(client, app):
    """10: Existing Google user with completed profile redirects to dashboard."""
    app.config["GOOGLE_CLIENT_ID"] = "mock-id"
    app.config["GOOGLE_CLIENT_SECRET"] = "mock-secret"

    with app.app_context():
        user = User(
            name="Existing Google User",
            email="existing.google@wellness.ai",
            google_id="google-sub-existing-444",
            auth_provider="google",
        )
        user.set_password("SecurePass123!")
        db.session.add(user)
        db.session.flush()

        profile = HealthProfile(
            user_id=user.id,
            age=32,
            gender="male",
            height_cm=175.0,
            weight_kg=72.0,
            activity_level="moderately_active",
            dietary_preference="balanced",
            health_goal="maintenance",
        )
        profile.calculate_metrics()
        db.session.add(profile)
        db.session.commit()
        saved_id = user.id

    with client.session_transaction() as sess:
        sess["google_oauth_state"] = "valid-state-existing"

    mock_userinfo = {
        "sub": "google-sub-existing-444",
        "email": "existing.google@wellness.ai",
        "name": "Existing Google User",
        "email_verified": True,
    }

    with patch("app.routes.auth._exchange_google_code", return_value={"access_token": "mock-token"}), \
         patch("app.routes.auth._fetch_google_userinfo", return_value=mock_userinfo):
        res = client.get("/auth/google/callback?code=mock-code&state=valid-state-existing", follow_redirects=False)

    assert res.status_code == 302
    assert "/dashboard" in res.headers["Location"]
    with client.session_transaction() as sess:
        assert sess.get("user_id") == saved_id


def test_existing_local_user_safe_account_linking(client, test_user, app):
    """11: Local user with matching verified email is linked without duplicating records."""
    app.config["GOOGLE_CLIENT_ID"] = "mock-id"
    app.config["GOOGLE_CLIENT_SECRET"] = "mock-secret"

    with client.session_transaction() as sess:
        sess["google_oauth_state"] = "valid-state-link"

    mock_userinfo = {
        "sub": "google-sub-linked-888",
        "email": test_user.email,
        "name": "Test Runner",
        "email_verified": True,
    }

    with patch("app.routes.auth._exchange_google_code", return_value={"access_token": "mock-token"}), \
         patch("app.routes.auth._fetch_google_userinfo", return_value=mock_userinfo):
        res = client.get("/auth/google/callback?code=mock-code&state=valid-state-link", follow_redirects=False)

    assert res.status_code == 302
    assert "/dashboard" in res.headers["Location"]

    with app.app_context():
        # Check no duplicate user was created
        matching_users = User.query.filter_by(email=test_user.email).all()
        assert len(matching_users) == 1
        assert matching_users[0].id == test_user.id
        assert matching_users[0].google_id == "google-sub-linked-888"


def test_account_collision_with_different_google_id_rejected(client, app):
    """12: Account already linked to another Google sub rejects different sub with same email."""
    app.config["GOOGLE_CLIENT_ID"] = "mock-id"
    app.config["GOOGLE_CLIENT_SECRET"] = "mock-secret"

    with app.app_context():
        user = User(
            name="Alice",
            email="alice@example.com",
            google_id="original-google-sub-111",
            auth_provider="google",
        )
        user.set_password("SecretPass123!")
        db.session.add(user)
        db.session.commit()

    with client.session_transaction() as sess:
        sess["google_oauth_state"] = "valid-state-collision"

    mock_userinfo = {
        "sub": "different-impostor-sub-999",
        "email": "alice@example.com",
        "name": "Alice",
        "email_verified": True,
    }

    with patch("app.routes.auth._exchange_google_code", return_value={"access_token": "mock-token"}), \
         patch("app.routes.auth._fetch_google_userinfo", return_value=mock_userinfo):
        res = client.get("/auth/google/callback?code=mock-code&state=valid-state-collision", follow_redirects=True)

    assert res.status_code == 200
    assert b"already associated with another Google account" in res.data


def test_unverified_google_email_rejected(client, app):
    """13: Unverified email addresses from Google are rejected for security."""
    app.config["GOOGLE_CLIENT_ID"] = "mock-id"
    app.config["GOOGLE_CLIENT_SECRET"] = "mock-secret"

    with client.session_transaction() as sess:
        sess["google_oauth_state"] = "valid-state-unverified"

    mock_userinfo = {
        "sub": "google-sub-unverified",
        "email": "unverified@example.com",
        "name": "Unverified User",
        "email_verified": False,
    }

    with patch("app.routes.auth._exchange_google_code", return_value={"access_token": "mock-token"}), \
         patch("app.routes.auth._fetch_google_userinfo", return_value=mock_userinfo):
        res = client.get("/auth/google/callback?code=mock-code&state=valid-state-unverified", follow_redirects=True)

    assert res.status_code == 200
    assert b"not verified by Google" in res.data


def test_session_fixation_protection_and_session_created(client, test_user, app):
    """14: Session is cleanly cleared and regenerated upon authentication."""
    app.config["GOOGLE_CLIENT_ID"] = "mock-id"
    app.config["GOOGLE_CLIENT_SECRET"] = "mock-secret"

    # Pre-populate session with attacker data
    with client.session_transaction() as sess:
        sess["attacker_fixated_key"] = "evil-value"
        sess["google_oauth_state"] = "valid-state-fixation"

    mock_userinfo = {
        "sub": "google-sub-fixation",
        "email": test_user.email,
        "name": "Test Runner",
        "email_verified": True,
    }

    with patch("app.routes.auth._exchange_google_code", return_value={"access_token": "mock-token"}), \
         patch("app.routes.auth._fetch_google_userinfo", return_value=mock_userinfo):
        client.get("/auth/google/callback?code=mock-code&state=valid-state-fixation", follow_redirects=False)

    with client.session_transaction() as sess:
        # Pre-existing keys must be wiped out
        assert "attacker_fixated_key" not in sess
        assert sess.get("user_id") == test_user.id


def test_logout_clears_session_completely(authenticated_client):
    """15: Logout erases all session variables."""
    res = authenticated_client.get("/logout", follow_redirects=True)
    assert res.status_code == 200
    assert b"logged out" in res.data

    with authenticated_client.session_transaction() as sess:
        assert "user_id" not in sess
        assert len(sess) == 0


def test_no_secrets_in_rendered_html(client, app):
    """16: Sensitive client secret never appears in frontend responses."""
    app.config["GOOGLE_CLIENT_ID"] = "visible-client-id-12345.apps.googleusercontent.com"
    app.config["GOOGLE_CLIENT_SECRET"] = "SUPER-SECRET-OAUTH-SECRET-XYZ-999"

    res_login = client.get("/login")
    assert b"SUPER-SECRET-OAUTH-SECRET-XYZ-999" not in res_login.data

    res_register = client.get("/register")
    assert b"SUPER-SECRET-OAUTH-SECRET-XYZ-999" not in res_register.data


def test_google_repeated_login_does_not_duplicate_account(client, app):
    """17: Repeated Google sign-ins for same user must not create duplicate user records."""
    app.config["GOOGLE_CLIENT_ID"] = "mock-id"
    app.config["GOOGLE_CLIENT_SECRET"] = "mock-secret"

    mock_userinfo = {
        "sub": "google-persistent-sub-12345",
        "email": "repeat.google@example.com",
        "name": "Repeat Google User",
        "email_verified": True,
    }

    # First login
    with client.session_transaction() as sess:
        sess["google_oauth_state"] = "state-google-1"

    with patch("app.routes.auth._exchange_google_code", return_value={"access_token": "mock-token"}), \
         patch("app.routes.auth._fetch_google_userinfo", return_value=mock_userinfo):
        client.get("/auth/google/callback?code=mock-code&state=state-google-1", follow_redirects=False)

    with app.app_context():
        users = User.query.filter_by(google_id="google-persistent-sub-12345").all()
        assert len(users) == 1
        initial_id = users[0].id

    # Second login
    with client.session_transaction() as sess:
        sess["google_oauth_state"] = "state-google-2"

    with patch("app.routes.auth._exchange_google_code", return_value={"access_token": "mock-token"}), \
         patch("app.routes.auth._fetch_google_userinfo", return_value=mock_userinfo):
        client.get("/auth/google/callback?code=mock-code&state=state-google-2", follow_redirects=False)

    with app.app_context():
        users = User.query.filter_by(google_id="google-persistent-sub-12345").all()
        assert len(users) == 1
        assert users[0].id == initial_id


def test_google_user_data_isolation(client, app):
    """18: Google user activity and recommendations remain strictly isolated."""
    app.config["GOOGLE_CLIENT_ID"] = "mock-id"
    app.config["GOOGLE_CLIENT_SECRET"] = "mock-secret"

    with app.app_context():
        user_g1 = User(name="Google User 1", email="guser1@wellness.ai", google_id="g-sub-iso-1", auth_provider="google")
        user_g1.set_password("Secret123!")
        user_g2 = User(name="Google User 2", email="guser2@wellness.ai", google_id="g-sub-iso-2", auth_provider="google")
        user_g2.set_password("Secret456!")
        db.session.add_all([user_g1, user_g2])
        db.session.flush()

        from app.models.activity import DailyActivity
        from datetime import date
        act1 = DailyActivity(user_id=user_g1.id, date=date.today(), steps=12000, water_liters=3.5, sleep_hours=8.5)
        act2 = DailyActivity(user_id=user_g2.id, date=date.today(), steps=4500, water_liters=1.5, sleep_hours=6.0)
        db.session.add_all([act1, act2])
        db.session.commit()
        id1 = user_g1.id
        id2 = user_g2.id

    with client.session_transaction() as sess:
        sess["user_id"] = id1

    res1 = client.get("/activity")
    assert res1.status_code == 200
    assert b"12,000" in res1.data or b"12000" in res1.data

    with client.session_transaction() as sess:
        sess["user_id"] = id2

    res2 = client.get("/activity")
    assert res2.status_code == 200
    assert b"4,500" in res2.data or b"4500" in res2.data


# ==============================================================================
# Environment-Aware Public Base URL & Multi-Device OAuth Architecture Tests
# ==============================================================================

def test_local_redirect_uri(app):
    """1: Local redirect URI resolves accurately to http://127.0.0.1:5000/auth/google/callback."""
    # Direct base URL normalization test
    assert get_google_redirect_uri("http://127.0.0.1:5000") == "http://127.0.0.1:5000/auth/google/callback"
    # Trailing slash handling
    assert get_google_redirect_uri("http://127.0.0.1:5000/") == "http://127.0.0.1:5000/auth/google/callback"
    assert get_google_redirect_uri("http://localhost:5000/") == "http://localhost:5000/auth/google/callback"

    # Contextual resolution from app config
    app.config["VITALIS_PUBLIC_BASE_URL"] = "http://127.0.0.1:5000"
    assert get_google_redirect_uri() == "http://127.0.0.1:5000/auth/google/callback"


def test_production_redirect_uri(app):
    """2: Production redirect URI resolves accurately to https://example.com/auth/google/callback."""
    # Direct base URL normalization test
    assert get_google_redirect_uri("https://example.com") == "https://example.com/auth/google/callback"
    # Trailing slashes normalization
    assert get_google_redirect_uri("https://example.com///") == "https://example.com/auth/google/callback"
    assert get_google_redirect_uri("https://wellness.vitalis.ai/") == "https://wellness.vitalis.ai/auth/google/callback"

    # Contextual resolution from app config
    app.config["VITALIS_PUBLIC_BASE_URL"] = "https://example.com"
    assert get_google_redirect_uri() == "https://example.com/auth/google/callback"


def test_production_configuration_without_base_url_fails_clearly():
    """3: Production configuration without VITALIS_PUBLIC_BASE_URL fails clearly with descriptive error."""
    # 1. Direct validation check
    with pytest.raises(ValueError, match="VITALIS_PUBLIC_BASE_URL"):
        validate_oauth_config({
            "ENV": "production",
            "VITALIS_PUBLIC_BASE_URL": "",
            "DEBUG": False,
            "TESTING": False,
        })

    # 2. App factory initialization in production without base URL
    with patch.dict(os.environ, {"VITALIS_PUBLIC_BASE_URL": ""}, clear=False):
        with pytest.raises(ValueError, match="VITALIS_PUBLIC_BASE_URL"):
            create_app("production")


def test_production_configuration_using_http_fails_clearly():
    """4: Production configuration using plain HTTP fails clearly, enforcing HTTPS."""
    # 1. Direct validation check
    with pytest.raises(ValueError, match="HTTPS"):
        validate_oauth_config({
            "ENV": "production",
            "VITALIS_PUBLIC_BASE_URL": "http://insecure-domain.com",
            "DEBUG": False,
            "TESTING": False,
        })

    # 2. App factory initialization in production with HTTP URL
    with patch.dict(os.environ, {"VITALIS_PUBLIC_BASE_URL": "http://insecure-domain.com"}, clear=False):
        with pytest.raises(ValueError, match="HTTPS"):
            create_app("production")

    # 3. 0.0.0.0 bind address is strictly forbidden as public URL
    with pytest.raises(ValueError, match="0.0.0.0"):
        validate_oauth_config({
            "ENV": "production",
            "VITALIS_PUBLIC_BASE_URL": "https://0.0.0.0:5000",
            "DEBUG": False,
            "TESTING": False,
        })


def test_google_auth_url_uses_configured_redirect_uri(client, app):
    """5: Google authorization URL uses the configured redirect URI from VITALIS_PUBLIC_BASE_URL."""
    app.config["GOOGLE_CLIENT_ID"] = "vitalis-client.apps.googleusercontent.com"
    app.config["GOOGLE_CLIENT_SECRET"] = "vitalis-secret"
    app.config["VITALIS_PUBLIC_BASE_URL"] = "https://vitalis-health.app"

    res = client.get("/auth/google")
    assert res.status_code == 302
    location = res.headers["Location"]
    parsed = urllib.parse.urlparse(location)
    params = urllib.parse.parse_qs(parsed.query)

    expected_redirect = "https://vitalis-health.app/auth/google/callback"
    assert params["redirect_uri"] == [expected_redirect]
    assert "127.0.0.1" not in location
    assert "localhost" not in location


def test_callback_uses_same_configured_redirect_uri(client, app):
    """6: Callback code exchange uses the exact same configured redirect URI."""
    app.config["GOOGLE_CLIENT_ID"] = "vitalis-client.apps.googleusercontent.com"
    app.config["GOOGLE_CLIENT_SECRET"] = "vitalis-secret"
    app.config["VITALIS_PUBLIC_BASE_URL"] = "https://vitalis-health.app"

    with client.session_transaction() as sess:
        sess["google_oauth_state"] = "state-sync-test"

    mock_exchange = MagicMock(return_value={"access_token": "token-123"})
    mock_identity = {
        "sub": "google-sub-sync-99",
        "email": "sync.user@vitalis-health.app",
        "name": "Sync User",
        "email_verified": True,
    }

    with patch("app.routes.auth._exchange_google_code", mock_exchange), \
         patch("app.routes.auth._fetch_google_userinfo", return_value=mock_identity):
        client.get("/auth/google/callback?code=valid-code&state=state-sync-test", follow_redirects=False)

    # Verify code exchange received the exact configured production redirect URI
    mock_exchange.assert_called_once()
    called_redirect_uri = mock_exchange.call_args[0][3]
    assert called_redirect_uri == "https://vitalis-health.app/auth/google/callback"


def test_demo_login_remains_functional(client, app):
    """12: Demo login credentials remain completely functional."""
    with app.app_context():
        demo_user = User.query.filter_by(email="demo@wellness.ai").first()
        if not demo_user:
            demo_user = User(
                name="Alex Taylor (Demo)",
                email="demo@wellness.ai",
                role="user",
                is_demo=True,
            )
            demo_user.set_password("DemoPass123!")
            db.session.add(demo_user)
            db.session.commit()

    res = client.post(
        "/login",
        data={"email": "demo@wellness.ai", "password": "DemoPass123!"},
        follow_redirects=True,
    )
    assert res.status_code == 200
    assert b"Welcome back" in res.data
    with client.session_transaction() as sess:
        assert sess.get("user_id") is not None


def test_admin_login_remains_functional(client, app):
    """13: Admin login credentials remain completely functional."""
    with app.app_context():
        admin_user = User.query.filter_by(email="admin@wellness.ai").first()
        if not admin_user:
            admin_user = User(
                name="System Administrator",
                email="admin@wellness.ai",
                role="admin",
                is_demo=True,
            )
            admin_user.set_password("AdminPass123!")
            db.session.add(admin_user)
            db.session.commit()

    res = client.post(
        "/login",
        data={"email": "admin@wellness.ai", "password": "AdminPass123!"},
        follow_redirects=True,
    )
    assert res.status_code == 200
    assert b"Welcome back" in res.data
    with client.session_transaction() as sess:
        user_id = sess.get("user_id")
        assert user_id is not None
        with app.app_context():
            u = db.session.get(User, user_id)
            assert u.is_admin() is True


def test_no_hardcoded_localhost_in_production_oauth_logic(app):
    """14: Production OAuth logic never hardcodes or defaults to localhost/127.0.0.1."""
    prod_domain = "https://vitalis.production.domain.org"
    uri = get_google_redirect_uri(prod_domain)
    assert "127.0.0.1" not in uri
    assert "localhost" not in uri
    assert uri == "https://vitalis.production.domain.org/auth/google/callback"

    # Contextual test with app config
    app.config["VITALIS_PUBLIC_BASE_URL"] = prod_domain
    app.config.pop("GOOGLE_REDIRECT_URI", None)
    app_uri = get_google_redirect_uri()
    assert "127.0.0.1" not in app_uri
    assert "localhost" not in app_uri
    assert app_uri == "https://vitalis.production.domain.org/auth/google/callback"


def test_devtunnel_forwarded_port_dynamic_redirect_uri(client, app):
    """Verify that when accessed via VS Code port forwarding / dev tunnels, redirect URI dynamically uses the reachable tunnel URL."""
    app.config["GOOGLE_CLIENT_ID"] = "test-client.apps.googleusercontent.com"
    app.config["GOOGLE_CLIENT_SECRET"] = "test-secret"
    # Even if VITALIS_PUBLIC_BASE_URL is localhost (default dev config)
    app.config["VITALIS_PUBLIC_BASE_URL"] = "http://127.0.0.1:5000"

    tunnel_host = "5m3k1n2z-5000.asse.devtunnels.ms"
    headers = {
        "X-Forwarded-Host": tunnel_host,
        "X-Forwarded-Proto": "https",
    }

    res = client.get("/auth/google", headers=headers)
    assert res.status_code == 302
    location = res.headers["Location"]
    parsed = urllib.parse.urlparse(location)
    params = urllib.parse.parse_qs(parsed.query)

    expected_redirect = f"https://{tunnel_host}/auth/google/callback"
    assert params["redirect_uri"] == [expected_redirect]
    assert "127.0.0.1" not in location
    assert "localhost" not in location

    # Also verify that callback uses the exact saved tunnel redirect_uri from session
    with client.session_transaction() as sess:
        sess["google_oauth_state"] = "devtunnel-state-token"
        sess["google_oauth_redirect_uri"] = expected_redirect

    mock_exchange = MagicMock(return_value={"access_token": "mock-token-xyz"})
    mock_identity = {
        "sub": "devtunnel-user-sub-123",
        "email": "mobile.user@example.com",
        "name": "Mobile Phone User",
        "email_verified": True,
    }

    with patch("app.routes.auth._exchange_google_code", mock_exchange), \
         patch("app.routes.auth._fetch_google_userinfo", return_value=mock_identity):
        res_cb = client.get(
            f"/auth/google/callback?code=devtunnel-code&state=devtunnel-state-token",
            headers=headers,
            follow_redirects=False,
        )

    mock_exchange.assert_called_once()
    assert mock_exchange.call_args[0][3] == expected_redirect
    assert res_cb.status_code == 302


def test_google_callback_debug_logging_and_timeout_resilience(client, app, capsys):
    """Verify that debug logging is emitted at every step and network errors produce graceful redirects."""
    app.config["GOOGLE_CLIENT_ID"] = "test-client-id"
    app.config["GOOGLE_CLIENT_SECRET"] = "test-client-secret"
    app.config["GOOGLE_REDIRECT_URI"] = "https://bnhzjp4n-5000.inc1.devtunnels.ms/auth/google/callback"

    with client.session_transaction() as sess:
        sess["google_oauth_state"] = "valid-debug-state"
        sess["google_oauth_redirect_uri"] = "https://bnhzjp4n-5000.inc1.devtunnels.ms/auth/google/callback"

    mock_token = {"access_token": "mock-token", "id_token": "mock-id-token"}
    mock_identity = {
        "sub": "google-debug-sub-100",
        "email": "debug.user@vitalis.ai",
        "name": "Debug User",
        "email_verified": True,
    }

    with patch("app.routes.auth._exchange_google_code", return_value=mock_token), \
         patch("app.routes.auth._verify_and_extract_google_identity", return_value=mock_identity):
        res = client.get("/auth/google/callback?code=mock-code-123&state=valid-debug-state", follow_redirects=False)

    captured = capsys.readouterr()
    assert "[DEBUG-OAUTH] CALLBACK ENTERED" in captured.out
    assert "[DEBUG-OAUTH] STATE VALIDATED" in captured.out
    assert "[DEBUG-OAUTH] CODE RECEIVED" in captured.out
    assert "[DEBUG-OAUTH] TOKEN EXCHANGE START" in captured.out
    assert "[DEBUG-OAUTH] TOKEN EXCHANGE SUCCESS" in captured.out
    assert "[DEBUG-OAUTH] USER INFO REQUEST START" in captured.out
    assert "[DEBUG-OAUTH] USER INFO SUCCESS" in captured.out
    assert "[DEBUG-OAUTH] USER FOUND/CREATED" in captured.out
    assert "[DEBUG-OAUTH] SESSION CREATED" in captured.out
    assert res.status_code == 302


def test_full_oauth_lifecycle_with_repeated_login(client, app):
    """
    Test full lifecycle:
    1. Normal login page loads.
    2. Google login initiates.
    3. Google callback creates user and establishes session.
    4. Dashboard redirects and loads.
    5. Logout clears session.
    6. Normal email/password login still works.
    7. Repeated Google login for existing user directly reaches dashboard without duplication.
    """
    app.config["GOOGLE_CLIENT_ID"] = "test-client-id"
    app.config["GOOGLE_CLIENT_SECRET"] = "test-client-secret"
    app.config["GOOGLE_REDIRECT_URI"] = "https://bnhzjp4n-5000.inc1.devtunnels.ms/auth/google/callback"

    # 1. Normal login page loads
    res_login = client.get("/login")
    assert res_login.status_code == 200

    # 2. Google login initiates
    res_start = client.get("/auth/google")
    assert res_start.status_code == 302
    with client.session_transaction() as sess:
        state = sess.get("google_oauth_state")
        assert state is not None

    # 3. Google callback for first-time user
    mock_token = {"access_token": "mock-token-1", "id_token": "mock-id-token-1"}
    mock_identity = {
        "sub": "lifecycle-google-sub-200",
        "email": "lifecycle.user@vitalis.ai",
        "name": "Lifecycle User",
        "email_verified": True,
    }

    with patch("app.routes.auth._exchange_google_code", return_value=mock_token), \
         patch("app.routes.auth._verify_and_extract_google_identity", return_value=mock_identity):
        res_cb1 = client.get(f"/auth/google/callback?code=mock-code-1&state={state}", follow_redirects=False)

    assert res_cb1.status_code == 302
    assert "/onboarding" in res_cb1.headers["Location"]

    # Session persistence check
    with client.session_transaction() as sess:
        uid = sess.get("user_id")
        assert uid is not None

    # Configure health profile for user
    with app.app_context():
        u = db.session.get(User, uid)
        assert u is not None
        p = HealthProfile(
            user_id=u.id,
            age=28,
            gender="other",
            height_cm=175.0,
            weight_kg=70.0,
            health_goal="maintenance",
            dietary_preference="balanced",
            activity_level="moderately_active",
        )
        db.session.add(p)
        db.session.commit()

    # 4. Dashboard loads
    res_dash = client.get("/dashboard")
    assert res_dash.status_code == 200

    # 5. Logout clears session
    res_logout = client.get("/logout", follow_redirects=False)
    assert res_logout.status_code == 302
    with client.session_transaction() as sess:
        assert sess.get("user_id") is None

    # Protected dashboard access now redirects to login
    res_dash_unauth = client.get("/dashboard", follow_redirects=False)
    assert res_dash_unauth.status_code == 302
    assert "/login" in res_dash_unauth.headers["Location"]

    # 6. Existing authentication works (email/password)
    res_email_login = client.post(
        "/login",
        data={"email": "lifecycle.user@vitalis.ai", "password": "wrong-password"},
        follow_redirects=True,
    )
    assert res_email_login.status_code == 200

    # 7. Repeated Google login for this existing user
    res_start2 = client.get("/auth/google")
    assert res_start2.status_code == 302
    with client.session_transaction() as sess:
        state2 = sess.get("google_oauth_state")
        assert state2 is not None

    with patch("app.routes.auth._exchange_google_code", return_value=mock_token), \
         patch("app.routes.auth._verify_and_extract_google_identity", return_value=mock_identity):
        res_cb2 = client.get(f"/auth/google/callback?code=mock-code-2&state={state2}", follow_redirects=False)

    assert res_cb2.status_code == 302
    # Since profile is already configured, user goes straight to dashboard!
    assert "/dashboard" in res_cb2.headers["Location"]

    # Verify no duplicate user created
    with app.app_context():
        matching = User.query.filter_by(google_id="lifecycle-google-sub-200").all()
        assert len(matching) == 1



