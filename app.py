import os
from datetime import date, datetime
from functools import wraps

from flask import Flask, render_template, redirect, url_for, request, flash, abort
from flask_login import LoginManager, login_user, logout_user, login_required, current_user

from config import Config
from models import db, User, Shift, Notification, TimeOffRequest, ShiftSwapRequest, ADMIN_ROLES

app = Flask(__name__)
app.config.from_object(Config)

db.init_app(app)

login_manager = LoginManager(app)
login_manager.login_view = "login"

@login_manager.user_loader
def load_user(user_id):
    return User.query.get(int(user_id))

with app.app_context():
    os.makedirs("instance", exist_ok=True)
    db.create_all()

# ── Role decorator ─────────────────────────────────────────
def admin_required(f):
    @wraps(f)
    def decorated(*args, **kwargs):
        if not current_user.is_authenticated or not current_user.is_admin:
            abort(403)
        return f(*args, **kwargs)
    return decorated

def _notify_admins(from_user, notif_type, message):
    admins = User.query.filter(User.role.in_(ADMIN_ROLES)).all()
    for admin in admins:
        n = Notification(
            to_user_id=admin.id,
            from_user_id=from_user.id,
            type=notif_type,
            message=message,
        )
        db.session.add(n)

# ── Public ─────────────────────────────────────────────────
@app.route("/")
def index():
    return render_template("index.html")

@app.route("/login", methods=["GET", "POST"])
def login():
    if current_user.is_authenticated:
        return redirect(url_for("dashboard"))
    error = None
    if request.method == "POST":
        email    = request.form.get("email", "").strip().lower()
        password = request.form.get("password", "")
        user     = User.query.filter_by(email=email).first()
        if user and user.check_password(password):
            login_user(user)
            return redirect(url_for("dashboard"))
        error = "Invalid email or password."
    return render_template("login.html", error=error)

@app.route("/register", methods=["GET", "POST"])
def register():
    if current_user.is_authenticated:
        return redirect(url_for("dashboard"))
    error = None
    if request.method == "POST":
        first_name  = request.form.get("first_name", "").strip()
        last_name   = request.form.get("last_name", "").strip()
        email       = request.form.get("email", "").strip().lower()
        institution = request.form.get("institution", "").strip()
        role        = request.form.get("role", "Nurse")
        password    = request.form.get("password", "")
        confirm     = request.form.get("confirm_password", "")

        if not all([first_name, last_name, email, institution, password]):
            error = "All fields are required."
        elif password != confirm:
            error = "Passwords do not match."
        elif len(password) < 6:
            error = "Password must be at least 6 characters."
        elif User.query.filter_by(email=email).first():
            error = "An account with that email already exists."
        else:
            user = User(first_name=first_name, last_name=last_name,
                        email=email, institution=institution, role=role)
            user.set_password(password)
            db.session.add(user)
            db.session.commit()
            login_user(user)
            return redirect(url_for("dashboard"))
    return render_template("register.html", error=error)

@app.route("/logout")
@login_required
def logout():
    logout_user()
    return redirect(url_for("login"))

# ── Dashboard ──────────────────────────────────────────────
@app.route("/dashboard")
@login_required
def dashboard():
    if current_user.is_admin:
        pending_timeoff = TimeOffRequest.query.filter_by(status="Pending").count()
        pending_swaps   = ShiftSwapRequest.query.filter_by(status="Pending").count()
        nurse_count     = User.query.count()
        open_shifts     = Shift.query.filter_by(status="Open").count()
        recent_notifs   = Notification.query.order_by(Notification.created_at.desc()).limit(5).all()
        return render_template("dashboard.html",
            pending_timeoff=pending_timeoff, pending_swaps=pending_swaps,
            nurse_count=nurse_count, open_shifts=open_shifts,
            recent_notifs=recent_notifs)
    else:
        my_shifts    = Shift.query.filter_by(nurse_id=current_user.id).order_by(Shift.date).limit(5).all()
        my_timeoff   = TimeOffRequest.query.filter_by(user_id=current_user.id).order_by(TimeOffRequest.created_at.desc()).limit(3).all()
        my_swaps     = ShiftSwapRequest.query.filter_by(requester_id=current_user.id).order_by(ShiftSwapRequest.created_at.desc()).limit(3).all()
        return render_template("dashboard_nurse.html",
            my_shifts=my_shifts, my_timeoff=my_timeoff, my_swaps=my_swaps)

# ── Schedule (read-only for nurses) ───────────────────────
@app.route("/schedule")
@login_required
def schedule():
    shifts = Shift.query.order_by(Shift.date).all()
    return render_template("schedule.html", shifts=shifts)

# ── Shifts (admin only for create/edit/delete) ─────────────
@app.route("/manage-shifts")
@login_required
@admin_required
def manage_shifts():
    shifts = Shift.query.order_by(Shift.date.desc()).all()
    return render_template("manage_shifts.html", shifts=shifts)

