from datetime import datetime, timezone

from app.database import db


class User(db.Model):
    __tablename__ = "users"

    id = db.Column(db.Integer, primary_key=True)
    name = db.Column(db.String, nullable=False)
    email = db.Column(db.String, nullable=False, unique=True)
    created_at = db.Column(db.DateTime, default=lambda: datetime.now(timezone.utc))

    @classmethod
    def get_all_users(cls):
        return cls.query.order_by(cls.id.desc()).all()

    @classmethod
    def get_user_by_id(cls, user_id):
        return db.session.get(cls, user_id)

    @classmethod
    def create_user(cls, name, email):
        user = cls(name=name, email=email)
        db.session.add(user)
        db.session.commit()
        return user
