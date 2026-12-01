from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, EmailStr
from app.deps import require_roles
from app.supabase_client import get_supabase_admin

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
