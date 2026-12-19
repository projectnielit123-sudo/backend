from datetime import datetime, timezone
from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, EmailStr
from app.deps import require_roles
from app.supabase_client import first_or_none, get_supabase_admin

router = APIRouter(prefix="/api/admin", tags=["Admin (Super Admin)"])


class CreateWardenRequest(BaseModel):
    email: EmailStr
    password: str
    full_name: str
    phone: str | None = None
    warden_permissions: dict = {}


class UpdateWardenRequest(BaseModel):
    full_name: str | None = None
    phone: str | None = None
    role: str | None = None
    is_active: bool | None = None
    warden_permissions: dict | None = None


class AuthorizeLeaveRequest(BaseModel):
    decision: str  # 'authorized' | 'rejected'


class AdminNoticeCreate(BaseModel):
    title: str
    content: str
    category: str = "urgent"


class UpdateHostelSettingsRequest(BaseModel):
    site_name: str | None = None
    logo_text: str | None = None
    logo_url: str | None = None
    monthly_fee: float | None = None
    admission_fee: float | None = None


class UpdateRoomRequest(BaseModel):
    room_number: str | None = None
    floor: int | None = None
    capacity: int | None = None
    status: str | None = None


DEFAULT_HOSTEL_SETTINGS = {
    "id": 1,
    "site_name": "Hostel Console",
    "logo_text": "HS",
    "logo_url": None,
    "monthly_fee": 3000.0,
    "admission_fee": 0.0,
}


@router.get("/users")
def list_all_users(_user: dict = Depends(require_roles("super_admin"))):
    """List all users so Super Admin can view and manage overall records."""
    return (
        get_supabase_admin()
        .table("profiles")
        .select("*")
        .order("created_at", desc=True)
        .execute()
        .data
    )


@router.get("/wardens")
def list_wardens(_user: dict = Depends(require_roles("super_admin"))):
    """List all Sub-Admins (Wardens) and Super Admins."""
    return (
        get_supabase_admin()
        .table("profiles")
        .select("*")
        .in_("role", ["warden", "super_admin"])
        .order("created_at", desc=True)
        .execute()
        .data
    )


@router.post("/wardens")
def create_warden(
    payload: CreateWardenRequest,
    _user: dict = Depends(require_roles("super_admin")),
):
    """Create a new Warden account with initial permissions."""
    supabase = get_supabase_admin()
    try:
        created = supabase.auth.admin.create_user({
            "email": payload.email.lower(),
            "password": payload.password,
            "email_confirm": True,
            "user_metadata": {"full_name": payload.full_name},
        })
    except Exception as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc

    profile = {
        "id": created.user.id,
        "email": payload.email.lower(),
        "full_name": payload.full_name,
        "phone": payload.phone,
        "role": "warden",
        "approval_status": "approved",
        "warden_permissions": payload.warden_permissions,
        "is_active": True,
    }
    return supabase.table("profiles").upsert(profile).execute().data[0]


@router.patch("/users/{user_id}/warden")
def manage_warden(
    user_id: str,
    payload: UpdateWardenRequest,
    _user: dict = Depends(require_roles("super_admin")),
):
    """Edit Warden details, role, active status, or grant/revoke permissions."""
    updates = {k: v for k, v in payload.model_dump().items() if v is not None}
    if "role" in updates and updates["role"] not in ("student", "warden", "super_admin"):
        raise HTTPException(status_code=400, detail="Invalid role")
    if "role" in updates and updates["role"] in ("warden", "super_admin"):
        updates["approval_status"] = "approved"
    if not updates:
        raise HTTPException(status_code=400, detail="No updates provided")

    resp = get_supabase_admin().table("profiles").update(updates).eq("id", user_id).execute()
    if not resp.data:
        raise HTTPException(status_code=404, detail="User not found")
    return resp.data[0]


@router.delete("/wardens/{user_id}")
def remove_warden(
    user_id: str,
    user: dict = Depends(require_roles("super_admin")),
):
    """Remove a Warden (demotes to student or deletes auth user if requested)."""
    if user_id == user["id"]:
        raise HTTPException(status_code=400, detail="Cannot remove yourself")
    supabase = get_supabase_admin()
    resp = (
        supabase.table("profiles")
        .update({"role": "student", "is_active": False, "warden_permissions": {}})
        .eq("id", user_id)
        .execute()
    )
    if not resp.data:
        raise HTTPException(status_code=404, detail="Warden not found")
    return {"message": "Warden removed and deactivated", "id": user_id}


