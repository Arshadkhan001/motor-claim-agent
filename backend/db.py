"""All database and storage calls. Uses the service key, so the API must check permissions."""
from supabase import create_client

from config import SUPABASE_SERVICE_KEY, SUPABASE_URL

sb = create_client(SUPABASE_URL, SUPABASE_SERVICE_KEY)
BUCKET = "claim-docs"


# --- users -------------------------------------------------------------------
def user_from_token(token: str):
    return sb.auth.get_user(token).user


def get_role(user_id: str) -> str:
    rows = sb.table("profiles").select("role").eq("id", user_id).limit(1).execute().data
    return rows[0]["role"] if rows else "customer"


# --- claims ------------------------------------------------------------------
def create_claim(user_id: str, description: str) -> str:
    row = sb.table("claims").insert({"user_id": user_id, "description": description}).execute()
    return row.data[0]["id"]


def update_claim(claim_id: str, fields: dict) -> None:
    fields["updated_at"] = "now()"
    sb.table("claims").update(fields).eq("id", claim_id).execute()


def log_event(claim_id: str, step: str, detail: dict | None = None) -> None:
    sb.table("claim_events").insert(
        {"claim_id": claim_id, "step": step, "detail": detail or {}}
    ).execute()


def list_claims(user_id: str) -> list[dict]:
    return (sb.table("claims").select("*").eq("user_id", user_id)
            .order("created_at", desc=True).execute().data)


def review_queue() -> list[dict]:
    return (sb.table("claims").select("*").eq("status", "needs_review")
            .order("created_at").execute().data)


def review_claim(claim_id: str, fields: dict) -> bool:
    fields["updated_at"] = "now()"
    return bool(sb.table("claims").update(fields).eq("id", claim_id)
                .eq("status", "needs_review").execute().data)


def get_claim(claim_id: str) -> dict | None:
    rows = sb.table("claims").select("*").eq("id", claim_id).limit(1).execute().data
    return rows[0] if rows else None


def get_claim_full(claim_id: str) -> dict | None:
    claim = get_claim(claim_id)
    if not claim:
        return None
    docs = sb.table("claim_documents").select("*").eq("claim_id", claim_id).execute().data
    for d in docs:
        signed = sb.storage.from_(BUCKET).create_signed_url(d["file_path"], 3600)
        d["url"] = signed.get("signedURL") or signed.get("signedUrl")
    claim["documents"] = docs
    claim["events"] = (sb.table("claim_events").select("*").eq("claim_id", claim_id)
                       .order("id").execute().data)
    return claim


# --- files -------------------------------------------------------------------
def save_document(claim_id: str, user_id: str, name: str, mime: str, data: bytes) -> None:
    path = f"{user_id}/{claim_id}/{name}"
    sb.storage.from_(BUCKET).upload(path, data, {"content-type": mime})
    sb.table("claim_documents").insert(
        {"claim_id": claim_id, "file_path": path, "file_name": name, "mime_type": mime}
    ).execute()


# --- agent lookups -----------------------------------------------------------
def get_policy(policy_number: str) -> dict | None:
    rows = (sb.table("policies").select("*")
            .eq("policy_number", policy_number.strip().upper()).limit(1).execute().data)
    return rows[0] if rows else None


def find_duplicates(claim_id: str, vehicle_reg: str, incident_date: str) -> list[dict]:
    return (sb.table("claims").select("id")
            .eq("extracted->>vehicle_reg", vehicle_reg)
            .eq("extracted->>incident_date", incident_date)
            .neq("id", claim_id).neq("status", "rejected").execute().data)
