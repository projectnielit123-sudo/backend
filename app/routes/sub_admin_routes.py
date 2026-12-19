import math
import secrets
from datetime import date, datetime, timedelta, timezone
from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, ConfigDict
from app.deps import require_roles
from app.supabase_client import first_or_none, get_supabase_admin

router = APIRouter(prefix="/api/sub-admin", tags=["Sub-Admin (Warden)"])


class ApprovalRequest(BaseModel):
    approval_status: str  # 'approved' | 'rejected'


class AdminFaceRegisterRequest(BaseModel):
    descriptor: list[float]


class CreateRoomRequest(BaseModel):
    room_number: str
    floor: int = 1
    capacity: int = 2


class AllocateRoomRequest(BaseModel):
    room_id: str
    student_id: str
    bed_number: int = 1
    room_type: str | None = None
    issued_items: list[str] = []


class CreateFeeRequest(BaseModel):
    student_id: str
    fee_type: str  # 'hostel_admission' | 'mess_monthly'
    academic_year: str | None = None
    billing_month: str | None = None
    amount: float
    late_fine: float = 0.0
    due_date: str


class VerifyFeeRequest(BaseModel):
    status: str  # 'paid' | 'unpaid' | 'overdue'


class LeaveDecisionRequest(BaseModel):
    decision: str  # 'approved' | 'rejected'


class MessMenuUpsert(BaseModel):
    day_of_week: str
    breakfast: str
    lunch: str
    snacks: str
    dinner: str


class ComplaintStatusUpdate(BaseModel):
    status: str  # 'pending' | 'in_progress' | 'resolved'


class NoticeCreate(BaseModel):
    title: str
    content: str
    category: str = "general"


class ExpenseCreate(BaseModel):
    expense_date: str | None = None
    category: str
    description: str
    amount: float
    receipt_url: str | None = None


class EnrollStudentRequest(BaseModel):
    model_config = ConfigDict(extra="allow")

    full_name: str
    email: str
    password: str | None = None
    phone: str | None = None
    roll_number: str | None = None
    programme_branch_semester: str
    father_name: str
    mother_name: str
    dob: str
    blood_group: str | None = None
    correspondence_address: str
    correspondence_phone: str | None = None
    permanent_address: str
    permanent_phone: str | None = None
    local_guardian_name_address: str | None = None
    local_guardian_phone: str | None = None
    father_occupation: str | None = None
    father_phone: str | None = None
    mother_occupation: str | None = None
    mother_phone: str | None = None
    emergency_contact_name: str
    emergency_residence_phone: str | None = None
    emergency_office_phone: str | None = None
    emergency_relationship: str
    fee_details: str | None = None
    room_allotted: str | None = None
    other_info: str | None = None
    rules_accepted: bool = False


@router.post("/students/enroll")
def enroll_student(
    payload: EnrollStudentRequest,
    user: dict = Depends(require_roles("warden", "super_admin")),
):
    """Enroll a student via NIELIT Hostel Admission Form and authorize their email for Google login."""
    if not payload.rules_accepted:
        raise HTTPException(status_code=400, detail="Rules and declaration must be accepted.")

    supabase = get_supabase_admin()
    email = payload.email.strip().lower()
    existing = first_or_none(
        supabase.table("authorized_students").select("login_id").eq("email", email)
    )
    login_id = existing["login_id"] if existing else f"NIELIT-2026-{secrets.token_hex(2).upper()}"
    admission_details = payload.model_dump(exclude={"password", "full_name", "email", "phone", "roll_number"})
    phone = payload.phone or payload.correspondence_phone or payload.permanent_phone

    auth_row = {
        "email": email,
        "login_id": login_id,
        "full_name": payload.full_name,
        "phone": phone,
        "roll_number": payload.roll_number,
        "department": payload.programme_branch_semester,
        "admission_details": admission_details,
        "enrolled_by": user.get("id"),
    }
    supabase.table("authorized_students").upsert(auth_row, on_conflict="email").execute()

    # Sync if a profile already exists for this email
    supabase.table("profiles").update({
        "full_name": payload.full_name,
        "phone": phone,
        "roll_number": payload.roll_number,
        "department": payload.programme_branch_semester,
        "approval_status": "approved",
        "login_id": login_id,
        "admission_details": admission_details,
    }).eq("email", email).execute()

    return {
        "login_id": login_id,
        "email": email,
        "authorized": True,
    }


