# CodeAlpha Job Board

A complete Flask + SQLite job board platform built for the CodeAlpha Backend Development Internship Task 2.

## Features

- Responsive professional job-board interface
- Candidate and employer registration
- Secure Werkzeug password hashing
- Session-based authentication and role-based access control
- Candidate job search and job-type filtering
- Job detail pages and applications
- PDF/DOC/DOCX resume uploads using `secure_filename`
- Duplicate application prevention with a database UNIQUE constraint
- Candidate application tracking and status display
- Employer job CRUD with ownership checks
- Open/closed job status
- Employer applicant management and status updates
- Default administrator account
- Admin dashboard statistics and user management
- SQLite database initialized automatically

## Technologies

- Python 3.10+
- Flask
- SQLite
- HTML5
- CSS3
- JavaScript
- Werkzeug

## Installation

### 1. Create a virtual environment

Windows PowerShell:

```powershell
python -m venv venv
.\venv\Scripts\Activate.ps1
```

macOS/Linux:

```bash
python3 -m venv venv
source venv/bin/activate
```

### 2. Install dependencies

```bash
pip install -r requirements.txt
```

### 3. Run the application

```bash
python app.py
```

Open:

http://127.0.0.1:5000

The SQLite database `job_board.db` and the default admin account are created automatically on startup.

## Default Admin

- Email: `admin@jobboard.local`
- Password: `Admin123!`

Change the default credential before using the project in a real production environment.

## Database

The application uses SQLite and creates `job_board.db` in the project root. Tables and indexes are created automatically by `database.py`.

Tables:

- `users`
- `jobs`
- `applications`

Foreign keys are enabled and applications have a UNIQUE constraint on `(job_id, candidate_id)`.

## Resume Uploads

Accepted resume extensions:

- `.pdf`
- `.doc`
- `.docx`

Uploads are limited to 8 MB and saved under `uploads/`. Uploaded files and the SQLite database are excluded from Git through `.gitignore`.

## Security Notes

- Passwords are never stored as plain text.
- `generate_password_hash` and `check_password_hash` are used for credentials.
- File names are sanitized with `secure_filename`.
- Candidate, employer, and admin routes are protected by role checks.
- Employers can only modify their own jobs and manage applications for their own jobs.
- Resume downloads are authorized against the owning employer/admin.
- For production deployment, set a strong `SECRET_KEY` environment variable and turn off Flask debug mode.

## GitHub Deployment Notes

Do not commit:

- `venv/`
- `job_board.db`
- uploaded resumes
- `.env`

The included `.gitignore` already covers these files.

For a hosted deployment, use a production WSGI server such as Gunicorn and configure persistent storage for SQLite/uploads if the hosting platform does not provide a persistent filesystem.

Example production dependency:

```bash
pip install gunicorn
gunicorn app:app
```

## Main Test Flow

1. Register a candidate.
2. Register an employer.
3. Log in as employer and post an Open job.
4. Log in as candidate, search/filter the job, and apply with a PDF/DOC/DOCX resume.
5. Confirm duplicate applications are blocked.
6. Log in as employer and open the applicant list.
7. Download the candidate resume and change application status.
8. Log in as candidate and verify the status appears on the dashboard.
9. Log in as admin and review dashboard statistics and users.
