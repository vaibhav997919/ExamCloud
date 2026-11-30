# ExamCloud – Cloud-Based Online Examination System

A compact, one-page examination portal built with Flask, SQLAlchemy and PostgreSQL. Designed for ALA 1 – Cloud Service Deployment.

## Features
- One-page responsive landing/dashboard UI
- Student self-registration and login
- Admin login provisioned through environment variables
- Published examination listing
- MCQ exam modal with countdown
- Server-side scoring and result persistence
- Admin can create examinations
- Health endpoint at `/health`
- PostgreSQL in production; SQLite fallback for local development

## Requirements
- Python 3.10+
- Git
- Neon account
- Render account

## Run locally

```bash
python -m venv .venv
# Windows:
.venv\Scripts\activate
# macOS/Linux:
source .venv/bin/activate

pip install -r requirements.txt
```

Copy `.env.example` to `.env`, then set values. For local Windows PowerShell:

```powershell
$env:SECRET_KEY="a-long-random-secret"
$env:ADMIN_EMAIL="admin@example.com"
$env:ADMIN_PASSWORD="ChangeThisStrongPassword123!"
python app.py
```

Open http://127.0.0.1:5000

For local development without `DATABASE_URL`, SQLite is used automatically. To test PostgreSQL locally, set `DATABASE_URL` to your Neon connection string.

## Neon setup
1. Create a project at https://neon.tech/
2. Create/select a database.
3. Open the Connect panel and copy the PostgreSQL connection string.
4. Keep the connection string private. Do not commit it to GitHub.
5. Use the connection string as `DATABASE_URL` in Render. Include `sslmode=require` if it is not already present.

## Render deployment
1. Push this folder to a GitHub repository.
2. In Render, select **New + → Web Service** and connect the repository.
3. Configure:
   - Runtime: Python
   - Build command: `pip install -r requirements.txt`
   - Start command: `gunicorn app:app`
   - Health check path: `/health`
4. Add environment variables:
   - `DATABASE_URL` = Neon connection string
   - `SECRET_KEY` = long random secret
   - `ADMIN_EMAIL` = your admin email
   - `ADMIN_PASSWORD` = strong admin password
   - `COOKIE_SECURE` = `true`
5. Deploy and open the Render URL.
6. Test `/health`, student registration, admin login and exam submission.

## Admin usage
Set `ADMIN_EMAIL` and `ADMIN_PASSWORD` before the first deployment. On startup, ExamCloud creates this admin account if it does not already exist. Log in using those credentials. Admin users can create exams from the dashboard.

The initial demo exam is seeded automatically if the database has no exams. It includes five sample cloud-computing questions.

## Important implementation notes
- The server stores password hashes, not plain-text passwords.
- Correct answers are not sent to the browser.
- Exam results are calculated on the server.
- One attempt per student per exam is enforced by application logic.
- The current version is an academic demonstration, not a production high-stakes examination platform. Before real institutional use, add CSRF protection, rate limiting, stronger exam concurrency/locking, audit review, database migrations and a formal privacy/security review.
- Admin question authoring UI is intentionally kept small in this first version. Exams can be created in the admin panel; questions for additional exams can be added using the `/api/exams/<id>/questions` admin endpoint. The seeded demo exam is ready to attempt.

## API overview
- `GET /` – one-page website
- `GET /health` – application/database health
- `GET /api/me` – current session
- `POST /api/register` – student registration
- `POST /api/login` – login
- `POST /api/logout` – logout
- `GET /api/exams` – published exams
- `POST /api/exams` – admin creates exam
- `POST /api/exams/<id>/questions` – admin adds MCQ
- `POST /api/exams/<id>/start` – student starts exam
- `POST /api/attempts/<id>/submit` – student submits answers
- `GET /api/results` – current student's results
- `GET /api/admin/summary` – admin counts

## Demo flow for ALA 1
1. Open the public Render URL.
2. Register a student account.
3. Start the Cloud Computing Fundamentals demo exam.
4. Answer questions and submit.
5. Show the result and refresh the page.
6. Log in as admin and create another exam.
7. Show Render deployment, logs and `/health`.
8. Show Neon tables and persisted student/attempt/result data.
