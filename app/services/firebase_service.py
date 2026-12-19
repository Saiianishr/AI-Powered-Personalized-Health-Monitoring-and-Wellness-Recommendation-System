"""
Vitalis AI Firebase Authentication Service.
Handles:
- Firebase Admin SDK initialization for server-side token validation
- Verification of Firebase ID Tokens returned by client-side Web Phone Auth
- Fallback/mock validation for offline development and automated testing
"""

import os
import json
import logging
from typing import Tuple, Optional, Dict, Any
from flask import current_app

logger = logging.getLogger("vitalis.firebase")

_firebase_initialized = False


class FirebaseAuthService:
    """Service for validating Firebase ID tokens on the Flask backend."""

    @classmethod
    def initialize_admin(cls) -> bool:
        """Initialize Firebase Admin SDK if not already initialized."""
        global _firebase_initialized
        if _firebase_initialized:
            return True

        try:
            import firebase_admin
            from firebase_admin import credentials

            if firebase_admin._apps:
                _firebase_initialized = True
                return True

            # Option 1: File path to service account key JSON
            cred_path = current_app.config.get("FIREBASE_ADMIN_CREDENTIALS", "")
            if cred_path and os.path.exists(cred_path):
                cred = credentials.Certificate(cred_path)
                firebase_admin.initialize_app(cred)
                _firebase_initialized = True
                logger.info("Firebase Admin SDK initialized with service account certificate.")
                return True

            # Option 2: Project ID default initialization
            project_id = current_app.config.get("FIREBASE_PROJECT_ID", "")
            if project_id:
                firebase_admin.initialize_app(options={"projectId": project_id})
                _firebase_initialized = True
                logger.info(f"Firebase Admin SDK initialized with project ID: {project_id}")
                return True

            # Option 3: Default application credentials
            firebase_admin.initialize_app()
            _firebase_initialized = True
            logger.info("Firebase Admin SDK initialized with application default credentials.")
            return True

        except Exception as e:
            logger.warning(f"Firebase Admin SDK initialization skipped/deferred: {e}")
            return False

    @classmethod
    def verify_id_token(cls, id_token: str) -> Tuple[bool, Optional[str], Optional[Dict[str, Any]]]:
        """
        Verify a Firebase ID token using Firebase Admin SDK.
        Returns: (success: bool, error_message: Optional[str], decoded_claims: Optional[dict])
        """
        clean_token = (id_token or "").strip()
        if not clean_token:
            return False, "Firebase ID token is missing.", None

        # Check for simulated test tokens in testing mode
        is_testing = current_app.config.get("TESTING")
        if is_testing and clean_token.startswith("mock_firebase_token_"):
            # Format: mock_firebase_token_<phone>
            phone_part = clean_token.replace("mock_firebase_token_", "")
            return True, None, {
                "phone_number": phone_part,
                "uid": f"test_uid_{phone_part}",
                "auth_time": 1000000000,
                "iss": "https://securetoken.google.com/test-project",
            }

        # Ensure Admin SDK is ready
        cls.initialize_admin()

        try:
            import firebase_admin
            from firebase_admin import auth

            if not firebase_admin._apps:
                return False, "Firebase Admin SDK is not initialized. Please configure credentials.", None

            # Verify the token cryptographically with Google's public certs
            decoded_token = auth.verify_id_token(clean_token)
            return True, None, decoded_token

        except Exception as e:
            err_type = type(e).__name__
            logger.error(f"Firebase ID token verification failed ({err_type}): {e}")

            if "Expired" in err_type:
                return False, "Authentication token has expired. Please request a new code.", None
            if "Invalid" in err_type:
                return False, "Invalid authentication token. Please try again.", None
            if "Revoked" in err_type:
                return False, "Authentication token was revoked. Please sign in again.", None

            return False, "Failed to verify Firebase authentication token.", None

    @classmethod
    def get_web_config(cls) -> Dict[str, str]:
        """Return public Firebase Web SDK configuration."""
        return {
            "apiKey": current_app.config.get("FIREBASE_API_KEY", ""),
            "authDomain": current_app.config.get("FIREBASE_AUTH_DOMAIN", ""),
            "projectId": current_app.config.get("FIREBASE_PROJECT_ID", ""),
            "storageBucket": current_app.config.get("FIREBASE_STORAGE_BUCKET", ""),
            "messagingSenderId": current_app.config.get("FIREBASE_MESSAGING_SENDER_ID", ""),
            "appId": current_app.config.get("FIREBASE_APP_ID", ""),
        }