@router.get("/dashboard/summary")
def dashboard_summary(_user: dict = Depends(require_roles("warden", "super_admin"))):
    """Aggregated summary metrics for Sub-Admin (Warden) & Admin dashboards."""
    supabase = get_supabase_admin()
    today = date.today().isoformat()

    students = supabase.table("profiles").select("id, approval_status").eq("role", "student").execute().data
    rooms = supabase.table("rooms").select("capacity, occupied_count").execute().data
    attendance = supabase.table("evening_attendance").select("id").eq("attendance_date", today).execute().data
    pending_leaves = supabase.table("leave_requests").select("id").in_("status", ["pending", "authorized"]).execute().data
    pending_complaints = supabase.table("complaints_maintenance").select("id, type").eq("status", "pending").execute().data
    unpaid_fees = supabase.table("fees").select("id").in_("status", ["unpaid", "overdue", "pending_verification"]).execute().data

    total_capacity = sum(r["capacity"] for r in rooms)
    total_occupied = sum(r["occupied_count"] for r in rooms)
    approved_students = sum(1 for s in students if s["approval_status"] == "approved")

    return {
        "total_students": approved_students,
        "pending_verifications": sum(1 for s in students if s["approval_status"] == "pending"),
        "total_rooms": len(rooms),
        "occupied_beds": total_occupied,
        "vacant_beds": max(0, total_capacity - total_occupied),
        "present_today": len(attendance),
        "not_marked_today": max(0, approved_students - len(attendance)),
        "pending_leaves": len(pending_leaves),
        "pending_complaints": sum(1 for c in pending_complaints if c["type"] == "complaint"),
        "pending_maintenance": sum(1 for c in pending_complaints if c["type"] == "maintenance"),
        "unpaid_or_pending_fees": len(unpaid_fees),
    }


@router.get("/students")
def list_students(
    approval_status: str | None = None,
    _user: dict = Depends(require_roles("warden", "super_admin")),
):
    supabase = get_supabase_admin()
    query = supabase.table("profiles").select("*").eq("role", "student").order("created_at", desc=True)
    if approval_status:
        query = query.eq("approval_status", approval_status)
    profiles = query.execute().data

    allocs = (
        supabase.table("room_allocations")
        .select("*, rooms(room_number, floor)")
        .eq("is_active", True)
        .execute()
        .data
    )
    alloc_by_student = {a["student_id"]: a for a in allocs}
    for p in profiles:
        p["room_allocation"] = alloc_by_student.get(p["id"])
        desc = p.get("face_descriptor")
        p["face_enrolled"] = bool(p.get("face_enrolled")) or (isinstance(desc, list) and len(desc) == 128)

    if approval_status:
        return profiles

    existing_emails = {p["email"].lower() for p in profiles if p.get("email")}
    pending_auth = (
        supabase.table("authorized_students")
        .select("*")
        .order("created_at", desc=True)
        .execute()
        .data
    )
    unclaimed = [
        {
            "id": a["id"],
            "full_name": a["full_name"],
            "email": a["email"],
            "phone": a.get("phone"),
            "roll_number": a.get("roll_number"),
            "department": a.get("department"),
            "login_id": a.get("login_id"),
            "approval_status": "authorized",
            "admission_details": a.get("admission_details") or {},
            "room_allocation": (a.get("admission_details") or {}).get("pending_room_allocation"),
            "face_enrolled": isinstance((a.get("admission_details") or {}).get("pending_face_descriptor"), list)
            and len((a.get("admission_details") or {}).get("pending_face_descriptor")) == 128,
        }
        for a in pending_auth
        if a["email"].lower() not in existing_emails
    ]
    return unclaimed + profiles


