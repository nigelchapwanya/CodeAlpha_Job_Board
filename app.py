import os
from functools import wraps
from flask import Flask, render_template, request, redirect, url_for, session, flash, send_from_directory, abort
from werkzeug.security import generate_password_hash, check_password_hash
from werkzeug.utils import secure_filename

import sqlite3

from database import init_db, get_db

BASE_DIR = os.path.abspath(os.path.dirname(__file__))
UPLOAD_FOLDER = os.path.join(BASE_DIR, "uploads")
ALLOWED_EXTENSIONS = {"pdf", "doc", "docx"}

app = Flask(__name__)
app.config["SECRET_KEY"] = os.environ.get("SECRET_KEY", "change-this-secret-key-in-production")
app.config["UPLOAD_FOLDER"] = UPLOAD_FOLDER
app.config["MAX_CONTENT_LENGTH"] = 8 * 1024 * 1024

os.makedirs(UPLOAD_FOLDER, exist_ok=True)
init_db()
app.teardown_appcontext(__import__('database').close_db)


def allowed_file(filename):
    return "." in filename and filename.rsplit(".", 1)[1].lower() in ALLOWED_EXTENSIONS


def current_user():
    if "user_id" not in session:
        return None
    db = get_db()
    return db.execute(
        "SELECT id, name, email, role, created_at FROM users WHERE id = ?",
        (session["user_id"],),
    ).fetchone()


@app.context_processor
def inject_globals():
    return {"current_user": current_user()}


def login_required(view):
    @wraps(view)
    def wrapped(*args, **kwargs):
        if "user_id" not in session:
            flash("Please log in to continue.", "warning")
            return redirect(url_for("login", next=request.path))
        return view(*args, **kwargs)
    return wrapped


def role_required(*roles):
    def decorator(view):
        @wraps(view)
        def wrapped(*args, **kwargs):
            user = current_user()
            if not user:
                flash("Please log in to continue.", "warning")
                return redirect(url_for("login"))
            if user["role"] not in roles:
                flash("You do not have permission to access that page.", "danger")
                return redirect(url_for("dashboard"))
            return view(*args, **kwargs)
        return wrapped
    return decorator


@app.route("/")
def index():
    db = get_db()
    jobs = db.execute(
        """SELECT jobs.*, users.name AS employer_name
           FROM jobs JOIN users ON users.id = jobs.employer_id
           WHERE jobs.status = 'Open'
           ORDER BY jobs.created_at DESC LIMIT 6"""
    ).fetchall()
    return render_template("index.html", jobs=jobs)


@app.route("/register", methods=["GET", "POST"])
def register():
    if request.method == "POST":
        name = request.form.get("name", "").strip()
        email = request.form.get("email", "").strip().lower()
        password = request.form.get("password", "")
        role = request.form.get("role", "")

        if not name or not email or not password or role not in {"candidate", "employer"}:
            flash("Please complete all required fields.", "danger")
            return render_template("register.html")
        if len(password) < 6:
            flash("Password must be at least 6 characters.", "danger")
            return render_template("register.html")

        db = get_db()
        try:
            db.execute(
                "INSERT INTO users (name, email, password_hash, role) VALUES (?, ?, ?, ?)",
                (name, email, generate_password_hash(password), role),
            )
            db.commit()
        except sqlite3.IntegrityError:
            flash("That email is already registered.", "danger")
            return render_template("register.html")

        flash("Registration successful. Please log in.", "success")
        return redirect(url_for("login"))
    return render_template("register.html")


@app.route("/login", methods=["GET", "POST"])
def login():
    if request.method == "POST":
        email = request.form.get("email", "").strip().lower()
        password = request.form.get("password", "")
        db = get_db()
        user = db.execute("SELECT * FROM users WHERE email = ?", (email,)).fetchone()

        if not user or not check_password_hash(user["password_hash"], password):
            flash("Invalid email or password.", "danger")
            return render_template("login.html")

        session.clear()
        session["user_id"] = user["id"]
        session["role"] = user["role"]
        flash(f"Welcome back, {user['name']}!", "success")
        return redirect(url_for("dashboard"))
    return render_template("login.html")


@app.route("/logout")
def logout():
    session.clear()
    flash("You have been logged out.", "success")
    return redirect(url_for("index"))


