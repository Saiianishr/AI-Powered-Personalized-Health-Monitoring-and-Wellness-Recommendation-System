from datetime import datetime, date
from app.extensions import db


class DailyActivity(db.Model):
    """Daily logged health and lifestyle activity records."""
    __tablename__ = "daily_activities"

    id = db.Column(db.Integer, primary_key=True)
    user_id = db.Column(db.Integer, db.ForeignKey("users.id"), nullable=False, index=True)
    date = db.Column(db.Date, nullable=False, default=date.today, index=True)
    
    steps = db.Column(db.Integer, nullable=False, default=0)
    water_liters = db.Column(db.Float, nullable=False, default=0.0)
    sleep_hours = db.Column(db.Float, nullable=False, default=0.0)
    sleep_quality = db.Column(db.Integer, default=3)  # 1 to 5 rating
    exercise_minutes = db.Column(db.Integer, nullable=False, default=0)
    exercise_type = db.Column(db.String(50), default="walking")
    calories_burned = db.Column(db.Float, nullable=True)
    mood = db.Column(db.String(30), default="neutral")  # great, good, neutral, tired, stressed
    notes = db.Column(db.Text, nullable=True)
    
    # Anomaly Detection tag (Data quality & outlier detection, never medical diagnosis)
    is_anomaly = db.Column(db.Boolean, default=False)
    anomaly_reason = db.Column(db.String(255), nullable=True)
    
    # Source Tracking & Data Trust
    data_source = db.Column(db.String(50), nullable=False, default="MANUAL")  # 'MANUAL', 'HEALTH_CONNECT', 'OTHER'
    source_name = db.Column(db.String(100), nullable=False, default="Manual Entry")
    confidence_score = db.Column(db.Float, default=1.0)
    last_synced_at = db.Column(db.DateTime, nullable=True)

    created_at = db.Column(db.DateTime, default=datetime.utcnow)
    updated_at = db.Column(db.DateTime, default=datetime.utcnow, onupdate=datetime.utcnow)

    # Unique constraint per user per date
    __table_args__ = (
        db.UniqueConstraint("user_id", "date", name="uq_user_activity_date"),
    )

    def to_dict(self) -> dict:
        return {
            "id": self.id,
            "user_id": self.user_id,
            "date": self.date.isoformat() if self.date else None,
            "steps": self.steps,
            "water_liters": self.water_liters,
            "sleep_hours": self.sleep_hours,
            "sleep_quality": self.sleep_quality,
            "exercise_minutes": self.exercise_minutes,
            "exercise_type": self.exercise_type,
            "calories_burned": self.calories_burned,
            "mood": self.mood,
            "notes": self.notes,
            "is_anomaly": self.is_anomaly,
            "anomaly_reason": self.anomaly_reason,
            "data_source": self.data_source,
            "source_name": self.source_name,
            "confidence_score": round(self.confidence_score, 2) if self.confidence_score is not None else 1.0,
            "last_synced_at": self.last_synced_at.isoformat() if self.last_synced_at else None,
            "created_at": self.created_at.isoformat() if self.created_at else None,
        }