@app.route("/create-shift", methods=["GET", "POST"])
@login_required
@admin_required
def create_shift():
    nurses = User.query.order_by(User.last_name).all()
    error  = None
    if request.method == "POST":
        nurse_id   = request.form.get("nurse_id") or None
        ward       = request.form.get("ward", "")
        shift_date = request.form.get("date", "")
        shift_type = request.form.get("shift_type", "Day")
        notes      = request.form.get("notes", "")
        if not ward or not shift_date:
            error = "Ward and date are required."
        else:
            s = Shift(
                nurse_id=int(nurse_id) if nurse_id else None,
                date=date.fromisoformat(shift_date),
                shift_type=shift_type, ward=ward, notes=notes,
                status="Confirmed" if nurse_id else "Open"
            )
            db.session.add(s)
            db.session.commit()
            return redirect(url_for("manage_shifts"))
    return render_template("create_shift.html", nurses=nurses, error=error)

@app.route("/edit-shift/<int:shift_id>", methods=["GET", "POST"])
@login_required
@admin_required
def edit_shift(shift_id):
    shift  = Shift.query.get_or_404(shift_id)
    nurses = User.query.order_by(User.last_name).all()
    error  = None
    if request.method == "POST":
        action = request.form.get("action")
        if action == "delete":
            db.session.delete(shift)
            db.session.commit()
            return redirect(url_for("manage_shifts"))
        shift.nurse_id   = int(request.form.get("nurse_id")) if request.form.get("nurse_id") else None
        shift.ward       = request.form.get("ward", shift.ward)
        shift.date       = date.fromisoformat(request.form.get("date", str(shift.date)))
        shift.shift_type = request.form.get("shift_type", shift.shift_type)
        shift.notes      = request.form.get("notes", "")
        shift.status     = "Confirmed" if shift.nurse_id else "Open"
        db.session.commit()
        return redirect(url_for("manage_shifts"))
    return render_template("edit_shift.html", shift=shift, nurses=nurses, error=error)

# ── Nurses (admin only) ────────────────────────────────────
@app.route("/manage-nurses")
@login_required
@admin_required
def manage_nurses():
    nurses = User.query.order_by(User.last_name).all()
    return render_template("manage_nurses.html", nurses=nurses)

# ── Notifications ──────────────────────────────────────────
@app.route("/notifications")
@login_required
def notifications():
    if current_user.is_admin:
        notifs = Notification.query.filter_by(to_user_id=current_user.id)\
                    .order_by(Notification.created_at.desc()).all()
    else:
        notifs = Notification.query.filter_by(from_user_id=current_user.id)\
                    .order_by(Notification.created_at.desc()).all()
    unread = sum(1 for n in notifs if not n.read)
    # mark as read
    for n in notifs:
        n.read = True
    db.session.commit()
    return render_template("notifications.html", notifs=notifs, unread=unread)

# ── Profile ────────────────────────────────────────────────
@app.route("/profile", methods=["GET", "POST"])
@login_required
def profile():
    error   = None
    success = None
    if request.method == "POST":
        action = request.form.get("action")
        if action == "update_info":
            current_user.first_name = request.form.get("first_name", current_user.first_name).strip()
            current_user.last_name  = request.form.get("last_name",  current_user.last_name).strip()
            current_user.ward       = request.form.get("ward",       current_user.ward)
            db.session.commit()
            success = "Profile updated."
        elif action == "change_password":
            old_pw  = request.form.get("old_password", "")
            new_pw  = request.form.get("new_password", "")
            confirm = request.form.get("confirm_new", "")
            if not current_user.check_password(old_pw):
                error = "Current password is incorrect."
            elif new_pw != confirm:
                error = "New passwords do not match."
            elif len(new_pw) < 6:
                error = "Password must be at least 6 characters."
            else:
                current_user.set_password(new_pw)
                db.session.commit()
                success = "Password changed."

    week_shifts = current_user.shifts_this_week()
    week_hours  = current_user.hours_this_week()
    return render_template("profile.html",
        week_shifts=week_shifts, week_hours=week_hours,
        error=error, success=success)