@app.route("/dashboard")
@login_required
def dashboard():
    role = current_user()["role"]
    if role == "candidate":
        return redirect(url_for("candidate_dashboard"))
    if role == "employer":
        return redirect(url_for("employer_dashboard"))
    return redirect(url_for("admin_dashboard"))


@app.route("/jobs")
def jobs():
    db = get_db()
    search = request.args.get("q", "").strip()
    job_type = request.args.get("job_type", "").strip()
    sql = """SELECT jobs.*, users.name AS employer_name
             FROM jobs JOIN users ON users.id = jobs.employer_id
             WHERE jobs.status = 'Open'"""
    params = []
    if search:
        sql += " AND (jobs.title LIKE ? OR jobs.description LIKE ? OR jobs.location LIKE ?)"
        like = f"%{search}%"
        params.extend([like, like, like])
    if job_type:
        sql += " AND jobs.job_type = ?"
        params.append(job_type)
    sql += " ORDER BY jobs.created_at DESC"
    job_rows = db.execute(sql, params).fetchall()
    return render_template("jobs.html", jobs=job_rows, search=search, job_type=job_type)


@app.route("/jobs/<int:job_id>")
def job_details(job_id):
    db = get_db()
    job = db.execute(
        """SELECT jobs.*, users.name AS employer_name, users.email AS employer_email
           FROM jobs JOIN users ON users.id = jobs.employer_id
           WHERE jobs.id = ?""",
        (job_id,),
    ).fetchone()
    if not job:
        abort(404)

    already_applied = False
    if session.get("role") == "candidate":
        already_applied = db.execute(
            "SELECT 1 FROM applications WHERE job_id = ? AND candidate_id = ?",
            (job_id, session["user_id"]),
        ).fetchone() is not None
    return render_template("job_details.html", job=job, already_applied=already_applied)


@app.route("/jobs/<int:job_id>/apply", methods=["GET", "POST"])
@role_required("candidate")
def apply(job_id):
    db = get_db()
    job = db.execute("SELECT * FROM jobs WHERE id = ?", (job_id,)).fetchone()
    if not job:
        abort(404)
    if job["status"] != "Open":
        flash("This job is closed and no longer accepting applications.", "warning")
        return redirect(url_for("job_details", job_id=job_id))

    existing = db.execute(
        "SELECT 1 FROM applications WHERE job_id = ? AND candidate_id = ?",
        (job_id, session["user_id"]),
    ).fetchone()
    if existing:
        flash("You have already applied for this job.", "warning")
        return redirect(url_for("job_details", job_id=job_id))

    if request.method == "POST":
        cover_letter = request.form.get("cover_letter", "").strip()
        resume = request.files.get("resume")

        if not resume or not resume.filename:
            flash("Please upload a resume.", "danger")
            return render_template("apply.html", job=job)
        if not allowed_file(resume.filename):
            flash("Resume must be PDF, DOC, or DOCX.", "danger")
            return render_template("apply.html", job=job)

        safe_name = secure_filename(resume.filename)
        stored_name = f"{session['user_id']}_{job_id}_{safe_name}"
        resume.save(os.path.join(UPLOAD_FOLDER, stored_name))

        try:
            db.execute(
                """INSERT INTO applications
                   (job_id, candidate_id, resume, cover_letter, status)
                   VALUES (?, ?, ?, ?, 'Pending')""",
                (job_id, session["user_id"], stored_name, cover_letter),
            )
            db.commit()
        except sqlite3.IntegrityError:
            try:
                os.remove(os.path.join(UPLOAD_FOLDER, stored_name))
            except OSError:
                pass
            flash("You have already applied for this job.", "warning")
            return redirect(url_for("job_details", job_id=job_id))

        flash("Application submitted successfully.", "success")
        return redirect(url_for("candidate_dashboard"))

    return render_template("apply.html", job=job)


