# Smart Hostel Management System — Backend

FastAPI backend for the Smart Hostel Management System, deployed on **Render**, using **Supabase** (PostgreSQL + Auth) and **Resend** (Email OTP registration).

- **Repository:** `https://github.com/projectnielit123-sudo/backend.git`
- **Note:** YOLOv8 face-detection/recognition is excluded and reserved for a future phase.

## Local Development

```bash
python -m venv .venv
.venv\Scripts\activate
pip install -r requirements.txt
copy .env.example .env
uvicorn app.main:app --reload --port 8000
```

## Database Setup

Run [`sql/schema.sql`](sql/schema.sql) in the Supabase SQL Editor.

## Render Deployment

Configured via [`render.yaml`](render.yaml) (`uvicorn app.main:app --host 0.0.0.0 --port $PORT`).
