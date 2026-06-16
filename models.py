from flask_sqlalchemy import SQLAlchemy
from flask_login import UserMixin
from werkzeug.security import generate_password_hash, check_password_hash
from datetime import datetime, date, timedelta

db = SQLAlchemy()

ADMIN_ROLES = {"Admin", "Head Nurse"}

class User(UserMixin, db.Model):
    __tablename__ = "users"

    id            = db.Column(db.Integer, primary_key=True)
    first_name    = db.Column(db.String(64), nullable=False)
    last_name     = db.Column(db.String(64), nullable=False)
    email         = db.Column(db.String(120), unique=True, nullable=False)
    password_hash = db.Column(db.String(256), nullable=False)
    institution   = db.Column(db.String(64), nullable=False)
    role          = db.Column(db.String(32), default="Nurse")
    ward          = db.Column(db.String(64), default="")
    created_at    = db.Column(db.DateTime, default=datetime.utcnow)

    def set_password(self, password):
        self.password_hash = generate_password_hash(password)

    def check_password(self, password):
        return check_password_hash(self.password_hash, password)

    @property
    def full_name(self):
        return f"{self.first_name} {self.last_name}"

    @property
    def initials(self):
        return f"{self.first_name[0]}{self.last_name[0]}".upper()

    @property
    def is_admin(self):
        return self.role in ADMIN_ROLES

    def shifts_this_week(self):
        today = date.today()
        monday = today - timedelta(days=today.weekday())
        sunday = monday + timedelta(days=6)
        return Shift.query.filter(
            Shift.nurse_id == self.id,
            Shift.date >= monday,
            Shift.date <= sunday
        ).all()

    def hours_this_week(self):
        hours_map = {"Day": 8, "Evening": 8, "Night": 8}
        return sum(hours_map.get(s.shift_type, 8) for s in self.shifts_this_week())


class Shift(db.Model):
    __tablename__ = "shifts"

    id         = db.Column(db.Integer, primary_key=True)
    nurse_id   = db.Column(db.Integer, db.ForeignKey("users.id"), nullable=True)
    date       = db.Column(db.Date, nullable=False)
    shift_type = db.Column(db.String(16), nullable=False)   # Day | Evening | Night
    ward       = db.Column(db.String(64), nullable=False)
    status     = db.Column(db.String(16), default="Confirmed")
    notes      = db.Column(db.String(512), default="")
    created_at = db.Column(db.DateTime, default=datetime.utcnow)

    nurse = db.relationship("User", backref="shifts")


class Notification(db.Model):
    __tablename__ = "notifications"

    id           = db.Column(db.Integer, primary_key=True)
    to_user_id   = db.Column(db.Integer, db.ForeignKey("users.id"), nullable=True)
    from_user_id = db.Column(db.Integer, db.ForeignKey("users.id"), nullable=False)
    type         = db.Column(db.String(32))   # time_off | shift_swap | general
    message      = db.Column(db.String(512))
    read         = db.Column(db.Boolean, default=False)
    created_at   = db.Column(db.DateTime, default=datetime.utcnow)

    from_user = db.relationship("User", foreign_keys=[from_user_id], backref="sent_notifications")
    to_user   = db.relationship("User", foreign_keys=[to_user_id],   backref="notifications")


class TimeOffRequest(db.Model):
    __tablename__ = "time_off_requests"

    id         = db.Column(db.Integer, primary_key=True)
    user_id    = db.Column(db.Integer, db.ForeignKey("users.id"), nullable=False)
    start_date = db.Column(db.Date, nullable=False)
    end_date   = db.Column(db.Date, nullable=False)
    leave_type = db.Column(db.String(32), default="Vacation")
    reason     = db.Column(db.String(512), default="")
    coverage   = db.Column(db.String(64), default="")
    status     = db.Column(db.String(16), default="Pending")
    created_at = db.Column(db.DateTime, default=datetime.utcnow)

    user = db.relationship("User", backref="time_off_requests")


class ShiftSwapRequest(db.Model):
    __tablename__ = "shift_swap_requests"

    id             = db.Column(db.Integer, primary_key=True)
    requester_id   = db.Column(db.Integer, db.ForeignKey("users.id"), nullable=False)
    my_shift_id    = db.Column(db.Integer, db.ForeignKey("shifts.id"), nullable=True)
    target_user_id = db.Column(db.Integer, db.ForeignKey("users.id"), nullable=True)
    message        = db.Column(db.String(512), default="")
    status         = db.Column(db.String(16), default="Pending")
    created_at     = db.Column(db.DateTime, default=datetime.utcnow)

    requester   = db.relationship("User", foreign_keys=[requester_id], backref="swap_requests_sent")
    target_user = db.relationship("User", foreign_keys=[target_user_id])
    my_shift    = db.relationship("Shift", foreign_keys=[my_shift_id])