@app.route("/candidate/dashboard")
@role_required("candidate")
def candidate_dashboard():
    db = get_db()
    applications = db.execute(
        """SELECT applications.*, jobs.title, jobs.location, jobs.job_type,
                  users.name AS employer_name
           FROM applications
           JOIN jobs ON jobs.id = applications.job_id
           JOIN users ON users.id = jobs.employer_id
           WHERE applications.candidate_id = ?
           ORDER BY applications.applied_at DESC""",
        (session["user_id"],),
    ).fetchall()
    stats = {
        "total": len(applications),
        "pending": sum(a["status"] == "Pending" for a in applications),
        "shortlisted": sum(a["status"] == "Shortlisted" for a in applications),
        "accepted": sum(a["status"] == "Accepted" for a in applications),
    }
    return render_template("candidate_dashboard.html", applications=applications, stats=stats)


@app.route("/employer/dashboard")
@role_required("employer")
def employer_dashboard():
    db = get_db()
    jobs_rows = db.execute(
        """SELECT jobs.*,
                  (SELECT COUNT(*) FROM applications WHERE applications.job_id = jobs.id) AS application_count
           FROM jobs WHERE employer_id = ? ORDER BY created_at DESC""",
        (session["user_id"],),
    ).fetchall()
    stats = {
        "jobs": len(jobs_rows),
        "open": sum(j["status"] == "Open" for j in jobs_rows),
        "applications": sum(j["application_count"] for j in jobs_rows),
    }
    return render_template("employer_dashboard.html", jobs=jobs_rows, stats=stats)


def validate_job_form(form):
    fields = {
        "title": form.get("title", "").strip(),
        "description": form.get("description", "").strip(),
        "location": form.get("location", "").strip(),
        "job_type": form.get("job_type", "").strip(),
        "salary": form.get("salary", "").strip(),
        "requirements": form.get("requirements", "").strip(),
        "status": form.get("status", "Open").strip(),
    }
    if not fields["title"] or not fields["description"] or not fields["location"] or not fields["job_type"]:
        return None, "Title, description, location, and job type are required."
    if fields["job_type"] not in {"Full-time", "Part-time", "Internship", "Contract", "Remote"}:
        return None, "Invalid job type."
    if fields["status"] not in {"Open", "Closed"}:
        return None, "Invalid job status."
    return fields, None


@app.route("/employer/jobs/new", methods=["GET", "POST"])
@role_required("employer")
def post_job():
    if request.method == "POST":
        fields, error = validate_job_form(request.form)
        if error:
            flash(error, "danger")
            return render_template("post_job.html")
        db = get_db()
        db.execute(
            """INSERT INTO jobs
               (employer_id, title, description, location, job_type, salary, requirements, status)
               VALUES (?, ?, ?, ?, ?, ?, ?, ?)""",
            (session["user_id"], fields["title"], fields["description"], fields["location"],
             fields["job_type"], fields["salary"], fields["requirements"], fields["status"]),
        )
        db.commit()
        flash("Job posted successfully.", "success")
        return redirect(url_for("employer_dashboard"))
    return render_template("post_job.html")


@app.route("/employer/jobs/<int:job_id>/edit", methods=["GET", "POST"])
@role_required("employer")
def edit_job(job_id):
    db = get_db()
    job = db.execute(
        "SELECT * FROM jobs WHERE id = ? AND employer_id = ?",
        (job_id, session["user_id"]),
    ).fetchone()
    if not job:
        abort(404)

    if request.method == "POST":
        fields, error = validate_job_form(request.form)
        if error:
            flash(error, "danger")
            return render_template("edit_job.html", job=job)
        db.execute(
            """UPDATE jobs SET title=?, description=?, location=?, job_type=?,
               salary=?, requirements=?, status=? WHERE id=? AND employer_id=?""",
            (fields["title"], fields["description"], fields["location"], fields["job_type"],
             fields["salary"], fields["requirements"], fields["status"], job_id, session["user_id"]),
        )
        db.commit()
        flash("Job updated successfully.", "success")
        return redirect(url_for("employer_dashboard"))
    return render_template("edit_job.html", job=job)


@app.route("/employer/jobs/<int:job_id>/delete", methods=["POST"])
@role_required("employer")
def delete_job(job_id):
    db = get_db()
    job = db.execute(
        "SELECT id FROM jobs WHERE id = ? AND employer_id = ?",
        (job_id, session["user_id"]),
    ).fetchone()
    if not job:
        abort(404)
    db.execute("DELETE FROM applications WHERE job_id = ?", (job_id,))
    db.execute("DELETE FROM jobs WHERE id = ? AND employer_id = ?", (job_id, session["user_id"]))
    db.commit()
    flash("Job deleted.", "success")
    return redirect(url_for("employer_dashboard"))


