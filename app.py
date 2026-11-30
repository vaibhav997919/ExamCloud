import os
import random
from datetime import datetime, timedelta, timezone
from functools import wraps
from pathlib import Path

from flask import Flask, jsonify, render_template, request, session
from flask_sqlalchemy import SQLAlchemy
from sqlalchemy import text
from sqlalchemy.exc import IntegrityError
from werkzeug.security import check_password_hash, generate_password_hash


def load_local_env():
    """Load key=value pairs from a local .env file without overriding existing env vars."""
    env_path = Path(__file__).resolve().parent / ".env"
    if not env_path.is_file():
        return
    for raw_line in env_path.read_text(encoding="utf-8").splitlines():
        line = raw_line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, value = line.split("=", 1)
        key = key.strip()
        value = value.strip()
        if len(value) >= 2 and value[0] == value[-1] and value[0] in ("'", '"'):
            value = value[1:-1]
        if key:
            os.environ.setdefault(key, value)


load_local_env()

app = Flask(__name__)
app.config["SECRET_KEY"] = os.environ.get("SECRET_KEY", "change-this-before-deploying")
database_url = os.environ.get("DATABASE_URL", "sqlite:///examcloud.db").strip().strip("'\"")
if database_url.startswith("postgres://"):
    database_url = database_url.replace("postgres://", "postgresql+psycopg://", 1)
elif database_url.startswith("postgresql://"):
    database_url = database_url.replace("postgresql://", "postgresql+psycopg://", 1)
app.config["SQLALCHEMY_DATABASE_URI"] = database_url
app.config["SQLALCHEMY_TRACK_MODIFICATIONS"] = False
if not database_url.startswith("sqlite"):
    app.config["SQLALCHEMY_ENGINE_OPTIONS"] = {"pool_pre_ping": True, "pool_recycle": 300}
app.config["SESSION_COOKIE_HTTPONLY"] = True
app.config["SESSION_COOKIE_SAMESITE"] = "Lax"
app.config["SESSION_COOKIE_SECURE"] = os.environ.get("COOKIE_SECURE", "false").lower() == "true"
db = SQLAlchemy(app)


