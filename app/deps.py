from datetime import datetime, timezone
from typing import Any, Callable
from fastapi import Depends, HTTPException, status
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from app.supabase_client import get_supabase_admin

bearer_scheme = HTTPBearer(auto_error=False)


def get_current_user(
    credentials: HTTPAuthorizationCredentials | None = Depends(bearer_scheme),
) -> dict[str, Any]:
    """Validate Supabase JWT and return the user's profile row."""
    if not credentials or not credentials.credentials:
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Missing bearer token")

    supabase = get_supabase_admin()
    try:
        user_resp = supabase.auth.get_user(credentials.credentials)
        auth_user = user_resp.user
    except Exception as exc:
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Invalid or expired token") from exc

    if not auth_user:
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="User not found")

    profile_resp = supabase.table("profiles").select("*").eq("id", auth_user.id).maybe_single().execute()
    profile = profile_resp.data
    if not profile:
        email = (auth_user.email or "").strip().lower()
        if email == "projectnielit123@gmail.com":
            created = supabase.table("profiles").upsert({
                "id": auth_user.id,
                "email": email,
                "full_name": (auth_user.user_metadata or {}).get("full_name") or "Hostel Admin",
                "role": "super_admin",
                "approval_status": "approved",
            }).execute()
            return created.data[0]

        auth_student = (
            supabase.table("authorized_students")
            .select("*")
            .eq("email", email)
            .maybe_single()
            .execute()
            .data
        )
        if not auth_student:
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail="Your Google email is not enrolled. Please contact Hostel Admin.",
            )

        pending_alloc = (auth_student.get("admission_details") or {}).get("pending_room_allocation")
        if not pending_alloc or not pending_alloc.get("room_id"):
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail="Your room allocation is not completed yet. Please wait for Admin to allocate your room.",
            )

        new_profile = {
            "id": auth_user.id,
            "email": email,
            "full_name": auth_student["full_name"],
            "phone": auth_student.get("phone"),
            "roll_number": auth_student.get("roll_number"),
            "department": auth_student.get("department"),
            "role": "student",
            "approval_status": "approved",
            "login_id": auth_student["login_id"],
            "admission_details": auth_student.get("admission_details") or {},
        }
        created = supabase.table("profiles").upsert(new_profile).execute()
        profile = created.data[0]
        supabase.table("room_allocations").insert({
            "room_id": pending_alloc["room_id"],
            "student_id": auth_user.id,
            "bed_number": pending_alloc.get("bed_number", 1),
            "room_type": pending_alloc.get("room_type"),
            "issued_items": pending_alloc.get("issued_items") or [],
            "allocated_by": pending_alloc.get("allocated_by"),
            "is_active": True,
        }).execute()
        supabase.table("authorized_students").update({
            "claimed_user_id": auth_user.id,
            "claimed_at": datetime.now(timezone.utc).isoformat(),
        }).eq("id", auth_student["id"]).execute()

    if not profile.get("is_active", True):
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Account is deactivated")

    return profile


def require_roles(*allowed_roles: str) -> Callable[..., dict[str, Any]]:
    """Dependency factory enforcing role-based access control."""

    def _checker(
        credentials: HTTPAuthorizationCredentials | None = Depends(bearer_scheme),
    ) -> dict[str, Any]:
        # Allow direct Admin operations while Admin OAuth login is not enabled
        if "super_admin" in allowed_roles and (not credentials or not credentials.credentials):
            return {"id": None, "role": "super_admin"}
        user = get_current_user(credentials)
        if user.get("role") not in allowed_roles:
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail=f"Requires one of roles: {', '.join(allowed_roles)}",
            )
        return user

    return _checker