@app.route("/employer/jobs/<int:job_id>/applications")
@role_required("employer")
def applications(job_id):
    db = get_db()
    job = db.execute(
        "SELECT * FROM jobs WHERE id = ? AND employer_id = ?",
        (job_id, session["user_id"]),
    ).fetchone()
    if not job:
        abort(404)
    rows = db.execute(
        """SELECT applications.*, users.name AS candidate_name, users.email AS candidate_email
           FROM applications JOIN users ON users.id = applications.candidate_id
           WHERE applications.job_id = ? ORDER BY applications.applied_at DESC""",
        (job_id,),
    ).fetchall()
    return render_template("applications.html", job=job, applications=rows)


@app.route("/employer/applications/<int:application_id>/status", methods=["POST"])
@role_required("employer")
def update_application_status(application_id):
    new_status = request.form.get("status", "")
    valid_statuses = {"Pending", "Reviewed", "Shortlisted", "Rejected", "Accepted"}
    if new_status not in valid_statuses:
        flash("Invalid application status.", "danger")
        return redirect(url_for("employer_dashboard"))

    db = get_db()
    row = db.execute(
        """SELECT applications.job_id FROM applications
           JOIN jobs ON jobs.id = applications.job_id
           WHERE applications.id = ? AND jobs.employer_id = ?""",
        (application_id, session["user_id"]),
    ).fetchone()
    if not row:
        abort(404)
    db.execute("UPDATE applications SET status = ? WHERE id = ?", (new_status, application_id))
    db.commit()
    flash("Application status updated.", "success")
    return redirect(url_for("applications", job_id=row["job_id"]))


@app.route("/admin")
@role_required("admin")
def admin_dashboard():
    db = get_db()
    total_users = db.execute("SELECT COUNT(*) AS n FROM users").fetchone()["n"]
    candidates = db.execute("SELECT COUNT(*) AS n FROM users WHERE role='candidate'").fetchone()["n"]
    employers = db.execute("SELECT COUNT(*) AS n FROM users WHERE role='employer'").fetchone()["n"]
    total_jobs = db.execute("SELECT COUNT(*) AS n FROM jobs").fetchone()["n"]
    total_apps = db.execute("SELECT COUNT(*) AS n FROM applications").fetchone()["n"]
    recent_jobs = db.execute(
        """SELECT jobs.*, users.name AS employer_name
           FROM jobs JOIN users ON users.id = jobs.employer_id
           ORDER BY jobs.created_at DESC LIMIT 8"""
    ).fetchall()
    stats = {
        "users": total_users, "candidates": candidates, "employers": employers,
        "jobs": total_jobs, "applications": total_apps
    }
    return render_template("admin_dashboard.html", stats=stats, recent_jobs=recent_jobs)


@app.route("/admin/users")
@role_required("admin")
def admin_users():
    db = get_db()
    users = db.execute(
        "SELECT id, name, email, role, created_at FROM users ORDER BY created_at DESC"
    ).fetchall()
    return render_template("admin_users.html", users=users)


@app.route("/uploads/<path:filename>")
@role_required("employer", "admin")
def uploaded_file(filename):
    # Employers should only access files belonging to applications for their own jobs.
    db = get_db()
    row = db.execute(
        """SELECT applications.id, jobs.employer_id
           FROM applications JOIN jobs ON jobs.id = applications.job_id
           WHERE applications.resume = ?""",
        (filename,),
    ).fetchone()
    if not row:
        abort(404)
    user = current_user()
    if user["role"] != "admin" and row["employer_id"] != user["id"]:
        abort(403)
    return send_from_directory(UPLOAD_FOLDER, filename, as_attachment=True)


@app.errorhandler(413)
def too_large(_):
    flash("The uploaded file is too large. Maximum size is 8 MB.", "danger")
    return redirect(request.referrer or url_for("index"))


@app.errorhandler(404)
def not_found(_):
    return render_template("base.html", error_title="Page not found",
                           error_message="The page you requested could not be found."), 404


if __name__ == "__main__":
    app.run(debug=True)