@router.patch("/students/{student_id}/approval")
def verify_student(
    student_id: str,
    payload: ApprovalRequest,
    _user: dict = Depends(require_roles("warden", "super_admin")),
):
    if payload.approval_status not in ("approved", "rejected"):
        raise HTTPException(status_code=400, detail="approval_status must be 'approved' or 'rejected'")
    supabase = get_supabase_admin()
    resp = (
        supabase.table("profiles")
        .update({"approval_status": payload.approval_status})
        .eq("id", student_id)
        .eq("role", "student")
        .execute()
    )
    if not resp.data:
        raise HTTPException(status_code=404, detail="Student not found")
    return resp.data[0]


@router.post("/students/{student_id}/face/register")
def register_student_face(
    student_id: str,
    payload: AdminFaceRegisterRequest,
    _user: dict = Depends(require_roles("warden", "super_admin")),
):
    """Admin/Sub-Admin registers a student's 128-dim face signature (works before or after first login)."""
    if len(payload.descriptor) != 128 or not all(
        isinstance(v, (int, float)) and math.isfinite(v) for v in payload.descriptor
    ):
        raise HTTPException(status_code=400, detail="Invalid face descriptor (expected 128 finite numbers)")
    descriptor = [float(v) for v in payload.descriptor]

    supabase = get_supabase_admin()
    profile = first_or_none(
        supabase.table("profiles").select("id").eq("id", student_id).eq("role", "student")
    )
    if profile:
        supabase.table("profiles").update({
            "face_descriptor": descriptor,
            "face_enrolled": True,
        }).eq("id", student_id).execute()
        return {"ok": True, "id": student_id, "face_enrolled": True, "target": "profile"}

    auth_student = first_or_none(
        supabase.table("authorized_students").select("*").eq("id", student_id)
    )
    if not auth_student:
        raise HTTPException(status_code=404, detail="Student not found")

    details = dict(auth_student.get("admission_details") or {})
    details["pending_face_descriptor"] = descriptor
    supabase.table("authorized_students").update({"admission_details": details}).eq("id", student_id).execute()
    return {"ok": True, "id": student_id, "face_enrolled": True, "target": "authorized_students"}


@router.post("/students/{student_id}/face/reset")
def reset_student_face(
    student_id: str,
    _user: dict = Depends(require_roles("warden", "super_admin")),
):
    """Allow warden/admin to clear a student's registered face descriptor so it can be re-registered."""
    supabase = get_supabase_admin()
    resp = (
        supabase.table("profiles")
        .update({"face_descriptor": None, "face_enrolled": False})
        .eq("id", student_id)
        .eq("role", "student")
        .execute()
    )
    if resp.data:
        return {"ok": True, "id": student_id}

    auth_student = first_or_none(
        supabase.table("authorized_students").select("*").eq("id", student_id)
    )
    if not auth_student:
        raise HTTPException(status_code=404, detail="Student not found")
    details = dict(auth_student.get("admission_details") or {})
    details.pop("pending_face_descriptor", None)
    supabase.table("authorized_students").update({"admission_details": details}).eq("id", student_id).execute()
    return {"ok": True, "id": student_id}


@router.get("/rooms")
def list_rooms(_user: dict = Depends(require_roles("warden", "super_admin"))):
    return get_supabase_admin().table("rooms").select("*").order("room_number").execute().data


@router.post("/rooms")
def create_room(
    payload: CreateRoomRequest,
    _user: dict = Depends(require_roles("warden", "super_admin")),
):
    return get_supabase_admin().table("rooms").insert(payload.model_dump()).execute().data[0]