# ── Time Off (nurses request, admins see in notifications) ─
@app.route("/request-timeoff", methods=["GET", "POST"])
@login_required
def request_timeoff():
    error   = None
    success = None
    my_requests = TimeOffRequest.query.filter_by(user_id=current_user.id)\
                    .order_by(TimeOffRequest.created_at.desc()).all()
    if request.method == "POST":
        start  = request.form.get("start_date", "")
        end    = request.form.get("end_date", "")
        ltype  = request.form.get("leave_type", "Vacation")
        reason = request.form.get("reason", "")
        cov    = request.form.get("coverage", "")
        if not start or not end:
            error = "Start and end dates are required."
        elif date.fromisoformat(start) > date.fromisoformat(end):
            error = "End date must be after start date."
        else:
            req = TimeOffRequest(
                user_id=current_user.id,
                start_date=date.fromisoformat(start),
                end_date=date.fromisoformat(end),
                leave_type=ltype, reason=reason, coverage=cov
            )
            db.session.add(req)
            _notify_admins(
                current_user, "time_off",
                f"{current_user.full_name} requested {ltype} from {start} to {end}."
            )
            db.session.commit()
            success = "Request submitted. Admins have been notified."
            my_requests = TimeOffRequest.query.filter_by(user_id=current_user.id)\
                            .order_by(TimeOffRequest.created_at.desc()).all()
    return render_template("request_timeoff.html",
        my_requests=my_requests, error=error, success=success)

# ── Admin: approve/deny time off ───────────────────────────
@app.route("/timeoff/<int:req_id>/<action>")
@login_required
@admin_required
def handle_timeoff(req_id, action):
    req = TimeOffRequest.query.get_or_404(req_id)
    if action in ("approve", "deny"):
        req.status = "Approved" if action == "approve" else "Denied"
        n = Notification(
            to_user_id=req.user_id,
            from_user_id=current_user.id,
            type="time_off",
            message=f"Your time-off request ({req.start_date} – {req.end_date}) was {req.status.lower()}."
        )
        db.session.add(n)
        db.session.commit()
    return redirect(url_for("admin_dashboard"))

# ── Shift Swap ─────────────────────────────────────────────
@app.route("/shift-swap", methods=["GET", "POST"])
@login_required
def shift_swap():
    error   = None
    success = None
    my_shifts      = Shift.query.filter_by(nurse_id=current_user.id).order_by(Shift.date).all()
    other_nurses   = User.query.filter(User.id != current_user.id).order_by(User.last_name).all()
    sent_requests  = ShiftSwapRequest.query.filter_by(requester_id=current_user.id)\
                        .order_by(ShiftSwapRequest.created_at.desc()).all()

    if request.method == "POST":
        my_shift_id    = request.form.get("my_shift_id") or None
        target_user_id = request.form.get("target_user_id") or None
        message        = request.form.get("message", "")
        req = ShiftSwapRequest(
            requester_id=current_user.id,
            my_shift_id=int(my_shift_id) if my_shift_id else None,
            target_user_id=int(target_user_id) if target_user_id else None,
            message=message
        )
        db.session.add(req)
        target_name = User.query.get(int(target_user_id)).full_name if target_user_id else "another nurse"
        _notify_admins(
            current_user, "shift_swap",
            f"{current_user.full_name} requested a shift swap with {target_name}. {message}"
        )
        db.session.commit()
        success = "Swap request submitted. Admins have been notified."
        sent_requests = ShiftSwapRequest.query.filter_by(requester_id=current_user.id)\
                            .order_by(ShiftSwapRequest.created_at.desc()).all()

    return render_template("shift_swap.html",
        my_shifts=my_shifts, other_nurses=other_nurses,
        sent_requests=sent_requests, error=error, success=success)

# ── Admin: approve/deny swap ───────────────────────────────
@app.route("/swap/<int:req_id>/<action>")
@login_required
@admin_required
def handle_swap(req_id, action):
    req = ShiftSwapRequest.query.get_or_404(req_id)
    if action in ("approve", "deny"):
        req.status = "Approved" if action == "approve" else "Denied"
        n = Notification(
            to_user_id=req.requester_id,
            from_user_id=current_user.id,
            type="shift_swap",
            message=f"Your shift swap request was {req.status.lower()} by {current_user.full_name}."
        )
        db.session.add(n)
        db.session.commit()
    return redirect(url_for("admin_dashboard"))

# ── Admin Dashboard ────────────────────────────────────────
@app.route("/admin-dashboard")
@login_required
@admin_required
def admin_dashboard():
    pending_timeoff = TimeOffRequest.query.filter_by(status="Pending").all()
    pending_swaps   = ShiftSwapRequest.query.filter_by(status="Pending").all()
    nurses          = User.query.order_by(User.last_name).all()
    ward_stats      = db.session.query(
        User.ward, db.func.count(User.id)
    ).group_by(User.ward).all()
    return render_template("admin_dashboard.html",
        pending_timeoff=pending_timeoff, pending_swaps=pending_swaps,
        nurses=nurses, ward_stats=ward_stats)

# ── Reports ────────────────────────────────────────────────
@app.route("/reports")
@login_required
@admin_required
def reports():
    nurses = User.query.order_by(User.last_name).all()
    return render_template("reports.html", nurses=nurses)

@app.errorhandler(403)
def forbidden(e):
    return render_template("403.html"), 403

@app.errorhandler(404)
def not_found(e):
    return render_template("404.html"), 404

if __name__ == "__main__":
    app.run(debug=True, port=int(os.environ.get("PORT", 5000)))
