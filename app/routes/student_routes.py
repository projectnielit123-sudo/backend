import math
from datetime import date, datetime, timezone
from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel
from app.config import get_settings
from app.deps import get_current_user
from app.supabase_client import get_supabase_admin

router = APIRouter(prefix="/api/student", tags=["Student"])


class UpdateProfileRequest(BaseModel):
    full_name: str | None = None
    phone: str | None = None
    roll_number: str | None = None
    department: str | None = None
    academic_year: int | None = None


class SubmitReceiptRequest(BaseModel):
    receipt_url: str


class EveningCheckInRequest(BaseModel):
    latitude: float | None = None
    longitude: float | None = None


class CreateLeaveRequest(BaseModel):
    leave_type: str  # 'personal' | 'vacation' | 'medical'
    reason: str
    start_date: str
    end_date: str


class ComplaintCreate(BaseModel):
    type: str = "complaint"
    category: str = "other"
    title: str
    description: str
    room_id: str | None = None


class VisitorCreate(BaseModel):
    visitor_name: str
    relation: str | None = None
    purpose: str | None = None


def _haversine_meters(lat1: float, lon1: float, lat2: float, lon2: float) -> float:
    r = 6_371_000.0
    phi1, phi2 = math.radians(lat1), math.radians(lat2)
    dphi = math.radians(lat2 - lat1)
    dlambda = math.radians(lon2 - lon1)
    a = math.sin(dphi / 2) ** 2 + math.cos(phi1) * math.cos(phi2) * math.sin(dlambda / 2) ** 2
    return 2 * r * math.atan2(math.sqrt(a), math.sqrt(1 - a))


@router.patch("/profile")
def update_my_profile(payload: UpdateProfileRequest, user: dict = Depends(get_current_user)):
    updates = {k: v for k, v in payload.model_dump().items() if v is not None}
    if not updates:
        return user
    return get_supabase_admin().table("profiles").update(updates).eq("id", user["id"]).execute().data[0]


@router.get("/room")
def get_my_room(user: dict = Depends(get_current_user)):
    return (
        get_supabase_admin()
        .table("room_allocations")
        .select("*, rooms(*)")
        .eq("student_id", user["id"])
        .eq("is_active", True)
        .maybe_single()
        .execute()
        .data
    )


@router.get("/fees")
def get_my_fees(user: dict = Depends(get_current_user)):
    return (
        get_supabase_admin()
        .table("fees")
        .select("*")
        .eq("student_id", user["id"])
        .order("due_date", desc=True)
        .execute()
        .data
    )


@router.patch("/fees/{fee_id}/receipt")
def submit_receipt(
    fee_id: str,
    payload: SubmitReceiptRequest,
    user: dict = Depends(get_current_user),
):
    resp = (
        get_supabase_admin()
        .table("fees")
        .update({"receipt_url": payload.receipt_url, "status": "pending_verification"})
        .eq("id", fee_id)
        .eq("student_id", user["id"])
        .execute()
    )
    if not resp.data:
        raise HTTPException(status_code=404, detail="Fee record not found")
    return resp.data[0]


@router.get("/attendance")
def get_my_attendance(user: dict = Depends(get_current_user)):
    return (
        get_supabase_admin()
        .table("evening_attendance")
        .select("*")
        .eq("student_id", user["id"])
        .order("attendance_date", desc=True)
        .execute()
        .data
    )


@router.post("/attendance/check-in")
def evening_check_in(
    payload: EveningCheckInRequest,
    user: dict = Depends(get_current_user),
):
    """Record daily evening attendance with geofence check (YOLOv8 face auth excluded for now)."""
    if user.get("approval_status") != "approved":
        raise HTTPException(status_code=403, detail="Account pending Warden approval")

    settings = get_settings()
    location_verified = False
    note = "Geolocation not provided"

    if payload.latitude is not None and payload.longitude is not None:
        dist = _haversine_meters(
            payload.latitude, payload.longitude,
            settings.hostel_latitude, settings.hostel_longitude,
        )
        location_verified = dist <= settings.hostel_geofence_meters
        note = f"Distance from hostel: {dist:.1f}m"

    today = date.today().isoformat()
    supabase = get_supabase_admin()
    existing = (
        supabase.table("evening_attendance")
        .select("id")
        .eq("student_id", user["id"])
        .eq("attendance_date", today)
        .eq("session", "evening")
        .maybe_single()
        .execute()
    )
    if existing.data:
        raise HTTPException(status_code=409, detail="Evening attendance already recorded for today")

    # shortcut: face_verified stays False until YOLOv8 + face-embedding model is added later
    return supabase.table("evening_attendance").insert({
        "student_id": user["id"],
        "attendance_date": today,
        "session": "evening",
        "status": "present" if location_verified else "flagged",
        "latitude": payload.latitude,
        "longitude": payload.longitude,
        "location_verified": location_verified,
        "network_verified": True,
        "face_verified": False,
        "verification_note": note,
    }).execute().data[0]


@router.get("/leaves")
def get_my_leaves(user: dict = Depends(get_current_user)):
    return (
        get_supabase_admin()
        .table("leave_requests")
        .select("*")
        .eq("student_id", user["id"])
        .order("created_at", desc=True)
        .execute()
        .data
    )


@router.post("/leaves")
def apply_leave(payload: CreateLeaveRequest, user: dict = Depends(get_current_user)):
    return get_supabase_admin().table("leave_requests").insert({
        "student_id": user["id"],
        **payload.model_dump(),
    }).execute().data[0]


@router.get("/complaints")
def get_my_complaints(user: dict = Depends(get_current_user)):
    return (
        get_supabase_admin()
        .table("complaints_maintenance")
        .select("*")
        .eq("student_id", user["id"])
        .order("created_at", desc=True)
        .execute()
        .data
    )


@router.post("/complaints")
def create_complaint(payload: ComplaintCreate, user: dict = Depends(get_current_user)):
    return get_supabase_admin().table("complaints_maintenance").insert({
        "student_id": user["id"],
        **payload.model_dump(),
    }).execute().data[0]


@router.get("/visitors")
def get_my_visitors(user: dict = Depends(get_current_user)):
    return (
        get_supabase_admin()
        .table("visitors")
        .select("*")
        .eq("student_id", user["id"])
        .order("entry_time", desc=True)
        .execute()
        .data
    )


@router.post("/visitors")
def create_visitor(payload: VisitorCreate, user: dict = Depends(get_current_user)):
    return get_supabase_admin().table("visitors").insert({
        "student_id": user["id"],
        **payload.model_dump(),
    }).execute().data[0]


@router.patch("/visitors/{visitor_id}/exit")
def mark_visitor_exit(visitor_id: str, user: dict = Depends(get_current_user)):
    resp = (
        get_supabase_admin()
        .table("visitors")
        .update({"exit_time": datetime.now(timezone.utc).isoformat()})
        .eq("id", visitor_id)
        .eq("student_id", user["id"])
        .execute()
    )
    if not resp.data:
        raise HTTPException(status_code=404, detail="Visitor record not found")
    return resp.data[0]


@router.get("/notices")
def get_notices(_user: dict = Depends(get_current_user)):
    return get_supabase_admin().table("notices").select("*").order("created_at", desc=True).execute().data


@router.get("/mess-menu")
def get_mess_menu(_user: dict = Depends(get_current_user)):
    return get_supabase_admin().table("mess_menu").select("*").execute().data