@router.post("/rooms/allocate")
def allocate_room(
    payload: AllocateRoomRequest,
    user: dict = Depends(require_roles("warden", "super_admin")),
):
    supabase = get_supabase_admin()
    room = first_or_none(supabase.table("rooms").select("*").eq("id", payload.room_id))
    if not room:
        raise HTTPException(status_code=404, detail="Room not found")
    if room["occupied_count"] >= room["capacity"]:
        raise HTTPException(status_code=400, detail="Room is already full")

    profile = first_or_none(supabase.table("profiles").select("id").eq("id", payload.student_id))
    if profile:
        prev = (
            supabase.table("room_allocations")
            .select("*")
            .eq("student_id", payload.student_id)
            .eq("is_active", True)
            .execute()
            .data
        )
        for old in prev:
            supabase.table("room_allocations").update({
                "is_active": False,
                "vacated_at": datetime.now(timezone.utc).isoformat(),
            }).eq("id", old["id"]).execute()
            old_room = supabase.table("rooms").select("occupied_count").eq("id", old["room_id"]).single().execute().data
            new_count = max(0, old_room["occupied_count"] - 1)
            supabase.table("rooms").update({"occupied_count": new_count, "status": "available"}).eq("id", old["room_id"]).execute()

        alloc = supabase.table("room_allocations").insert({
            "room_id": payload.room_id,
            "student_id": payload.student_id,
            "bed_number": payload.bed_number,
            "room_type": payload.room_type,
            "issued_items": payload.issued_items,
            "allocated_by": user["id"],
            "is_active": True,
        }).execute().data[0]
    else:
        auth_student = first_or_none(
            supabase.table("authorized_students").select("*").eq("id", payload.student_id)
        )
        if not auth_student:
            raise HTTPException(status_code=404, detail="Student not found")

        details = dict(auth_student.get("admission_details") or {})
        old_alloc = details.get("pending_room_allocation")
        if old_alloc and old_alloc.get("room_id"):
            old_room = first_or_none(
                supabase.table("rooms").select("occupied_count").eq("id", old_alloc["room_id"])
            )
            if old_room:
                new_count = max(0, old_room["occupied_count"] - 1)
                supabase.table("rooms").update({"occupied_count": new_count, "status": "available"}).eq("id", old_alloc["room_id"]).execute()

        alloc = {
            "room_id": payload.room_id,
            "student_id": payload.student_id,
            "bed_number": payload.bed_number,
            "room_type": payload.room_type,
            "issued_items": payload.issued_items,
            "allocated_by": user["id"],
            "allocated_at": datetime.now(timezone.utc).isoformat(),
            "rooms": {"room_number": room["room_number"], "floor": room["floor"]},
        }
        details["pending_room_allocation"] = alloc
        supabase.table("authorized_students").update({"admission_details": details}).eq("id", payload.student_id).execute()

    room = first_or_none(supabase.table("rooms").select("*").eq("id", payload.room_id))
    updated_count = room["occupied_count"] + 1
    supabase.table("rooms").update({
        "occupied_count": updated_count,
        "status": "full" if updated_count >= room["capacity"] else "available",
    }).eq("id", payload.room_id).execute()

    return alloc


@router.get("/fees")
def list_all_fees(_user: dict = Depends(require_roles("warden", "super_admin"))):
    return (
        get_supabase_admin()
        .table("fees")
        .select("*, profiles!fees_student_id_fkey(full_name, roll_number, email)")
        .order("due_date", desc=True)
        .execute()
        .data
    )


@router.post("/fees")
def create_fee(
    payload: CreateFeeRequest,
    _user: dict = Depends(require_roles("warden", "super_admin")),
):
    return get_supabase_admin().table("fees").insert(payload.model_dump()).execute().data[0]


@router.patch("/fees/{fee_id}/verify")
def verify_fee(
    fee_id: str,
    payload: VerifyFeeRequest,
    user: dict = Depends(require_roles("warden", "super_admin")),
):
    if payload.status not in ("paid", "unpaid", "overdue"):
        raise HTTPException(status_code=400, detail="Invalid fee status")
    resp = (
        get_supabase_admin()
        .table("fees")
        .update({
            "status": payload.status,
            "verified_by": user["id"],
            "verified_at": datetime.now(timezone.utc).isoformat(),
        })
        .eq("id", fee_id)
        .execute()
    )
    if not resp.data:
        raise HTTPException(status_code=404, detail="Fee record not found")
    return resp.data[0]


@router.get("/attendance")
def list_attendance(
    attendance_date: str | None = None,
    _user: dict = Depends(require_roles("warden", "super_admin")),
):
    query = (
        get_supabase_admin()
        .table("evening_attendance")
        .select("*, profiles(full_name, roll_number, email)")
        .order("attendance_date", desc=True)
    )
    if attendance_date:
        query = query.eq("attendance_date", attendance_date)
    return query.execute().data