@router.patch("/leaves/{leave_id}/authorize")
def authorize_leave(
    leave_id: str,
    payload: AuthorizeLeaveRequest,
    user: dict = Depends(require_roles("super_admin")),
):
    """Super Admin authorizes or rejects a leave request before Warden approval."""
    if payload.decision not in ("authorized", "rejected"):
        raise HTTPException(status_code=400, detail="decision must be 'authorized' or 'rejected'")
    resp = (
        get_supabase_admin()
        .table("leave_requests")
        .update({
            "super_admin_status": payload.decision,
            "super_admin_id": user["id"],
            "status": "rejected" if payload.decision == "rejected" else "authorized",
        })
        .eq("id", leave_id)
        .execute()
    )
    if not resp.data:
        raise HTTPException(status_code=404, detail="Leave request not found")
    return resp.data[0]


@router.post("/notices")
def publish_admin_notice(
    payload: AdminNoticeCreate,
    user: dict = Depends(require_roles("super_admin")),
):
    """Super Admin publishes an important hostel notice."""
    return (
        get_supabase_admin()
        .table("notices")
        .insert({"published_by": user["id"], **payload.model_dump()})
        .execute()
        .data[0]
    )


@router.delete("/expenses/{expense_id}")
def delete_expense(
    expense_id: str,
    _user: dict = Depends(require_roles("super_admin")),
):
    """Super Admin removes an invalid Warden expense record."""
    resp = get_supabase_admin().table("warden_expenses").delete().eq("id", expense_id).execute()
    if not resp.data:
        raise HTTPException(status_code=404, detail="Expense not found")
    return {"deleted": expense_id}


@router.patch("/settings")
def update_hostel_settings(
    payload: UpdateHostelSettingsRequest,
    user: dict = Depends(require_roles("super_admin")),
):
    """Super Admin Master Control: update website name, logo, and default fee amounts."""
    updates = payload.model_dump(exclude_unset=True)
    if "monthly_fee" in updates and updates["monthly_fee"] is not None and updates["monthly_fee"] < 0:
        raise HTTPException(status_code=400, detail="monthly_fee cannot be negative")
    if "admission_fee" in updates and updates["admission_fee"] is not None and updates["admission_fee"] < 0:
        raise HTTPException(status_code=400, detail="admission_fee cannot be negative")
    if "site_name" in updates and updates["site_name"] is not None:
        updates["site_name"] = updates["site_name"].strip() or DEFAULT_HOSTEL_SETTINGS["site_name"]
    if "logo_text" in updates and updates["logo_text"] is not None:
        updates["logo_text"] = (updates["logo_text"].strip().upper() or "HS")[:4]
    updates["updated_by"] = user.get("id")
    updates["updated_at"] = datetime.now(timezone.utc).isoformat()
    row = {"id": 1, **DEFAULT_HOSTEL_SETTINGS, **updates}
    resp = get_supabase_admin().table("hostel_settings").upsert(row, on_conflict="id").execute()
    return resp.data[0]


@router.patch("/rooms/{room_id}")
def update_room(
    room_id: str,
    payload: UpdateRoomRequest,
    _user: dict = Depends(require_roles("super_admin")),
):
    """Super Admin Master Control: edit room number, floor, seater type (capacity), or status."""
    supabase = get_supabase_admin()
    existing = first_or_none(supabase.table("rooms").select("*").eq("id", room_id))
    if not existing:
        raise HTTPException(status_code=404, detail="Room not found")

    updates = {k: v for k, v in payload.model_dump().items() if v is not None}
    if "room_number" in updates:
        updates["room_number"] = updates["room_number"].strip()
        if not updates["room_number"]:
            raise HTTPException(status_code=400, detail="room_number cannot be empty")
    if "capacity" in updates:
        if updates["capacity"] < 1:
            raise HTTPException(status_code=400, detail="capacity must be at least 1")
        if updates["capacity"] < existing.get("occupied_count", 0):
            raise HTTPException(
                status_code=400,
                detail=f"Cannot reduce seaters below current occupied beds ({existing['occupied_count']})",
            )
    if "status" in updates and updates["status"] not in ("available", "full", "maintenance"):
        raise HTTPException(status_code=400, detail="Invalid room status")
    if not updates:
        return existing

    # Auto-adjust full/available status if capacity changed and status wasn't forced to maintenance
    if "capacity" in updates and updates.get("status", existing.get("status")) != "maintenance":
        occ = existing.get("occupied_count", 0)
        updates["status"] = "full" if occ >= updates["capacity"] else "available"

    resp = supabase.table("rooms").update(updates).eq("id", room_id).execute()
    return resp.data[0]


@router.delete("/rooms/{room_id}")
def delete_room(
    room_id: str,
    _user: dict = Depends(require_roles("super_admin")),
):
    """Super Admin Master Control: remove an unoccupied room."""
    supabase = get_supabase_admin()
    existing = first_or_none(supabase.table("rooms").select("*").eq("id", room_id))
    if not existing:
        raise HTTPException(status_code=404, detail="Room not found")
    if existing.get("occupied_count", 0) > 0:
        raise HTTPException(status_code=400, detail="Cannot delete a room that currently has students assigned")
    supabase.table("rooms").delete().eq("id", room_id).execute()
    return {"deleted": room_id}
