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
        metadata = auth_user.user_metadata or {}
        new_profile = {
            "id": auth_user.id,
            "email": auth_user.email,
            "full_name": metadata.get("full_name") or metadata.get("name") or (auth_user.email or "User").split("@")[0],
            "role": "student",
            "approval_status": "pending",
        }
        created = supabase.table("profiles").insert(new_profile).execute()
        profile = created.data[0]

    if not profile.get("is_active", True):
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Account is deactivated")

    return profile


def require_roles(*allowed_roles: str) -> Callable[[dict[str, Any]], dict[str, Any]]:
    """Dependency factory enforcing role-based access control."""

    def _checker(user: dict[str, Any] = Depends(get_current_user)) -> dict[str, Any]:
        if user.get("role") not in allowed_roles:
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail=f"Requires one of roles: {', '.join(allowed_roles)}",
            )
        return user

    return _checker
