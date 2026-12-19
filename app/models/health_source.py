"""
Health Data Sources and Synchronized Records Models.
Supports automated health data ingestion from Android Health Connect and other future health bridges.
Preserves source metadata, timestamps, and deduplication keys.
"""

from datetime import datetime
from typing import Dict, Any, Optional
from app.extensions import db


class HealthDataSource(db.Model):
    """Tracks connected health data platforms and devices (e.g., Android Health Connect)."""
    __tablename__ = "health_data_sources"

    id = db.Column(db.Integer, primary_key=True)
    user_id = db.Column(db.Integer, db.ForeignKey("users.id"), nullable=False, index=True)
    
    # Source type: 'HEALTH_CONNECT', 'MANUAL', 'APPLE_HEALTH', 'WEARABLE'
    source_type = db.Column(db.String(50), nullable=False, default="HEALTH_CONNECT")
    source_name = db.Column(db.String(100), nullable=False, default="Health Connect")
    
    # Connection status: 'CONNECTED', 'SYNCING', 'NOT_CONNECTED', 'PERMISSION_REQUIRED', 'SYNC_ERROR', 'PAUSED'
    status = db.Column(db.String(40), nullable=False, default="CONNECTED")
    
    last_sync_at = db.Column(db.DateTime, nullable=True)
    last_sync_status = db.Column(db.String(40), nullable=True, default="SUCCESS")
    last_error_message = db.Column(db.String(255), nullable=True)
    
    # Permissions granted by user (stored as JSON string of data types: e.g. ["steps", "sleep", "distance"])
    permissions_granted = db.Column(db.Text, default="[]")
    
    # Additional device/bridge metadata
    device_info = db.Column(db.String(150), nullable=True)
    sync_token_hash = db.Column(db.String(128), nullable=True, index=True)
    
    created_at = db.Column(db.DateTime, default=datetime.utcnow)
    updated_at = db.Column(db.DateTime, default=datetime.utcnow, onupdate=datetime.utcnow)

    # Relationships
    records = db.relationship("HealthSyncRecord", backref="source", lazy="dynamic", cascade="all, delete-orphan")

    def to_dict(self) -> Dict[str, Any]:
        import json
        try:
            perms = json.loads(self.permissions_granted) if self.permissions_granted else []
        except Exception:
            perms = []

        return {
            "id": self.id,
            "user_id": self.user_id,
            "source_type": self.source_type,
            "source_name": self.source_name,
            "status": self.status,
            "last_sync_at": self.last_sync_at.isoformat() if self.last_sync_at else None,
            "last_sync_status": self.last_sync_status,
            "permissions_granted": perms,
            "device_info": self.device_info,
            "created_at": self.created_at.isoformat() if self.created_at else None,
        }


class HealthSyncRecord(db.Model):
    """
    Granular, normalized health data synchronization records.
    Stores immutable sync transactions before/during daily activity aggregation.
    Enables reliable deduplication via source_record_id and confidence tracking.
    """
    __tablename__ = "health_sync_records"

    id = db.Column(db.Integer, primary_key=True)
    user_id = db.Column(db.Integer, db.ForeignKey("users.id"), nullable=False, index=True)
    source_id = db.Column(db.Integer, db.ForeignKey("health_data_sources.id"), nullable=True, index=True)
    
    # Stable identifier from the originating platform (e.g. Health Connect record UID)
    source_record_id = db.Column(db.String(150), nullable=True, index=True)
    
    # Data type: 'steps', 'sleep', 'distance', 'calories', 'exercise', 'heart_rate', 'hydration'
    data_type = db.Column(db.String(50), nullable=False, index=True)
    
    # Recorded timestamps
    recorded_at = db.Column(db.DateTime, nullable=False, index=True)
    end_time = db.Column(db.DateTime, nullable=True)
    
    # Numeric value & normalized unit
    value = db.Column(db.Float, nullable=False)
    unit = db.Column(db.String(30), nullable=False)  # 'count', 'hours', 'meters', 'kcal', 'minutes', 'liters', 'bpm'
    
    # Data Trust & Confidence (0.0 to 1.0)
    confidence = db.Column(db.Float, default=1.0)
    is_outlier = db.Column(db.Boolean, default=False)
    outlier_reason = db.Column(db.String(255), nullable=True)
    
    # Originating app (e.g., 'com.google.android.apps.fitness')
    source_app = db.Column(db.String(120), nullable=True)
    
    created_at = db.Column(db.DateTime, default=datetime.utcnow)

    __table_args__ = (
        # Prevent duplicate insertion of identical external records for the same user
        db.UniqueConstraint("user_id", "source_record_id", name="uq_user_source_record"),
    )

    def to_dict(self) -> Dict[str, Any]:
        return {
            "id": self.id,
            "user_id": self.user_id,
            "source_id": self.source_id,
            "source_record_id": self.source_record_id,
            "data_type": self.data_type,
            "recorded_at": self.recorded_at.isoformat() if self.recorded_at else None,
            "end_time": self.end_time.isoformat() if self.end_time else None,
            "value": self.value,
            "unit": self.unit,
            "confidence": self.confidence,
            "is_outlier": self.is_outlier,
            "outlier_reason": self.outlier_reason,
            "source_app": self.source_app,
            "created_at": self.created_at.isoformat() if self.created_at else None,
        }