@router.get("/attendance/register")
def get_attendance_register(
    attendance_date: str | None = None,
    _user: dict = Depends(require_roles("warden", "super_admin")),
):
    """Full daily attendance register for Admin/Sub-Admin (read-only view)."""
    ist_today = (datetime.now(timezone.utc) + timedelta(hours=5, minutes=30)).date().isoformat()
    target_date = attendance_date or ist_today
    supabase = get_supabase_admin()

    students = (
        supabase.table("profiles")
        .select("id, full_name, roll_number, email, phone, face_enrolled, face_descriptor")
        .eq("role", "student")
        .eq("approval_status", "approved")
        .eq("is_active", True)
        .order("full_name")
        .execute()
        .data
    )
    allocs = (
        supabase.table("room_allocations")
        .select("student_id, rooms(room_number)")
        .eq("is_active", True)
        .execute()
        .data
    )
    room_by_student = {
        a["student_id"]: (a.get("rooms") or {}).get("room_number")
        for a in allocs
    }
    records = (
        supabase.table("evening_attendance")
        .select("*")
        .eq("attendance_date", target_date)
        .execute()
        .data
    )
    record_by_student = {r["student_id"]: r for r in records}
    leaves = (
        supabase.table("leave_requests")
        .select("student_id, leave_type, start_date, end_date")
        .eq("status", "approved")
        .lte("start_date", target_date)
        .gte("end_date", target_date)
        .execute()
        .data
    )
    leave_by_student = {l["student_id"]: l for l in leaves}

    rows = []
    for s in students:
        rec = record_by_student.get(s["id"])
        lv = leave_by_student.get(s["id"])
        desc = s.get("face_descriptor")
        face_ready = bool(s.get("face_enrolled")) or (isinstance(desc, list) and len(desc) == 128)
        if rec:
            state = rec.get("status", "present")
        elif lv:
            state = "on leave"
        else:
            state = "absent"
        rows.append({
            "id": s["id"],
            "full_name": s["full_name"],
            "roll_number": s.get("roll_number"),
            "email": s.get("email"),
            "room_number": room_by_student.get(s["id"]),
            "face_enrolled": face_ready,
            "state": state,
            "check_in_time": rec.get("check_in_time") if rec else None,
            "face_verified": rec.get("face_verified") if rec else False,
            "face_distance": rec.get("face_distance") if rec else None,
            "location_verified": rec.get("location_verified") if rec else False,
            "verification_note": rec.get("verification_note") if rec else None,
            "leave_type": lv.get("leave_type") if lv else None,
        })

    return {"date": target_date, "records": rows}


@router.get("/attendance/absentees")
def get_absentees(
    attendance_date: str | None = None,
    _user: dict = Depends(require_roles("warden", "super_admin")),
):
    target_date = attendance_date or date.today().isoformat()
    supabase = get_supabase_admin()

    students = (
        supabase.table("profiles")
        .select("id, full_name, roll_number, email, phone")
        .eq("role", "student")
        .eq("approval_status", "approved")
        .eq("is_active", True)
        .execute()
        .data
    )
    present_rows = (
        supabase.table("evening_attendance")
        .select("student_id")
        .eq("attendance_date", target_date)
        .execute()
        .data
    )
    present_ids = {r["student_id"] for r in present_rows}
    leaves = (
        supabase.table("leave_requests")
        .select("student_id, leave_type, start_date, end_date")
        .eq("status", "approved")
        .lte("start_date", target_date)
        .gte("end_date", target_date)
        .execute()
        .data
    )
    leave_by_student = {l["student_id"]: l for l in leaves}

    return {
        "date": target_date,
        "absentees": [
            {
                **s,
                "on_approved_leave": s["id"] in leave_by_student,
                "leave_details": leave_by_student.get(s["id"]),
            }
            for s in students
            if s["id"] not in present_ids
        ],
    }


