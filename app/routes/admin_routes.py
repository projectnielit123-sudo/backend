from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel
from app.deps import require_roles
from app.supabase_client import get_supabase_admin

router = APIRouter(prefix="/api/admin", tags=["Admin (Super Admin)"])


class UpdateWardenRequest(BaseModel):
    role: str | None = None
    is_active: bool | None = None
    warden_permissions: dict | None = None


class AuthorizeLeaveRequest(BaseModel):
    decision: str  # 'authorized' | 'rejected'


@router.get("/users")
def list_all_users(_user: dict = Depends(require_roles("super_admin"))):
    """List all users so Super Admin can promote/demote or manage accounts."""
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
    supabase = get_supabase_admin()
    return (
        supabase.table("profiles")
        .select("*")
        .in_("role", ["warden", "super_admin"])
        .order("created_at", desc=True)
        .execute()
        .data
    )


@router.patch("/users/{user_id}/warden")
def manage_warden(
    user_id: str,
    payload: UpdateWardenRequest,
    _user: dict = Depends(require_roles("super_admin")),
):
    """Promote/demote a user to Sub-Admin (Warden), update permissions, or deactivate."""
    updates = {k: v for k, v in payload.model_dump().items() if v is not None}
    if "role" in updates and updates["role"] not in ("student", "warden", "super_admin"):
        raise HTTPException(status_code=400, detail="Invalid role")
    if "role" in updates and updates["role"] in ("warden", "super_admin"):
        updates["approval_status"] = "approved"
    if not updates:
        raise HTTPException(status_code=400, detail="No updates provided")

    supabase = get_supabase_admin()
    resp = supabase.table("profiles").update(updates).eq("id", user_id).execute()
    if not resp.data:
        raise HTTPException(status_code=404, detail="User not found")
    return resp.data[0]


@router.patch("/leaves/{leave_id}/authorize")
def authorize_leave(
    leave_id: str,
    payload: AuthorizeLeaveRequest,
    user: dict = Depends(require_roles("super_admin")),
):
    """Super Admin authorizes or rejects a leave request before Sub-Admin/Warden approval."""
    if payload.decision not in ("authorized", "rejected"):
        raise HTTPException(status_code=400, detail="decision must be 'authorized' or 'rejected'")
    supabase = get_supabase_admin()
    resp = (
        supabase.table("leave_requests")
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
