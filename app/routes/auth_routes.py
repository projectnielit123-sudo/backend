import hashlib
import secrets
from datetime import datetime, timedelta, timezone
from fastapi import APIRouter, Depends, HTTPException, status
from pydantic import BaseModel, EmailStr
import resend
from app.config import get_settings
from app.deps import get_current_user
from app.supabase_client import get_supabase_admin

router = APIRouter(prefix="/api/auth", tags=["Auth"])


class SendOtpRequest(BaseModel):
    email: EmailStr


class VerifyOtpRegisterRequest(BaseModel):
    email: EmailStr
    otp: str
    password: str
    full_name: str
    phone: str | None = None
    roll_number: str | None = None
    department: str | None = None
    academic_year: int | None = None


def _hash_otp(email: str, otp: str) -> str:
    return hashlib.sha256(f"{email.lower()}:{otp}".encode("utf-8")).hexdigest()


@router.post("/send-otp")
def send_registration_otp(payload: SendOtpRequest):
    """Generate a 6-digit OTP and send it via Resend for email registration."""
    settings = get_settings()
    if not settings.resend_api_key:
        raise HTTPException(status_code=500, detail="RESEND_API_KEY is not configured")

    otp = f"{secrets.randbelow(1_000_000):06d}"
    expires_at = (datetime.now(timezone.utc) + timedelta(minutes=10)).isoformat()

    supabase = get_supabase_admin()
    supabase.table("email_otps").insert({
        "email": payload.email.lower(),
        "otp_hash": _hash_otp(payload.email, otp),
        "purpose": "registration",
        "expires_at": expires_at,
    }).execute()

    resend.api_key = settings.resend_api_key
    resend.Emails.send({
        "from": settings.resend_from_email,
        "to": [payload.email],
        "subject": "Smart HMS - Your Registration OTP",
        "html": (
            f"<h2>Smart Hostel Management System</h2>"
            f"<p>Your verification code is: <strong style='font-size:20px'>{otp}</strong></p>"
            f"<p>This code expires in 10 minutes.</p>"
        ),
    })

    return {"message": "OTP sent to email"}


@router.post("/verify-otp")
def verify_otp_and_register(payload: VerifyOtpRegisterRequest):
    """Verify Resend Email OTP, create Supabase Auth user, and create pending student profile."""
    supabase = get_supabase_admin()
    email = payload.email.lower()

    otp_resp = (
        supabase.table("email_otps")
        .select("*")
        .eq("email", email)
        .eq("verified", False)
        .order("created_at", desc=True)
        .limit(1)
        .execute()
    )
    if not otp_resp.data:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="No active OTP found")

    record = otp_resp.data[0]
    if datetime.fromisoformat(record["expires_at"].replace("Z", "+00:00")) < datetime.now(timezone.utc):
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="OTP has expired")

    if record["otp_hash"] != _hash_otp(email, payload.otp.strip()):
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Invalid OTP")

    supabase.table("email_otps").update({"verified": True}).eq("id", record["id"]).execute()

    try:
        created = supabase.auth.admin.create_user({
            "email": email,
            "password": payload.password,
            "email_confirm": True,
            "user_metadata": {"full_name": payload.full_name},
        })
    except Exception as exc:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(exc)) from exc

    user_id = created.user.id
    supabase.table("profiles").upsert({
        "id": user_id,
        "email": email,
        "full_name": payload.full_name,
        "phone": payload.phone,
        "roll_number": payload.roll_number,
        "department": payload.department,
        "academic_year": payload.academic_year,
        "role": "student",
        "approval_status": "pending",
    }).execute()

    return {"message": "Registration complete. Awaiting Warden verification.", "user_id": user_id}


@router.get("/me")
def get_me(user: dict = Depends(get_current_user)):
    """Return the authenticated user's profile and role."""
    return user