class User(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    name = db.Column(db.String(100), nullable=False)
    email = db.Column(db.String(180), unique=True, nullable=False, index=True)
    password_hash = db.Column(db.String(255), nullable=False)
    role = db.Column(db.String(20), nullable=False, default="student")
    created_at = db.Column(db.DateTime, default=datetime.utcnow, nullable=False)


class Exam(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    title = db.Column(db.String(160), nullable=False)
    description = db.Column(db.String(500), nullable=False, default="")
    duration_minutes = db.Column(db.Integer, nullable=False, default=15)
    is_published = db.Column(db.Boolean, nullable=False, default=True)
    created_at = db.Column(db.DateTime, default=datetime.utcnow, nullable=False)
    questions = db.relationship("Question", backref="exam", cascade="all, delete-orphan", lazy=True)


class Question(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    exam_id = db.Column(db.Integer, db.ForeignKey("exam.id"), nullable=False)
    prompt = db.Column(db.String(700), nullable=False)
    option_a = db.Column(db.String(250), nullable=False)
    option_b = db.Column(db.String(250), nullable=False)
    option_c = db.Column(db.String(250), nullable=False)
    option_d = db.Column(db.String(250), nullable=False)
    correct_option = db.Column(db.String(1), nullable=False)


class Attempt(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    user_id = db.Column(db.Integer, db.ForeignKey("user.id"), nullable=False)
    exam_id = db.Column(db.Integer, db.ForeignKey("exam.id"), nullable=False)
    started_at = db.Column(db.DateTime, nullable=False, default=datetime.utcnow)
    submitted_at = db.Column(db.DateTime)
    score = db.Column(db.Integer)
    total = db.Column(db.Integer, nullable=False)
    user = db.relationship("User")
    exam = db.relationship("Exam")


class Answer(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    attempt_id = db.Column(db.Integer, db.ForeignKey("attempt.id"), nullable=False)
    question_id = db.Column(db.Integer, db.ForeignKey("question.id"), nullable=False)
    selected_option = db.Column(db.String(1), nullable=False)
    is_correct = db.Column(db.Boolean, nullable=False)


def current_user():
    user_id = session.get("user_id")
    return db.session.get(User, user_id) if user_id else None


def login_required(fn):
    @wraps(fn)
    def wrapped(*args, **kwargs):
        if not current_user():
            return jsonify(error="Please log in first."), 401
        return fn(*args, **kwargs)
    return wrapped


def admin_required(fn):
    @wraps(fn)
    def wrapped(*args, **kwargs):
        user = current_user()
        if not user:
            return jsonify(error="Please log in first."), 401
        if user.role != "admin":
            return jsonify(error="Administrator access required."), 403
        return fn(*args, **kwargs)
    return wrapped


def seed_data():
    admin_email = os.environ.get("ADMIN_EMAIL", "").strip().lower()
    admin_password = os.environ.get("ADMIN_PASSWORD", "")
    if admin_email and admin_password and not User.query.filter_by(email=admin_email).first():
        db.session.add(User(
            name="ExamCloud Admin",
            email=admin_email,
            password_hash=generate_password_hash(admin_password),
            role="admin"
        ))
    if Exam.query.count() == 0:
        exam = Exam(
            title="Cloud Computing Fundamentals",
            description="Test your understanding of cloud concepts, services and deployment.",
            duration_minutes=10,
            is_published=True
        )
        exam.questions = [
            Question(prompt="Which cloud service model provides a platform for deploying applications?",
                     option_a="IaaS", option_b="PaaS", option_c="SaaS", option_d="LAN",
                     correct_option="B"),
            Question(prompt="Which service is used in this project to host the Flask web application?",
                     option_a="Render", option_b="Neon", option_c="Git", option_d="Bootstrap",
                     correct_option="A"),
            Question(prompt="Which database technology is used by ExamCloud?",
                     option_a="MongoDB", option_b="Redis", option_c="PostgreSQL", option_d="SQLite only",
                     correct_option="C"),
            Question(prompt="What does HTTPS help provide?",
                     option_a="Faster CPU", option_b="Encrypted communication", option_c="More RAM", option_d="Database backups",
                     correct_option="B"),
            Question(prompt="Which component handles server-side application logic in this project?",
                     option_a="CSS", option_b="HTML", option_c="Flask", option_d="PNG",
                     correct_option="C"),
        ]
        db.session.add(exam)
    try:
        db.session.commit()
    except IntegrityError:
        db.session.rollback()


def _upsert_answer(attempt_id, question, selected_option, existing_map):
    is_correct = selected_option == question.correct_option
    ans = existing_map.get(question.id)
    if ans:
        ans.selected_option = selected_option
        ans.is_correct = is_correct
    else:
        ans = Answer(
            attempt_id=attempt_id,
            question_id=question.id,
            selected_option=selected_option,
            is_correct=is_correct,
        )
        db.session.add(ans)
        existing_map[question.id] = ans
    return is_correct


@app.get("/")
def index():
    return render_template("index.html")


@app.get("/health")
def health():
    try:
        db.session.execute(text("SELECT 1"))
        return jsonify(status="ok", database="connected"), 200
    except Exception:
        db.session.rollback()
        return jsonify(status="error", database="unavailable"), 503


@app.get("/api/me")
def me():
    user = current_user()
    if not user:
        return jsonify(user=None)
    return jsonify(user={"id": user.id, "name": user.name, "email": user.email, "role": user.role})


@app.post("/api/register")
def register():
    data = request.get_json(silent=True) or {}
    name = str(data.get("name", "")).strip()
    email = str(data.get("email", "")).strip().lower()
    password = str(data.get("password", ""))
    if len(name) < 2 or len(name) > 100 or "@" not in email or len(password) < 8:
        return jsonify(error="Enter a name, valid email and password of at least 8 characters."), 400
    if User.query.filter_by(email=email).first():
        return jsonify(error="An account with this email already exists."), 409
    user = User(name=name, email=email, password_hash=generate_password_hash(password), role="student")
    db.session.add(user)
    db.session.commit()
    session.clear()
    session["user_id"] = user.id
    return jsonify(message="Account created.", user={"id": user.id, "name": user.name, "email": user.email, "role": user.role})


@app.post("/api/login")
def login():
    data = request.get_json(silent=True) or {}
    email = str(data.get("email", "")).strip().lower()
    password = str(data.get("password", ""))
    user = User.query.filter_by(email=email).first()
    if not user or not check_password_hash(user.password_hash, password):
        return jsonify(error="Incorrect email or password."), 401
    session.clear()
    session["user_id"] = user.id
    return jsonify(message="Welcome back.", user={"id": user.id, "name": user.name, "email": user.email, "role": user.role})


@app.post("/api/logout")
def logout():
    session.clear()
    return jsonify(message="Logged out.")


@app.patch("/api/account/profile")
@login_required
def update_profile():
    user = current_user()
    data = request.get_json(silent=True) or {}
    name = str(data.get("name", "")).strip()
    if len(name) < 2 or len(name) > 100:
        return jsonify(error="Name must be between 2 and 100 characters."), 400
    user.name = name
    db.session.commit()
    return jsonify(message="Profile updated.", user={"id": user.id, "name": user.name, "email": user.email, "role": user.role})


@app.post("/api/account/password")
@login_required
def change_password():
    user = current_user()
    data = request.get_json(silent=True) or {}
    current_pw = str(data.get("current_password", ""))
    new_pw = str(data.get("new_password", ""))
    if not check_password_hash(user.password_hash, current_pw):
        return jsonify(error="Current password is incorrect."), 401
    if len(new_pw) < 8:
        return jsonify(error="New password must be at least 8 characters."), 400
    user.password_hash = generate_password_hash(new_pw)
    db.session.commit()
    return jsonify(message="Password updated successfully.")


@app.get("/api/exams")
def exams():
    items = Exam.query.filter_by(is_published=True).order_by(Exam.created_at.desc()).all()
    user = current_user()
    attempts_by_exam = {}
    if user and user.role == "student":
        for a in Attempt.query.filter_by(user_id=user.id).all():
            attempts_by_exam[a.exam_id] = a

    now = datetime.utcnow()
    payload = []
    for e in items:
        attempt = attempts_by_exam.get(e.id)
        status = "available"
        attempt_id = None
        if attempt:
            attempt_id = attempt.id
            if attempt.submitted_at is not None:
                status = "completed"
            elif now <= attempt.started_at + timedelta(minutes=e.duration_minutes):
                status = "in_progress"
            else:
                status = "expired"
        payload.append({
            "id": e.id,
            "title": e.title,
            "description": e.description,
            "duration": e.duration_minutes,
            "question_count": len(e.questions),
            "attempt_status": status,
            "attempt_id": attempt_id,
        })
    return jsonify(exams=payload)


@app.post("/api/exams")
@admin_required
def create_exam():
    data = request.get_json(silent=True) or {}
    title = str(data.get("title", "")).strip()
    description = str(data.get("description", "")).strip()
    is_published = bool(data.get("is_published", True))
    try:
        duration = int(data.get("duration", 15))
    except (TypeError, ValueError):
        duration = 0
    if not title or len(title) > 160 or not 1 <= duration <= 180:
        return jsonify(error="Enter a title and a duration between 1 and 180 minutes."), 400
    exam = Exam(title=title, description=description[:500], duration_minutes=duration, is_published=is_published)
    db.session.add(exam)
    db.session.commit()
    return jsonify(message="Exam created.", exam_id=exam.id)


@app.patch("/api/exams/<int:exam_id>")
@admin_required
def update_exam(exam_id):
    exam = db.session.get(Exam, exam_id)
    if not exam:
        return jsonify(error="Exam not found."), 404
    data = request.get_json(silent=True) or {}
    if "is_published" in data:
        exam.is_published = bool(data["is_published"])
    if "title" in data:
        title = str(data["title"]).strip()
        if not title or len(title) > 160:
            return jsonify(error="Title must be between 1 and 160 characters."), 400
        exam.title = title
    if "description" in data:
        exam.description = str(data["description"]).strip()[:500]
    if "duration" in data:
        try:
            duration = int(data["duration"])
        except (TypeError, ValueError):
            duration = 0
        if not 1 <= duration <= 180:
            return jsonify(error="Duration must be between 1 and 180 minutes."), 400
        exam.duration_minutes = duration
    db.session.commit()
    return jsonify(message="Exam updated.", is_published=exam.is_published)


@app.delete("/api/exams/<int:exam_id>")
@admin_required
def delete_exam(exam_id):
    exam = db.session.get(Exam, exam_id)
    if not exam:
        return jsonify(error="Exam not found."), 404
    attempt_ids = [a.id for a in Attempt.query.filter_by(exam_id=exam.id).all()]
    if attempt_ids:
        Answer.query.filter(Answer.attempt_id.in_(attempt_ids)).delete(synchronize_session=False)
        Attempt.query.filter(Attempt.id.in_(attempt_ids)).delete(synchronize_session=False)
    db.session.delete(exam)
    db.session.commit()
    return jsonify(message="Exam deleted.")


@app.post("/api/exams/<int:exam_id>/questions")
@admin_required
def add_question(exam_id):
    exam = db.session.get(Exam, exam_id)
    if not exam:
        return jsonify(error="Exam not found."), 404
    data = request.get_json(silent=True) or {}
    prompt = str(data.get("prompt", "")).strip()
    options = [str(data.get(k, "")).strip() for k in ("a", "b", "c", "d")]
    correct = str(data.get("correct", "")).strip().upper()
    if not prompt or any(not x for x in options) or correct not in ("A", "B", "C", "D"):
        return jsonify(error="Complete the question, all four options and correct answer."), 400
    q = Question(exam_id=exam.id, prompt=prompt[:700], option_a=options[0][:250],
                 option_b=options[1][:250], option_c=options[2][:250],
                 option_d=options[3][:250], correct_option=correct)
    db.session.add(q)
    db.session.commit()
    return jsonify(message="Question added.", question_id=q.id)


@app.patch("/api/questions/<int:question_id>")
@admin_required
def update_question(question_id):
    q = db.session.get(Question, question_id)
    if not q:
        return jsonify(error="Question not found."), 404
    data = request.get_json(silent=True) or {}
    prompt = str(data.get("prompt", q.prompt)).strip()
    option_a = str(data.get("a", q.option_a)).strip()
    option_b = str(data.get("b", q.option_b)).strip()
    option_c = str(data.get("c", q.option_c)).strip()
    option_d = str(data.get("d", q.option_d)).strip()
    correct = str(data.get("correct", q.correct_option)).strip().upper()
    if not prompt or not all([option_a, option_b, option_c, option_d]) or correct not in ("A", "B", "C", "D"):
        return jsonify(error="Complete the question, all four options and correct answer."), 400
    q.prompt = prompt[:700]
    q.option_a = option_a[:250]
    q.option_b = option_b[:250]
    q.option_c = option_c[:250]
    q.option_d = option_d[:250]
    q.correct_option = correct
    db.session.commit()
    return jsonify(message="Question updated.")


@app.delete("/api/questions/<int:question_id>")
@admin_required
def delete_question(question_id):
    q = db.session.get(Question, question_id)
    if not q:
        return jsonify(error="Question not found."), 404
    Answer.query.filter_by(question_id=q.id).delete(synchronize_session=False)
    db.session.delete(q)
    db.session.commit()
    return jsonify(message="Question deleted.")


@app.post("/api/exams/<int:exam_id>/start")
@login_required
def start_exam(exam_id):
    user = current_user()
    if user.role != "student":
        return jsonify(error="Use a student account to attempt examinations."), 403
    exam = Exam.query.filter_by(id=exam_id, is_published=True).first_or_404()
    questions = Question.query.filter_by(exam_id=exam.id).order_by(Question.id.asc()).all()
    if not questions:
        return jsonify(error="This examination does not have any questions yet."), 400

    existing = Attempt.query.filter_by(user_id=user.id, exam_id=exam.id).first()
    resumed = False
    saved_answers = {}
    if existing:
        if existing.submitted_at is not None:
            return jsonify(error="You have already completed this examination."), 409
        deadline = existing.started_at + timedelta(minutes=exam.duration_minutes)
        if datetime.utcnow() <= deadline:
            attempt = existing
            resumed = True
            saved_answers = {
                str(a.question_id): a.selected_option
                for a in Answer.query.filter_by(attempt_id=attempt.id).all()
            }
        else:
            existing.submitted_at = deadline
            existing.score = 0
            db.session.commit()
            return jsonify(error="Your previous attempt expired and has been closed."), 409
    else:
        attempt = Attempt(user_id=user.id, exam_id=exam.id, total=len(questions))
        db.session.add(attempt)
        db.session.commit()

    # Deterministic per-attempt shuffle keeps order consistent on resume without leaking answers.
    random.Random(attempt.id).shuffle(questions)
    return jsonify(
        attempt_id=attempt.id,
        resumed=resumed,
        saved_answers=saved_answers,
        expires_at=(attempt.started_at + timedelta(minutes=exam.duration_minutes)).replace(tzinfo=timezone.utc).isoformat(),
        questions=[{
            "id": q.id, "prompt": q.prompt,
            "options": {"A": q.option_a, "B": q.option_b, "C": q.option_c, "D": q.option_d}
        } for q in questions]
    )


@app.post("/api/attempts/<int:attempt_id>/save")
@login_required
def save_attempt_answer(attempt_id):
    user = current_user()
    attempt = Attempt.query.filter_by(id=attempt_id, user_id=user.id).first_or_404()
    if attempt.submitted_at is not None:
        return jsonify(error="This examination has already been submitted."), 409
    exam = attempt.exam
    deadline = attempt.started_at + timedelta(minutes=exam.duration_minutes)
    if datetime.utcnow() > deadline + timedelta(seconds=30):
        return jsonify(error="The submission window has expired."), 408

    data = request.get_json(silent=True) or {}
    try:
        question_id = int(data.get("question_id"))
    except (TypeError, ValueError):
        return jsonify(error="Invalid question."), 400
    selected = data.get("option")
    q = Question.query.filter_by(id=question_id, exam_id=exam.id).first()
    if not q:
        return jsonify(error="Question does not belong to this exam."), 404

    if selected is None or str(selected).strip() == "":
        Answer.query.filter_by(attempt_id=attempt.id, question_id=q.id).delete(synchronize_session=False)
        db.session.commit()
        return jsonify(saved=True, cleared=True)

    selected = str(selected).strip().upper()
    if selected not in ("A", "B", "C", "D"):
        return jsonify(error="Invalid option."), 400

    existing_map = {a.question_id: a for a in Answer.query.filter_by(attempt_id=attempt.id).all()}
    _upsert_answer(attempt.id, q, selected, existing_map)
    db.session.commit()
    return jsonify(saved=True)


@app.post("/api/attempts/<int:attempt_id>/submit")
@login_required
def submit_attempt(attempt_id):
    user = current_user()
    attempt = Attempt.query.filter_by(id=attempt_id, user_id=user.id).first_or_404()
    if attempt.submitted_at:
        return jsonify(error="This examination has already been submitted."), 409
    exam = attempt.exam
    deadline = attempt.started_at + timedelta(minutes=exam.duration_minutes)
    now = datetime.utcnow()
    if now > deadline + timedelta(seconds=30):
        attempt.score = 0
        attempt.submitted_at = now
        db.session.commit()
        return jsonify(error="The submission window has expired. Your attempt has been closed with a score of 0."), 408

    data = request.get_json(silent=True) or {}
    submitted = data.get("answers", {})
    if not isinstance(submitted, dict):
        submitted = {}
    questions = Question.query.filter_by(exam_id=exam.id).all()
    existing_map = {a.question_id: a for a in Answer.query.filter_by(attempt_id=attempt.id).all()}
    attempt.total = len(questions)
    score = 0
    for q in questions:
        selected = str(submitted.get(str(q.id), "")).strip().upper()
        if selected not in ("A", "B", "C", "D"):
            prev = existing_map.get(q.id)
            selected = prev.selected_option if prev else ""
        if selected not in ("A", "B", "C", "D"):
            continue
        if _upsert_answer(attempt.id, q, selected, existing_map):
            score += 1
    attempt.score = score
    attempt.submitted_at = now
    db.session.commit()
    return jsonify(
        attempt_id=attempt.id,
        score=score,
        total=attempt.total,
        percentage=round(score / max(attempt.total, 1) * 100, 1),
        passed=score >= (attempt.total * 0.4)
    )


@app.get("/api/attempts/<int:attempt_id>/review")
@login_required
def review_attempt(attempt_id):
    user = current_user()
    attempt = db.session.get(Attempt, attempt_id)
    if not attempt:
        return jsonify(error="Attempt not found."), 404
    if attempt.user_id != user.id and user.role != "admin":
        return jsonify(error="Access denied."), 403
    if attempt.submitted_at is None:
        return jsonify(error="Review is only available after submission."), 400

    questions = Question.query.filter_by(exam_id=attempt.exam_id).order_by(Question.id.asc()).all()
    answers_by_q = {a.question_id: a for a in Answer.query.filter_by(attempt_id=attempt.id).all()}
    items = []
    for q in questions:
        ans = answers_by_q.get(q.id)
        items.append({
            "id": q.id,
            "prompt": q.prompt,
            "options": {"A": q.option_a, "B": q.option_b, "C": q.option_c, "D": q.option_d},
            "selected_option": ans.selected_option if ans else None,
            "correct_option": q.correct_option,
            "is_correct": ans.is_correct if ans else False,
        })
    return jsonify(
        attempt_id=attempt.id,
        exam=attempt.exam.title,
        student_name=attempt.user.name,
        score=attempt.score or 0,
        total=attempt.total,
        percentage=round((attempt.score or 0) / max(attempt.total, 1) * 100, 1),
        passed=(attempt.score or 0) >= (attempt.total * 0.4),
        submitted_at=attempt.submitted_at.strftime("%d %b %Y, %I:%M %p"),
        items=items,
    )


@app.get("/api/results")
@login_required
def results():
    user = current_user()
    completed = Attempt.query.filter(
        Attempt.user_id == user.id,
        Attempt.submitted_at.isnot(None)
    ).order_by(Attempt.submitted_at.desc()).all()
    return jsonify(results=[{
        "attempt_id": a.id,
        "exam_id": a.exam_id,
        "exam": a.exam.title,
        "score": a.score,
        "total": a.total,
        "percentage": round((a.score or 0) / max(a.total, 1) * 100, 1),
        "passed": (a.score or 0) >= (a.total * 0.4),
        "submitted_at": a.submitted_at.strftime("%d %b %Y, %I:%M %p")
    } for a in completed])


@app.get("/api/admin/summary")
@admin_required
def admin_summary():
    completed = Attempt.query.filter(Attempt.submitted_at.isnot(None)).all()
    passed_count = sum(1 for a in completed if (a.score or 0) >= (a.total * 0.4))
    pass_rate = round(passed_count / len(completed) * 100, 1) if completed else 0.0
    return jsonify(
        students=User.query.filter_by(role="student").count(),
        exams=Exam.query.count(),
        attempts=len(completed),
        pass_rate=pass_rate,
    )


@app.get("/api/admin/exams")
@admin_required
def admin_exams():
    items = Exam.query.order_by(Exam.created_at.desc()).all()
    return jsonify(exams=[{
        "id": e.id,
        "title": e.title,
        "description": e.description,
        "duration": e.duration_minutes,
        "is_published": e.is_published,
        "question_count": len(e.questions),
        "questions": [{
            "id": q.id,
            "prompt": q.prompt,
            "option_a": q.option_a,
            "option_b": q.option_b,
            "option_c": q.option_c,
            "option_d": q.option_d,
            "correct_option": q.correct_option,
        } for q in sorted(e.questions, key=lambda x: x.id)]
    } for e in items])


@app.get("/api/admin/results")
@admin_required
def admin_results():
    completed = Attempt.query.filter(
        Attempt.submitted_at.isnot(None)
    ).order_by(Attempt.submitted_at.desc()).limit(200).all()
    return jsonify(results=[{
        "attempt_id": a.id,
        "student_name": a.user.name,
        "student_email": a.user.email,
        "exam": a.exam.title,
        "score": a.score,
        "total": a.total,
        "percentage": round((a.score or 0) / max(a.total, 1) * 100, 1),
        "passed": (a.score or 0) >= (a.total * 0.4),
        "submitted_at": a.submitted_at.strftime("%d %b %Y, %I:%M %p")
    } for a in completed])


@app.delete("/api/admin/attempts/<int:attempt_id>")
@admin_required
def reset_attempt(attempt_id):
    attempt = db.session.get(Attempt, attempt_id)
    if not attempt:
        return jsonify(error="Attempt not found."), 404
    Answer.query.filter_by(attempt_id=attempt.id).delete(synchronize_session=False)
    db.session.delete(attempt)
    db.session.commit()
    return jsonify(message="Student attempt reset. The student can retake this exam.")


@app.get("/api/admin/students")
@admin_required
def admin_students():
    students = User.query.filter_by(role="student").order_by(User.created_at.desc()).all()
    completed_by_user = {}
    for a in Attempt.query.filter(Attempt.submitted_at.isnot(None)).all():
        completed_by_user.setdefault(a.user_id, []).append(a)
    payload = []
    for s in students:
        attempts = completed_by_user.get(s.id, [])
        avg_pct = round(
            sum((a.score or 0) / max(a.total, 1) * 100 for a in attempts) / len(attempts), 1
        ) if attempts else 0.0
        payload.append({
            "id": s.id,
            "name": s.name,
            "email": s.email,
            "joined": s.created_at.strftime("%d %b %Y"),
            "completed_exams": len(attempts),
            "avg_percentage": avg_pct,
        })
    return jsonify(students=payload)


with app.app_context():
    db.create_all()
    seed_data()


if __name__ == "__main__":
    app.run(debug=True)