@router.get("/leaves")
def list_all_leaves(_user: dict = Depends(require_roles("warden", "super_admin"))):
    return (
        get_supabase_admin()
        .table("leave_requests")
        .select("*, profiles!leave_requests_student_id_fkey(full_name, roll_number, email)")
        .order("created_at", desc=True)
        .execute()
        .data
    )


@router.patch("/leaves/{leave_id}/approve")
def approve_leave(
    leave_id: str,
    payload: LeaveDecisionRequest,
    user: dict = Depends(require_roles("warden", "super_admin")),
):
    if payload.decision not in ("approved", "rejected"):
        raise HTTPException(status_code=400, detail="decision must be 'approved' or 'rejected'")
    resp = (
        get_supabase_admin()
        .table("leave_requests")
        .update({"warden_status": payload.decision, "warden_id": user["id"], "status": payload.decision})
        .eq("id", leave_id)
        .execute()
    )
    if not resp.data:
        raise HTTPException(status_code=404, detail="Leave request not found")
    return resp.data[0]


@router.get("/mess-menu")
def get_mess_menu(_user: dict = Depends(require_roles("warden", "super_admin"))):
    return get_supabase_admin().table("mess_menu").select("*").execute().data


@router.put("/mess-menu")
def upsert_mess_menu(
    payload: MessMenuUpsert,
    user: dict = Depends(require_roles("warden", "super_admin")),
):
    data = {**payload.model_dump(), "updated_by": user["id"], "updated_at": datetime.now(timezone.utc).isoformat()}
    return get_supabase_admin().table("mess_menu").upsert(data, on_conflict="day_of_week").execute().data[0]


@router.get("/complaints")
def list_all_complaints(_user: dict = Depends(require_roles("warden", "super_admin"))):
    return (
        get_supabase_admin()
        .table("complaints_maintenance")
        .select("*, profiles!complaints_maintenance_student_id_fkey(full_name, roll_number)")
        .order("created_at", desc=True)
        .execute()
        .data
    )


@router.patch("/complaints/{item_id}/status")
def update_complaint_status(
    item_id: str,
    payload: ComplaintStatusUpdate,
    user: dict = Depends(require_roles("warden", "super_admin")),
):
    if payload.status not in ("pending", "in_progress", "resolved"):
        raise HTTPException(status_code=400, detail="Invalid status")
    updates: dict = {"status": payload.status}
    if payload.status == "resolved":
        updates["resolved_by"] = user["id"]
        updates["resolved_at"] = datetime.now(timezone.utc).isoformat()
    resp = get_supabase_admin().table("complaints_maintenance").update(updates).eq("id", item_id).execute()
    if not resp.data:
        raise HTTPException(status_code=404, detail="Record not found")
    return resp.data[0]


@router.get("/visitors")
def list_all_visitors(_user: dict = Depends(require_roles("warden", "super_admin"))):
    return (
        get_supabase_admin()
        .table("visitors")
        .select("*, profiles(full_name, roll_number)")
        .order("entry_time", desc=True)
        .execute()
        .data
    )


@router.get("/notices")
def list_notices(_user: dict = Depends(require_roles("warden", "super_admin"))):
    return get_supabase_admin().table("notices").select("*").order("created_at", desc=True).execute().data


@router.post("/notices")
def create_notice(
    payload: NoticeCreate,
    user: dict = Depends(require_roles("warden", "super_admin")),
):
    return get_supabase_admin().table("notices").insert({"published_by": user["id"], **payload.model_dump()}).execute().data[0]


@router.get("/expenses")
def list_expenses(_user: dict = Depends(require_roles("warden", "super_admin"))):
    return (
        get_supabase_admin()
        .table("warden_expenses")
        .select("*, profiles(full_name)")
        .order("expense_date", desc=True)
        .execute()
        .data
    )


@router.post("/expenses")
def create_expense(
    payload: ExpenseCreate,
    user: dict = Depends(require_roles("warden", "super_admin")),
):
    data = payload.model_dump()
    if not data.get("expense_date"):
        data["expense_date"] = date.today().isoformat()
    return get_supabase_admin().table("warden_expenses").insert({"warden_id": user["id"], **data}).execute().data[0]
