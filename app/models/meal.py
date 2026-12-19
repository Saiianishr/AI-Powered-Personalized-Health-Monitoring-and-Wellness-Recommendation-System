"""
Meal and Recipe Interaction Models.
Tracks daily completed meals, personalized meal states, and recipe interactions.
DOES NOT prescribe medical diets or replace certified dietary consultation.
"""

from datetime import datetime, date
from app.extensions import db


class DailyMealLog(db.Model):
    """Tracks user-confirmed completed meals for daily routine tracking and consistency scoring."""
    __tablename__ = "daily_meal_logs"

    id = db.Column(db.Integer, primary_key=True)
    user_id = db.Column(db.Integer, db.ForeignKey("users.id"), nullable=False, index=True)
    date = db.Column(db.Date, nullable=False, default=date.today, index=True)
    meal_type = db.Column(db.String(30), nullable=False)  # 'breakfast', 'lunch', 'snack', 'dinner'
    meal_name = db.Column(db.String(120), nullable=False)
    calories = db.Column(db.Integer, nullable=True)
    dietary_type = db.Column(db.String(50), nullable=True)
    completed_at = db.Column(db.DateTime, default=datetime.utcnow)

    # Relationships
    user = db.relationship("User", backref=db.backref("meal_logs", lazy="dynamic", cascade="all, delete-orphan"))

    def to_dict(self):
        return {
            "id": self.id,
            "user_id": self.user_id,
            "date": self.date.isoformat(),
            "meal_type": self.meal_type,
            "meal_name": self.meal_name,
            "calories": self.calories,
            "dietary_type": self.dietary_type,
            "completed_at": self.completed_at.isoformat() if self.completed_at else None,
        }


class RecipeInteraction(db.Model):
    """
    Lightweight user interaction history with recipes.
    Supports learning user preferences (e.g. 'not_my_taste' reduces future ranking).
    """
    __tablename__ = "recipe_interactions"

    id = db.Column(db.Integer, primary_key=True)
    user_id = db.Column(db.Integer, db.ForeignKey("users.id"), nullable=False, index=True)
    recipe_query = db.Column(db.String(255), nullable=False)
    recipe_title = db.Column(db.String(255), nullable=False)
    action = db.Column(db.String(50), nullable=False)  # 'watch', 'swap', 'not_my_taste', 'save'
    video_id = db.Column(db.String(64), nullable=True)
    dietary_type = db.Column(db.String(50), nullable=True)
    cuisine = db.Column(db.String(50), nullable=True)
    created_at = db.Column(db.DateTime, default=datetime.utcnow)

    # Relationships
    user = db.relationship("User", backref=db.backref("recipe_interactions", lazy="dynamic", cascade="all, delete-orphan"))

    def to_dict(self):
        return {
            "id": self.id,
            "user_id": self.user_id,
            "recipe_query": self.recipe_query,
            "recipe_title": self.recipe_title,
            "action": self.action,
            "video_id": self.video_id,
            "dietary_type": self.dietary_type,
            "cuisine": self.cuisine,
            "created_at": self.created_at.isoformat() if self.created_at else None,
        }
