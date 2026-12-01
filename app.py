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


SEED_EXAMS = [
    {
        "title": "Cloud Computing Fundamentals",
        "description": "Test your understanding of cloud concepts, services and deployment.",
        "duration": 10,
        "questions": [
            ("Which cloud service model provides a platform for deploying applications?", "IaaS", "PaaS", "SaaS", "LAN", "B"),
            ("Which service is used in this project to host the Flask web application?", "Render", "Neon", "Git", "Bootstrap", "A"),
            ("Which database technology is used by ExamCloud?", "MongoDB", "Redis", "PostgreSQL", "SQLite only", "C"),
            ("What does HTTPS help provide?", "Faster CPU", "Encrypted communication", "More RAM", "Database backups", "B"),
            ("Which component handles server-side application logic in this project?", "CSS", "HTML", "Flask", "PNG", "C"),
        ],
    },
    {
        "title": "Cloud Service Models (IaaS, PaaS, SaaS)",
        "description": "Evaluate your knowledge of Infrastructure, Platform and Software as a Service.",
        "duration": 10,
        "questions": [
            ("Which cloud model gives users direct control over virtual machines, storage and virtual networks?", "SaaS", "IaaS", "FaaS", "DaaS", "B"),
            ("Google Workspace and Microsoft 365 are classic examples of which service model?", "IaaS", "PaaS", "SaaS", "Bare Metal", "C"),
            ("In PaaS, who is primarily responsible for patching and maintaining the underlying operating system?", "End user", "Cloud provider", "Browser vendor", "ISP", "B"),
            ("Which service model minimizes infrastructure management so developers can focus on application code?", "PaaS", "IaaS", "Colocation", "On-premise", "A"),
            ("Amazon EC2 and Google Compute Engine belong to which cloud service category?", "SaaS", "PaaS", "IaaS", "DBaaS", "C"),
        ],
    },
    {
        "title": "Cloud Deployment Models",
        "description": "Assess public, private, hybrid and community cloud architectures.",
        "duration": 10,
        "questions": [
            ("Which deployment model shares cloud infrastructure among the general public over the internet?", "Private Cloud", "Public Cloud", "Air-gapped Cloud", "Localhost", "B"),
            ("A bank keeping sensitive customer records on-premise while bursting web traffic to AWS uses a:", "Public Cloud", "Community Cloud", "Hybrid Cloud", "Personal Cloud", "C"),
            ("Which deployment model offers dedicated infrastructure exclusively for a single organization?", "Public Cloud", "Private Cloud", "Multi-tenant SaaS", "Edge Cache", "B"),
            ("Which deployment model is shared by organizations with common compliance or regulatory goals?", "Community Cloud", "Private Cloud", "Public Cloud", "Desktop Virtualization", "A"),
            ("Cloud bursting is a primary benefit of which cloud deployment model?", "Offline Cloud", "Hybrid Cloud", "Single-server LAN", "Static Hosting", "B"),
        ],
    },
    {
        "title": "Virtualization & Hypervisors",
        "description": "Test concepts of Type-1/Type-2 hypervisors, VMs, CPU/RAM isolation and snapshots.",
        "duration": 10,
        "questions": [
            ("Which type of hypervisor runs directly on physical server hardware without a host OS?", "Type 2 Hypervisor", "Type 1 Hypervisor", "Application Container", "Browser Sandbox", "B"),
            ("VMware ESXi and KVM are examples of:", "Type 1 Hypervisors", "SaaS Email Clients", "Relational Databases", "Load Balancers", "A"),
            ("What software component abstracts physical hardware so multiple VMs can share one host?", "Compiler", "Hypervisor", "DNS Resolver", "Firewall", "B"),
            ("Which VirtualBox or VMware category represents a hosted hypervisor running on Windows or macOS?", "Type 1", "Type 2", "Microkernel", "Unikernel", "B"),
            ("Saving the exact state, memory and disk of a running VM for quick rollback is called a:", "Partition", "Snapshot", "Subnet", "Handshake", "B"),
        ],
    },
    {
        "title": "Containerization, Docker & Kubernetes",
        "description": "Covers Docker images, containers, cgroups, namespaces and orchestration.",
        "duration": 10,
        "questions": [
            ("How do Docker containers isolate processes and networks while sharing the host OS kernel?", "Separate BIOS", "Linux namespaces and cgroups", "Dual booting", "Physical NICs", "B"),
            ("Which file defines the instructions to build a Docker container image?", "Procfile", "Dockerfile", "requirements.txt", "package.json", "B"),
            ("Which Docker command lists running containers along with live CPU and memory usage?", "docker stats", "docker build", "docker pull", "docker login", "A"),
            ("Which open-source platform automates deployment, scaling and healing of containerized workloads?", "SQLite", "Kubernetes", "Git", "Bootstrap", "B"),
            ("Compared to full Virtual Machines, containers generally have:", "Larger image size and slower boot", "Smaller footprint and faster startup", "Separate guest OS kernels", "No network isolation", "B"),
        ],
    },
    {
        "title": "Cloud Storage & Managed Databases",
        "description": "Covers object, block, file storage and serverless PostgreSQL databases.",
        "duration": 10,
        "questions": [
            ("Amazon S3 and Google Cloud Storage are primarily examples of:", "Block Storage", "Object Storage", "CPU Cache", "Swap Memory", "B"),
            ("Which storage type attaches directly to a virtual machine like a raw hard drive for OS and DB volumes?", "Object Storage", "Block Storage", "CDN Edge", "DNS Zone", "B"),
            ("Why is SSL/TLS (sslmode=require) used when connecting an app to Neon PostgreSQL?", "To compress HTML", "To encrypt database traffic in transit", "To bypass authentication", "To disable indexes", "B"),
            ("What feature allows SQLAlchemy to verify a database connection before using it after idle time?", "pool_pre_ping", "debug=True", "COOKIE_SECURE", "random.shuffle", "A"),
            ("Which SQL statement is commonly executed by a /health endpoint to verify DB connectivity?", "DROP TABLE", "SELECT 1", "TRUNCATE", "ALTER USER", "B"),
        ],
    },
    {
        "title": "Cloud Networking & Load Balancing",
        "description": "Test understanding of VPCs, subnets, DNS, CDNs and traffic distribution.",
        "duration": 10,
        "questions": [
            ("Which component distributes incoming user requests across multiple healthy backend instances?", "Load Balancer", "Hypervisor", "Text Editor", "Package Manager", "A"),
            ("What does a Virtual Private Cloud (VPC) provide in cloud computing?", "Free domain names", "Logically isolated virtual network", "Automated unit tests", "Local SQLite files", "B"),
            ("Which service caches static content at edge locations closer to end users to reduce latency?", "CDN", "ORM", "SSH", "SMTP", "A"),
            ("Which protocol translates human-readable domain names like render.com into IP addresses?", "HTTP", "DNS", "FTP", "ARP", "B"),
            ("Why are internal backend databases placed in private networks without public exposure?", "To improve CSS styling", "To reduce attack surface and enforce isolation", "To increase image resolution", "To disable TLS", "B"),
        ],
    },
    {
        "title": "Cloud Security, IAM & Encryption",
        "description": "Covers shared responsibility, IAM, hashing, cookies and secret management.",
        "duration": 10,
        "questions": [
            ("In the Cloud Shared Responsibility Model, who is responsible for securing customer application code and data?", "Hardware vendor", "Customer / Application owner", "Internet router", "ISP", "B"),
            ("Why should passwords be stored using salted hashes instead of plain text?", "To shorten passwords", "To protect credentials if database records are exposed", "To avoid HTTPS", "To speed up CSS", "B"),
            ("Which HTTP cookie flag prevents client-side JavaScript from reading the session cookie?", "HttpOnly", "Max-Age", "Domain", "Path", "A"),
            ("What does the Principle of Least Privilege in IAM recommend?", "Grant admin rights to all users", "Grant only the minimum permissions required", "Share root passwords", "Disable authentication", "B"),
            ("Where should production secrets like DATABASE_URL and SECRET_KEY be stored?", "Hardcoded in app.py", "Committed in GitHub", "Environment variables", "HTML comments", "C"),
        ],
    },
    {
        "title": "Serverless Computing & Cloud PaaS Deployment",
        "description": "Covers FaaS, autoscaling, Gunicorn WSGI, Procfile and PaaS workflows.",
        "duration": 10,
        "questions": [
            ("In serverless computing (FaaS), how is compute usage typically billed?", "Fixed yearly hardware lease", "Per execution and compute duration", "Per HTML tag", "By monitor size", "B"),
            ("Which WSGI server is configured in ExamCloud's Procfile to run Flask in production on Render?", "Flask dev server", "Gunicorn", "Apache Tomcat", "Nginx only", "B"),
            ("What does horizontal scaling (scaling out) mean in cloud architecture?", "Upgrading one server's CPU", "Adding more server instances to handle load", "Deleting database tables", "Lowering RAM limits", "B"),
            ("Why do PaaS platforms like Render use a /health endpoint?", "To style buttons", "To monitor instance readiness and database health", "To store user passwords", "To compile Python to C", "B"),
            ("What is the role of .python-version or runtime configuration during a PaaS build?", "Sets CSS font colors", "Pins the exact Python interpreter version", "Creates SQL tables", "Generates SSL certificates", "B"),
        ],
    },
]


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
    existing_titles = {row[0] for row in db.session.query(Exam.title).all()}
    for spec in SEED_EXAMS:
        if spec["title"] in existing_titles:
            continue
        exam = Exam(
            title=spec["title"],
            description=spec["description"],
            duration_minutes=spec["duration"],
            is_published=True,
        )
        exam.questions = [
            Question(
                prompt=prompt,
                option_a=opt_a,
                option_b=opt_b,
                option_c=opt_c,
                option_d=opt_d,
                correct_option=correct,
            )
            for prompt, opt_a, opt_b, opt_c, opt_d, correct in spec["questions"]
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
