import math
from datetime import date, datetime, timedelta, timezone
import httpx
from fastapi import APIRouter, Depends, HTTPException, Request
from pydantic import BaseModel
from app.config import get_settings
from app.deps import get_current_user
from app.supabase_client import first_or_none, get_supabase_admin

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
    descriptor: list[float] | None = None


class RegisterFaceRequest(BaseModel):
    descriptor: list[float]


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


def _euclidean_distance(a: list[float], b: list[float]) -> float:
    return math.sqrt(sum((x - y) ** 2 for x, y in zip(a, b)))


def _validate_descriptor(descriptor: list[float]) -> list[float]:
    if len(descriptor) != 128 or not all(isinstance(v, (int, float)) and math.isfinite(v) for v in descriptor):
        raise HTTPException(status_code=400, detail="Invalid face descriptor (expected 128 finite numbers)")
    return [float(v) for v in descriptor]


def _ist_now() -> datetime:
    return datetime.now(timezone.utc) + timedelta(hours=5, minutes=30)


async def _check_network(request: Request) -> dict:
    settings = get_settings()
    ip = (
        request.headers.get("cf-connecting-ip")
        or (request.headers.get("x-forwarded-for", "").split(",")[0].strip())
        or (request.client.host if request.client else "")
    )
    if not settings.vpnapi_key:
        return {"ip": ip, "blocked": False, "reasons": [], "skipped": True}
    if not ip:
        return {"ip": ip, "blocked": True, "reasons": [], "error": "Could not detect your network address."}
    try:
        async with httpx.AsyncClient(timeout=8.0) as client:
            res = await client.get(f"https://vpnapi.io/api/{ip}", params={"key": settings.vpnapi_key})
        if res.status_code != 200:
            return {"ip": ip, "blocked": True, "reasons": [], "error": f"Network check unavailable ({res.status_code})."}
        sec = res.json().get("security", {})
        reasons = [k for k in ("vpn", "proxy", "tor", "relay") if sec.get(k)]
        return {"ip": ip, "blocked": len(reasons) > 0, "reasons": reasons, "skipped": False}
    except Exception:
        return {"ip": ip, "blocked": True, "reasons": [], "error": "Network check failed. Try again."}


@router.patch("/profile")
def update_my_profile(payload: UpdateProfileRequest, user: dict = Depends(get_current_user)):
    updates = {k: v for k, v in payload.model_dump().items() if v is not None}
    if not updates:
        return user
    return get_supabase_admin().table("profiles").update(updates).eq("id", user["id"]).execute().data[0]


@router.get("/room")
def get_my_room(user: dict = Depends(get_current_user)):
    return first_or_none(
        get_supabase_admin()
        .table("room_allocations")
        .select("*, rooms(*)")
        .eq("student_id", user["id"])
        .eq("is_active", True)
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


@router.post("/face/register")
def register_face(
    payload: RegisterFaceRequest,
    user: dict = Depends(get_current_user),
):
    """Store a student's 128-dim face descriptor (processed client-side, no raw photo saved)."""
    descriptor = _validate_descriptor(payload.descriptor)
    if user.get("face_descriptor") and user.get("role") not in ("warden", "super_admin"):
        raise HTTPException(
            status_code=403,
            detail="Face is already registered. Ask the warden to reset it before re-registering.",
        )
    updated = (
        get_supabase_admin()
        .table("profiles")
        .update({"face_descriptor": descriptor, "face_enrolled": True})
        .eq("id", user["id"])
        .execute()
        .data[0]
    )
    return updated


@router.get("/attendance/network-status")
async def get_network_status(request: Request, _user: dict = Depends(get_current_user)):
    return await _check_network(request)


@router.post("/attendance/check-in")
async def evening_check_in(
    payload: EveningCheckInRequest,
    request: Request,
    user: dict = Depends(get_current_user),
):
    """Record daily evening attendance with geofence, optional VPN check, and face verification."""
    if user.get("approval_status") != "approved":
        raise HTTPException(status_code=403, detail="Account pending Warden approval")

    settings = get_settings()
    if settings.enforce_attendance_window:
        ist_hour = _ist_now().hour
        if not (settings.attendance_window_start_hour <= ist_hour < settings.attendance_window_end_hour):
            raise HTTPException(
                status_code=400,
                detail=f"Attendance is only open between {settings.attendance_window_start_hour}:00 and {settings.attendance_window_end_hour}:00 IST.",
            )

    stored_descriptor = user.get("face_descriptor")
    if not isinstance(stored_descriptor, list) or len(stored_descriptor) != 128:
        raise HTTPException(status_code=400, detail="Register your face on the Profile page first.")
    if payload.descriptor is None:
        raise HTTPException(status_code=400, detail="Face scan is required to mark attendance.")

    live_descriptor = _validate_descriptor(payload.descriptor)
    face_distance = _euclidean_distance(live_descriptor, [float(v) for v in stored_descriptor])
    if face_distance > settings.face_match_threshold:
        raise HTTPException(status_code=400, detail="Face did not match. Try again in good light.")

    net = await _check_network(request)
    if net.get("blocked"):
        detail = net.get("error") or f"Disable {'/'.join(net.get('reasons', []))} and try again."
        raise HTTPException(status_code=400, detail=detail)

    location_verified = False
    dist_note = "Geolocation not provided"
    if payload.latitude is not None and payload.longitude is not None:
        dist = _haversine_meters(
            payload.latitude, payload.longitude,
            settings.hostel_latitude, settings.hostel_longitude,
        )
        location_verified = dist <= settings.hostel_geofence_meters
        dist_note = f"{dist:.1f}m from hostel"

    today = _ist_now().date().isoformat()
    supabase = get_supabase_admin()
    existing = first_or_none(
        supabase.table("evening_attendance")
        .select("id")
        .eq("student_id", user["id"])
        .eq("attendance_date", today)
        .eq("session", "evening")
    )
    if existing:
        raise HTTPException(status_code=409, detail="Evening attendance already recorded for today")

    note = f"{dist_note} · face dist {face_distance:.2f}"
    return supabase.table("evening_attendance").insert({
        "student_id": user["id"],
        "attendance_date": today,
        "session": "evening",
        "status": "present" if location_verified else "flagged",
        "latitude": payload.latitude,
        "longitude": payload.longitude,
        "location_verified": location_verified,
        "network_verified": not net.get("blocked", False),
        "face_verified": True,
        "face_distance": face_distance,
        "ip": net.get("ip") or None,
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
