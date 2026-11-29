"""
Sakura AI — Unified Integrations API & Multi-Provider Connector Architecture

Implements verified authentication, SSRF protection, token refresh/rotation,
revocation state transitions, read-only database safety, and independent Fernet
secret encryption at rest across all 6 workspace integrations:
  - GitHub (PAT / OAuth Bearer)
  - Google Drive (OAuth2 Bearer + optional refresh_token via GOOGLE_CLIENT_ID/SECRET)
  - Notion (Integration Secret / OAuth Bearer)
  - Slack (Bot/User OAuth Bearer + optional token rotation via SLACK_CLIENT_ID/SECRET)
  - PostgreSQL (External analytical read-only SQL via psycopg2 with SSRF & self-DB guards)
  - Jira Cloud (HTTPS site_url + email + API token or OAuth Bearer with SSRF guards)

Never marks an integration CONNECTED without genuine upstream verification, and
never exposes tokens, passwords, or connection strings to clients or logs.
"""
from abc import ABC, abstractmethod
import base64
import ipaddress
import json
import os
import re
import socket
import time
import urllib.error
import urllib.parse
import urllib.request
import uuid
from datetime import datetime, timezone
from typing import Any, Dict, List, Optional, Tuple

from fastapi import APIRouter, Depends, HTTPException, status
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session

from auth.crypto import decrypt_and_upgrade_secret, decrypt_secret, encrypt_secret
from auth.manager import AuthManager
from database.db import get_db
from database.models import User, UserIntegration, utc_now

router = APIRouter(prefix="/integrations", tags=["integrations"])

UPSTREAM_TIMEOUT_SECONDS = 10
SENSITIVE_CREDENTIAL_KEYS = frozenset({
    "access_token",
    "refresh_token",
    "api_token",
    "password",
    "dsn",
    "client_secret",
    "encrypted_token",
    "encrypted_credentials",
})


# ─── SSRF & Network Boundary Helpers ──────────────────────────────────────────

def _assert_public_host(hostname: str, allow_private: bool = False) -> str:
    """Rejects loopback, link-local, cloud metadata, internal Docker names, and private IPs."""
    if not hostname or not isinstance(hostname, str):
        raise HTTPException(status_code=400, detail="Valid target hostname is required.")

    clean_host = hostname.strip().lower().rstrip(".")
    blocked_names = {
        "localhost",
        "postgres",
        "redis",
        "backend",
        "frontend",
        "sandbox-executor",
        "metadata.google.internal",
        "metadata",
        "instance-data",
        "169.254.169.254",
    }
    if not allow_private and (
        clean_host in blocked_names
        or clean_host.endswith(".local")
        or clean_host.endswith(".internal")
        or clean_host.endswith(".localhost")
    ):
        raise HTTPException(
            status_code=400,
            detail=f"Target host '{hostname}' is blocked by SSRF security policy.",
        )

    def _check_ip(ip_obj: ipaddress._BaseAddress) -> None:
        if ip_obj.is_loopback or ip_obj.is_link_local or ip_obj.is_multicast or ip_obj.is_unspecified:
            raise HTTPException(
                status_code=400,
                detail=f"Target address '{hostname}' is blocked by SSRF security policy.",
            )
        if not allow_private and (ip_obj.is_private or ip_obj.is_reserved):
            raise HTTPException(
                status_code=400,
                detail=f"Private or reserved network target '{hostname}' is not permitted.",
            )

    try:
        ip_literal = ipaddress.ip_address(clean_host)
        _check_ip(ip_literal)
        return clean_host
    except ValueError:
        pass

    if "." not in clean_host and not allow_private:
        raise HTTPException(
            status_code=400,
            detail=f"Unqualified internal hostname '{hostname}' is not permitted.",
        )

    try:
        infos = socket.getaddrinfo(clean_host, None, family=socket.AF_UNSPEC, type=socket.SOCK_STREAM)
        for entry in infos:
            resolved_ip = ipaddress.ip_address(entry[4][0])
            _check_ip(resolved_ip)
    except HTTPException:
        raise
    except (socket.gaierror, socket.herror):
        # Offline / unit-test environments without external DNS still allow valid public FQDN syntax
        pass

    return clean_host


def validate_public_https_url(raw_url: str, label: str = "URL") -> str:
    """Validates an external HTTPS endpoint URL and enforces SSRF host checks."""
    clean = (raw_url or "").strip().rstrip("/")
    if not clean:
        raise HTTPException(status_code=400, detail=f"{label} is required.")
    if len(clean) > 300:
        raise HTTPException(status_code=400, detail=f"{label} exceeds maximum length.")

    parsed = urllib.parse.urlparse(clean)
    if parsed.scheme.lower() != "https":
        raise HTTPException(status_code=400, detail=f"{label} must use https://.")
    if parsed.username or parsed.password:
        raise HTTPException(status_code=400, detail=f"{label} must not embed credentials.")
    if not parsed.hostname:
        raise HTTPException(status_code=400, detail=f"{label} must include a valid hostname.")

    _assert_public_host(parsed.hostname, allow_private=False)
    port_part = f":{parsed.port}" if parsed.port and parsed.port != 443 else ""
    path_part = parsed.path.rstrip("/")
    return f"https://{parsed.hostname.lower()}{port_part}{path_part}"


def _json_http_request(
    url: str,
    *,
    method: str = "GET",
    headers: Optional[Dict[str, str]] = None,
    json_body: Optional[Dict[str, Any]] = None,
    form_body: Optional[Dict[str, str]] = None,
    timeout: int = UPSTREAM_TIMEOUT_SECONDS,
) -> Dict[str, Any]:
    hdrs = {"User-Agent": "Sakura-AI-Platform/1.0", **(headers or {})}
    data_bytes = None
    if json_body is not None:
        data_bytes = json.dumps(json_body).encode("utf-8")
        hdrs.setdefault("Content-Type", "application/json")
    elif form_body is not None:
        data_bytes = urllib.parse.urlencode(form_body).encode("utf-8")
        hdrs.setdefault("Content-Type", "application/x-www-form-urlencoded")

    req = urllib.request.Request(url, data=data_bytes, headers=hdrs, method=method)
    with urllib.request.urlopen(req, timeout=timeout) as resp:
        raw = resp.read().decode("utf-8")
        return json.loads(raw) if raw.strip() else {}


# ─── Encrypted Credential Envelope & OAuth Refresh ────────────────────────────

def _store_encrypted_credentials(
    existing_cfg: Optional[Dict[str, Any]],
    credentials: Dict[str, Any],
    public_metadata: Optional[Dict[str, Any]] = None,
) -> Dict[str, Any]:
    cfg = {
        k: v
        for k, v in (existing_cfg or {}).items()
        if k not in SENSITIVE_CREDENTIAL_KEYS
    }
    if public_metadata:
        for k, v in public_metadata.items():
            if k not in SENSITIVE_CREDENTIAL_KEYS:
                cfg[k] = v

    primary_token = (credentials.get("access_token") or credentials.get("api_token") or "").strip()
    if primary_token:
        cfg["encrypted_token"] = encrypt_secret(primary_token)
    cfg["encrypted_credentials"] = encrypt_secret(json.dumps(credentials))
    return cfg


def _load_decrypted_credentials(
    integration: UserIntegration,
    db: Session,
) -> Tuple[Optional[Dict[str, Any]], Dict[str, Any]]:
    cfg = dict(integration.config_json or {})
    enc_creds = cfg.get("encrypted_credentials")
    enc_token = cfg.get("encrypted_token")
    dirty = False

    creds: Dict[str, Any] = {}
    if enc_creds:
        raw_json, upgraded = decrypt_and_upgrade_secret(enc_creds)
        if upgraded:
            cfg["encrypted_credentials"] = upgraded
            dirty = True
        if not raw_json:
            return None, cfg
        try:
            parsed = json.loads(raw_json)
            if isinstance(parsed, dict):
                creds.update(parsed)
        except Exception:
            return None, cfg

    if enc_token and not creds.get("access_token"):
        raw_tok, upgraded_tok = decrypt_and_upgrade_secret(enc_token)
        if upgraded_tok:
            cfg["encrypted_token"] = upgraded_tok
            dirty = True
        if not raw_tok and not creds:
            return None, cfg
        if raw_tok:
            creds["access_token"] = raw_tok

    if dirty:
        integration.config_json = cfg
        db.commit()

    return (creds if creds else None), cfg


# ─── Provider Implementations ─────────────────────────────────────────────────

class BaseIntegrationProvider(ABC):
    id: str
    name: str
    category: str
    description: str
    capabilities: List[str]
    required_fields: List[str] = ["access_token"]
    external_setup: str = ""
    is_implemented: bool = True

    def is_oauth_configured(self) -> bool:
        return True

    def extract_connect_credentials(self, req: "ConnectIntegrationRequest") -> Tuple[Dict[str, Any], Dict[str, Any]]:
        cfg = req.merged_config()
        token = (req.access_token or cfg.get("access_token") or "").strip()
        if not token:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail=f"An explicit user access_token is required to connect {self.name}.",
            )
        creds: Dict[str, Any] = {"access_token": token}
        if cfg.get("refresh_token"):
            creds["refresh_token"] = str(cfg["refresh_token"]).strip()
        if cfg.get("expires_at"):
            creds["expires_at"] = cfg["expires_at"]
        pub = {k: v for k, v in cfg.items() if k not in SENSITIVE_CREDENTIAL_KEYS}
        return creds, pub

    def refresh_credentials(self, credentials: Dict[str, Any]) -> Optional[Dict[str, Any]]:
        """Attempts OAuth refresh_token exchange if supported and configured; returns updated dict or None."""
        return None

    @abstractmethod
    def validate_credentials(self, credentials: Dict[str, Any]) -> Dict[str, Any]:
        pass

    @abstractmethod
    def get_account_identity(self, credentials: Dict[str, Any], validation_data: Dict[str, Any]) -> str:
        pass

    def health_check(self, credentials: Dict[str, Any]) -> bool:
        try:
            self.validate_credentials(credentials)
            return True
        except Exception:
            return False


class GitHubIntegrationProvider(BaseIntegrationProvider):
    id = "github"
    name = "GitHub"
    category = "Development"
    description = "Sync repositories, inspect pull requests, and clone codebases."
    capabilities = ["repo:read", "repo:write", "pull_requests", "code_search"]
    required_fields = ["access_token"]
    external_setup = "Provide a GitHub Personal Access Token (repo scope) or OAuth token."

    def is_oauth_configured(self) -> bool:
        return bool(os.getenv("GITHUB_CLIENT_ID") and os.getenv("GITHUB_CLIENT_SECRET"))

    def validate_credentials(self, credentials: Dict[str, Any]) -> Dict[str, Any]:
        token_str = (credentials.get("access_token") or "").strip()
        if not token_str:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="A valid GitHub personal access token or OAuth access_token is required.",
            )
        try:
            data = _json_http_request(
                "https://api.github.com/user",
                headers={
                    "Authorization": f"Bearer {token_str}",
                    "Accept": "application/vnd.github.v3+json",
                },
            )
            if not data.get("login"):
                raise HTTPException(status_code=400, detail="Invalid GitHub account data returned.")
            return data
        except urllib.error.HTTPError as he:
            if he.code in (401, 403):
                raise HTTPException(
                    status_code=status.HTTP_400_BAD_REQUEST,
                    detail="GitHub authentication failed: Token is invalid, expired, or has insufficient permissions.",
                )
            raise HTTPException(status_code=status.HTTP_502_BAD_GATEWAY, detail=f"GitHub API error: HTTP {he.code}")
        except HTTPException:
            raise
        except Exception as e:
            raise HTTPException(status_code=status.HTTP_502_BAD_GATEWAY, detail=f"Unable to connect to GitHub API: {e}")

    def get_account_identity(self, credentials: Dict[str, Any], validation_data: Dict[str, Any]) -> str:
        return validation_data.get("login") or "GitHub User"


class GoogleDriveIntegrationProvider(BaseIntegrationProvider):
    id = "google_drive"
    name = "Google Drive"
    category = "Productivity"
    description = "List and inspect Google Drive documents, spreadsheets, and workspace files."
    capabilities = ["files:read", "docs:read"]
    required_fields = ["access_token"]
    external_setup = "Provide a Google OAuth 2.0 access_token (drive.readonly scope); set GOOGLE_CLIENT_ID and GOOGLE_CLIENT_SECRET on server to enable automatic refresh_token renewal."

    def is_oauth_configured(self) -> bool:
        return bool(os.getenv("GOOGLE_CLIENT_ID") and os.getenv("GOOGLE_CLIENT_SECRET"))

    def refresh_credentials(self, credentials: Dict[str, Any]) -> Optional[Dict[str, Any]]:
        refresh_tok = (credentials.get("refresh_token") or "").strip()
        client_id = (os.getenv("GOOGLE_CLIENT_ID") or "").strip()
        client_secret = (os.getenv("GOOGLE_CLIENT_SECRET") or "").strip()
        if not (refresh_tok and client_id and client_secret):
            return None
        data = _json_http_request(
            "https://oauth2.googleapis.com/token",
            method="POST",
            form_body={
                "client_id": client_id,
                "client_secret": client_secret,
                "refresh_token": refresh_tok,
                "grant_type": "refresh_token",
            },
        )
        new_access = (data.get("access_token") or "").strip()
        if not new_access:
            return None
        updated = dict(credentials)
        updated["access_token"] = new_access
        if data.get("refresh_token"):
            updated["refresh_token"] = str(data["refresh_token"]).strip()
        if data.get("expires_in"):
            updated["expires_at"] = int(time.time()) + int(data["expires_in"])
        return updated

    def validate_credentials(self, credentials: Dict[str, Any]) -> Dict[str, Any]:
        token_str = (credentials.get("access_token") or "").strip()
        if not token_str:
            raise HTTPException(status_code=400, detail="A Google Drive OAuth access_token is required.")
        try:
            data = _json_http_request(
                "https://www.googleapis.com/drive/v3/about?fields=user(displayName,emailAddress)",
                headers={"Authorization": f"Bearer {token_str}"},
            )
            user_info = data.get("user") or {}
            if not (user_info.get("emailAddress") or user_info.get("displayName")):
                raise HTTPException(status_code=400, detail="Google Drive API did not return valid user profile.")
            return data
        except urllib.error.HTTPError as he:
            if he.code in (401, 403):
                raise HTTPException(
                    status_code=400,
                    detail="Google Drive authentication failed: access_token is expired, revoked, or lacks drive.readonly scope.",
                )
            raise HTTPException(status_code=502, detail=f"Google Drive API error: HTTP {he.code}")
        except HTTPException:
            raise
        except Exception as e:
            raise HTTPException(status_code=502, detail=f"Unable to reach Google Drive API: {e}")

    def get_account_identity(self, credentials: Dict[str, Any], validation_data: Dict[str, Any]) -> str:
        user_info = validation_data.get("user") or {}
        return user_info.get("emailAddress") or user_info.get("displayName") or "Google Drive User"


class NotionIntegrationProvider(BaseIntegrationProvider):
    id = "notion"
    name = "Notion"
    category = "Knowledge"
    description = "Search Notion workspace pages and structured knowledge databases."
    capabilities = ["pages:read", "databases:read"]
    required_fields = ["access_token"]
    external_setup = "Provide a Notion Internal Integration Secret (ntn_... / secret_...) or OAuth access_token."

    def validate_credentials(self, credentials: Dict[str, Any]) -> Dict[str, Any]:
        token_str = (credentials.get("access_token") or "").strip()
        if not token_str:
            raise HTTPException(status_code=400, detail="A Notion integration token (access_token) is required.")
        try:
            data = _json_http_request(
                "https://api.notion.com/v1/users/me",
                headers={
                    "Authorization": f"Bearer {token_str}",
                    "Notion-Version": "2022-06-28",
                },
            )
            if not data.get("id"):
                raise HTTPException(status_code=400, detail="Invalid Notion bot/user identity response.")
            return data
        except urllib.error.HTTPError as he:
            if he.code in (401, 403):
                raise HTTPException(
                    status_code=400,
                    detail="Notion authentication failed: token is invalid, revoked, or lacks read permissions.",
                )
            raise HTTPException(status_code=502, detail=f"Notion API error: HTTP {he.code}")
        except HTTPException:
            raise
        except Exception as e:
            raise HTTPException(status_code=502, detail=f"Unable to reach Notion API: {e}")

    def get_account_identity(self, credentials: Dict[str, Any], validation_data: Dict[str, Any]) -> str:
        bot_workspace = ((validation_data.get("bot") or {}).get("workspace_name") or "").strip()
        return bot_workspace or validation_data.get("name") or "Notion Workspace"


class SlackIntegrationProvider(BaseIntegrationProvider):
    id = "slack"
    name = "Slack"
    category = "Communication"
    description = "Inspect authorized Slack workspace channels and team metadata."
    capabilities = ["channels:read", "team:read"]
    required_fields = ["access_token"]
    external_setup = "Provide a Slack Bot (xoxb-...) or User (xoxp-...) OAuth token; set SLACK_CLIENT_ID and SLACK_CLIENT_SECRET for token rotation."

    def is_oauth_configured(self) -> bool:
        return bool(os.getenv("SLACK_CLIENT_ID") and os.getenv("SLACK_CLIENT_SECRET"))

    def refresh_credentials(self, credentials: Dict[str, Any]) -> Optional[Dict[str, Any]]:
        refresh_tok = (credentials.get("refresh_token") or "").strip()
        client_id = (os.getenv("SLACK_CLIENT_ID") or "").strip()
        client_secret = (os.getenv("SLACK_CLIENT_SECRET") or "").strip()
        if not (refresh_tok and client_id and client_secret):
            return None
        data = _json_http_request(
            "https://slack.com/api/oauth.v2.access",
            method="POST",
            form_body={
                "client_id": client_id,
                "client_secret": client_secret,
                "grant_type": "refresh_token",
                "refresh_token": refresh_tok,
            },
        )
        if not data.get("ok") or not data.get("access_token"):
            return None
        updated = dict(credentials)
        updated["access_token"] = str(data["access_token"]).strip()
        if data.get("refresh_token"):
            updated["refresh_token"] = str(data["refresh_token"]).strip()
        if data.get("expires_in"):
            updated["expires_at"] = int(time.time()) + int(data["expires_in"])
        return updated

    def validate_credentials(self, credentials: Dict[str, Any]) -> Dict[str, Any]:
        token_str = (credentials.get("access_token") or "").strip()
        if not token_str:
            raise HTTPException(status_code=400, detail="A Slack Bot or User OAuth access_token is required.")
        try:
            data = _json_http_request(
                "https://slack.com/api/auth.test",
                method="POST",
                headers={"Authorization": f"Bearer {token_str}"},
                form_body={},
            )
            if not data.get("ok"):
                err_code = data.get("error", "invalid_auth")
                raise HTTPException(
                    status_code=400,
                    detail=f"Slack authentication failed ({err_code}). Token may be invalid, expired, or revoked.",
                )
            return data
        except urllib.error.HTTPError as he:
            if he.code in (401, 403):
                raise HTTPException(status_code=400, detail="Slack authentication rejected (HTTP 401/403).")
            raise HTTPException(status_code=502, detail=f"Slack API error: HTTP {he.code}")
        except HTTPException:
            raise
        except Exception as e:
            raise HTTPException(status_code=502, detail=f"Unable to reach Slack API: {e}")

    def get_account_identity(self, credentials: Dict[str, Any], validation_data: Dict[str, Any]) -> str:
        team = validation_data.get("team") or ""
        user = validation_data.get("user") or ""
        if team and user:
            return f"{user} ({team})"
        return team or user or "Slack Workspace"


class JiraIntegrationProvider(BaseIntegrationProvider):
    id = "jira"
    name = "Jira"
    category = "Project Tracking"
    description = "Query Jira Cloud issues, project backlogs, and sprint statuses."
    capabilities = ["issues:read", "projects:read"]
    required_fields = ["site_url", "email", "api_token"]
    external_setup = "Provide your HTTPS Jira site_url (e.g. https://org.atlassian.net), account email, and Atlassian API token (or OAuth access_token)."

    @staticmethod
    def build_auth_header(credentials: Dict[str, Any]) -> str:
        bearer = (credentials.get("access_token") or "").strip()
        email = (credentials.get("email") or "").strip()
        api_token = (credentials.get("api_token") or "").strip()
        if email and api_token:
            b64 = base64.b64encode(f"{email}:{api_token}".encode("utf-8")).decode("ascii")
            return f"Basic {b64}"
        if bearer:
            return f"Bearer {bearer}"
        raise HTTPException(
            status_code=400,
            detail="Jira requires (site_url + email + api_token) or (site_url + access_token).",
        )

    def extract_connect_credentials(self, req: "ConnectIntegrationRequest") -> Tuple[Dict[str, Any], Dict[str, Any]]:
        cfg = req.merged_config()
        site_url = validate_public_https_url(cfg.get("site_url", ""), label="Jira site_url")
        email = (cfg.get("email") or "").strip()
        api_token = (cfg.get("api_token") or req.access_token or cfg.get("access_token") or "").strip()
        if not api_token:
            raise HTTPException(status_code=400, detail="Jira API token or OAuth access_token is required.")
        creds: Dict[str, Any] = {"site_url": site_url}
        if email:
            creds["email"] = email
            creds["api_token"] = api_token
        else:
            creds["access_token"] = api_token
        return creds, {"site_url": site_url}

    def validate_credentials(self, credentials: Dict[str, Any]) -> Dict[str, Any]:
        site_url = validate_public_https_url(credentials.get("site_url", ""), label="Jira site_url")
        auth_hdr = self.build_auth_header(credentials)
        try:
            data = _json_http_request(
                f"{site_url}/rest/api/3/myself",
                headers={"Authorization": auth_hdr, "Accept": "application/json"},
            )
            if not (data.get("accountId") or data.get("emailAddress") or data.get("displayName")):
                raise HTTPException(status_code=400, detail="Jira API returned an invalid user identity.")
            return data
        except urllib.error.HTTPError as he:
            if he.code in (401, 403):
                raise HTTPException(
                    status_code=400,
                    detail="Jira authentication failed: invalid API token, email, or insufficient permissions.",
                )
            raise HTTPException(status_code=502, detail=f"Jira API error: HTTP {he.code}")
        except HTTPException:
            raise
        except Exception as e:
            raise HTTPException(status_code=502, detail=f"Unable to reach Jira site: {e}")

    def get_account_identity(self, credentials: Dict[str, Any], validation_data: Dict[str, Any]) -> str:
        return (
            validation_data.get("emailAddress")
            or validation_data.get("displayName")
            or credentials.get("email")
            or "Jira User"
        )


class PostgresIntegrationProvider(BaseIntegrationProvider):
    id = "postgres"
    name = "PostgreSQL"
    category = "Database"
    description = "Inspect external PostgreSQL table schemas and execute read-only analytical queries."
    capabilities = ["query:read", "schema:inspect"]
    required_fields = ["host", "database", "username", "password"]
    external_setup = "Provide external PostgreSQL host, port, database, username, and password (enforces read-only transactions and 5s statement timeout)."

    @staticmethod
    def _normalize_pg_params(raw: Dict[str, Any]) -> Dict[str, Any]:
        allow_priv = os.getenv("SAKURA_ALLOW_PRIVATE_POSTGRES_INTEGRATION", "false").lower() == "true"
        dsn = (raw.get("dsn") or "").strip()
        if dsn:
            parsed = urllib.parse.urlparse(dsn)
            if parsed.scheme not in ("postgresql", "postgres"):
                raise HTTPException(status_code=400, detail="PostgreSQL DSN must start with postgresql://.")
            host = parsed.hostname or ""
            port = int(parsed.port or 5432)
            database = (parsed.path or "").lstrip("/")
            username = urllib.parse.unquote(parsed.username or "")
            password = urllib.parse.unquote(parsed.password or "")
            qs = urllib.parse.parse_qs(parsed.query)
            sslmode = (qs.get("sslmode", ["prefer"])[0] or "prefer").strip()
        else:
            host = str(raw.get("host") or "").strip()
            port = int(raw.get("port") or 5432)
            database = str(raw.get("database") or "").strip()
            username = str(raw.get("username") or "").strip()
            password = str(raw.get("password") or "").strip()
            sslmode = str(raw.get("sslmode") or "prefer").strip()

        if not (host and database and username and password):
            raise HTTPException(
                status_code=400,
                detail="PostgreSQL connection requires host, database, username, and password.",
            )
        if not (1 <= port <= 65535):
            raise HTTPException(status_code=400, detail="PostgreSQL port must be between 1 and 65535.")
        if sslmode not in {"disable", "allow", "prefer", "require", "verify-ca", "verify-full"}:
            raise HTTPException(status_code=400, detail="Unsupported PostgreSQL sslmode.")

        clean_host = _assert_public_host(host, allow_private=allow_priv)

        # Reject connecting to Sakura AI's own primary DATABASE_URL
        own_db_url = (os.getenv("DATABASE_URL") or "").strip()
        if own_db_url.startswith("postgres"):
            own_parsed = urllib.parse.urlparse(own_db_url.replace("postgresql+psycopg2://", "postgresql://"))
            own_host = (own_parsed.hostname or "").lower()
            own_db = (own_parsed.path or "").lstrip("/")
            if clean_host == own_host and database == own_db:
                raise HTTPException(
                    status_code=400,
                    detail="Connecting to the platform's internal system database is prohibited.",
                )

        return {
            "host": clean_host,
            "port": port,
            "database": database,
            "username": username,
            "password": password,
            "sslmode": sslmode,
        }

    @classmethod
    def open_readonly_connection(cls, credentials: Dict[str, Any]):
        import psycopg2
        params = cls._normalize_pg_params(credentials)
        return psycopg2.connect(
            host=params["host"],
            port=params["port"],
            dbname=params["database"],
            user=params["username"],
            password=params["password"],
            sslmode=params["sslmode"],
            connect_timeout=5,
            options="-c default_transaction_read_only=on -c statement_timeout=5000",
        )

    def extract_connect_credentials(self, req: "ConnectIntegrationRequest") -> Tuple[Dict[str, Any], Dict[str, Any]]:
        cfg = req.merged_config()
        if cfg.get("connection_uri") and not cfg.get("dsn"):
            cfg["dsn"] = cfg["connection_uri"]
        if req.access_token and not cfg.get("password") and not cfg.get("dsn"):
            cfg["dsn"] = req.access_token
        params = self._normalize_pg_params(cfg)
        pub = {
            "host": params["host"],
            "port": params["port"],
            "database": params["database"],
            "sslmode": params["sslmode"],
        }
        return params, pub

    def validate_credentials(self, credentials: Dict[str, Any]) -> Dict[str, Any]:
        params = self._normalize_pg_params(credentials)
        conn = None
        try:
            conn = self.open_readonly_connection(params)
            with conn.cursor() as cur:
                cur.execute("SELECT current_user, current_database()")
                row = cur.fetchone()
            return {
                "db_user": row[0] if row else params["username"],
                "database": row[1] if row else params["database"],
                "host": params["host"],
            }
        except HTTPException:
            raise
        except Exception as exc:
            msg = str(exc).lower()
            if "password authentication failed" in msg or "authentication" in msg or "role" in msg:
                raise HTTPException(
                    status_code=400,
                    detail="PostgreSQL authentication failed: invalid username, password, or database permissions.",
                )
            raise HTTPException(
                status_code=502,
                detail="Unable to establish read-only connection to the target PostgreSQL server.",
            )
        finally:
            if conn is not None:
                try:
                    conn.close()
                except Exception:
                    pass

    def get_account_identity(self, credentials: Dict[str, Any], validation_data: Dict[str, Any]) -> str:
        db_user = validation_data.get("db_user") or credentials.get("username") or "user"
        db_name = validation_data.get("database") or credentials.get("database") or "db"
        host = validation_data.get("host") or credentials.get("host") or "postgres"
        return f"{db_user}@{host}/{db_name}"


INTEGRATION_PROVIDERS: Dict[str, BaseIntegrationProvider] = {
    "github": GitHubIntegrationProvider(),
    "google_drive": GoogleDriveIntegrationProvider(),
    "notion": NotionIntegrationProvider(),
    "slack": SlackIntegrationProvider(),
    "postgres": PostgresIntegrationProvider(),
    "jira": JiraIntegrationProvider(),
}

SUPPORTED_PROVIDERS = [
    {
        "id": p.id,
        "name": p.name,
        "category": p.category,
        "description": p.description,
        "capabilities": p.capabilities,
        "required_fields": p.required_fields,
        "external_setup": p.external_setup,
        "is_implemented": p.is_implemented,
    }
    for p in INTEGRATION_PROVIDERS.values()
]


# ─── Schemas & Serialization ──────────────────────────────────────────────────

class IntegrationResponse(BaseModel):
    id: str
    name: str
    category: str
    description: str
    state: str = Field(description="Operational state: NOT_CONFIGURED, DISCONNECTED, AUTHORIZING, CONNECTED, ERROR")
    connected: bool
    account_name: Optional[str] = None
    connected_at: Optional[str] = None
    updated_at: Optional[str] = None
    last_verified_at: Optional[str] = None
    health_status: Optional[str] = None
    capabilities: List[str] = []
    required_fields: List[str] = []
    external_setup: str = ""
    is_implemented: bool = True


class ConnectIntegrationRequest(BaseModel):
    account_name: Optional[str] = None
    access_token: Optional[str] = None
    refresh_token: Optional[str] = None
    expires_at: Optional[int] = None
    site_url: Optional[str] = None
    email: Optional[str] = None
    api_token: Optional[str] = None
    host: Optional[str] = None
    port: Optional[int] = None
    database: Optional[str] = None
    username: Optional[str] = None
    password: Optional[str] = None
    sslmode: Optional[str] = None
    dsn: Optional[str] = None
    connection_uri: Optional[str] = None
    config: Optional[Dict[str, Any]] = None

    def merged_config(self) -> Dict[str, Any]:
        merged = dict(self.config or {})
        for field_name in (
            "refresh_token",
            "expires_at",
            "site_url",
            "email",
            "api_token",
            "host",
            "port",
            "database",
            "username",
            "password",
            "sslmode",
            "dsn",
            "connection_uri",
        ):
            val = getattr(self, field_name, None)
            if val is not None and field_name not in merged:
                merged[field_name] = val
        return merged


class PostgresQueryRequest(BaseModel):
    query: str
    max_rows: Optional[int] = 100


def _serialize_integration(
    provider: BaseIntegrationProvider,
    record: Optional[UserIntegration],
) -> IntegrationResponse:
    is_connected = bool(provider.is_implemented and record and record.connected)
    cfg = (record.config_json or {}) if record else {}
    last_verified_at = cfg.get("last_verified_at")
    health_status = cfg.get("health_status")

    if is_connected:
        state = "CONNECTED"
        if not health_status:
            health_status = "HEALTHY"
    elif record and cfg.get("health_status") == "ERROR":
        state = "ERROR"
    elif provider.is_implemented:
        state = "DISCONNECTED" if (record or provider.is_oauth_configured()) else "NOT_CONFIGURED"
    else:
        state = "NOT_CONFIGURED"

    connected_at = record.created_at.isoformat() if (record and is_connected and record.created_at) else None
    updated_at = record.updated_at.isoformat() if (record and record.updated_at) else None

    return IntegrationResponse(
        id=provider.id,
        name=provider.name,
        category=provider.category,
        description=provider.description,
        state=state,
        connected=is_connected,
        account_name=record.account_name if (record and is_connected) else None,
        connected_at=connected_at,
        updated_at=updated_at,
        last_verified_at=last_verified_at,
        health_status=health_status,
        capabilities=provider.capabilities,
        required_fields=provider.required_fields,
        external_setup=provider.external_setup,
        is_implemented=provider.is_implemented,
    )


def _mark_integration_revoked(integration: UserIntegration, cfg: Dict[str, Any], db: Session) -> None:
    integration.connected = False
    cfg["health_status"] = "ERROR"
    cfg["last_verified_at"] = utc_now().isoformat()
    integration.config_json = cfg
    integration.updated_at = utc_now()
    db.commit()


def _resolve_active_credentials(
    provider_id: str,
    current_user: User,
    db: Session,
) -> Tuple[Optional[UserIntegration], Optional[Dict[str, Any]], Dict[str, Any], Optional[str]]:
    """Loads, decrypts, and (if expired) refreshes stored credentials for an active integration."""
    adapter = INTEGRATION_PROVIDERS[provider_id]
    integ = db.query(UserIntegration).filter(
        UserIntegration.user_id == current_user.id,
        UserIntegration.provider == provider_id,
        UserIntegration.connected == True,
    ).first()
    if not integ:
        return None, None, {}, f"Not connected to {adapter.name}."

    cfg = dict(integ.config_json or {})
    if not cfg.get("encrypted_credentials") and not cfg.get("encrypted_token"):
        return integ, None, cfg, f"No authenticated {adapter.name} credentials stored for this account."

    creds, cfg = _load_decrypted_credentials(integ, db)
    if not creds:
        _mark_integration_revoked(integ, cfg, db)
        return integ, None, cfg, f"Failed to decrypt {adapter.name} credentials. Please reconnect."

    # Proactive OAuth refresh if expires_at has passed
    expires_at = creds.get("expires_at")
    if expires_at and isinstance(expires_at, (int, float)) and time.time() >= float(expires_at) - 30:
        try:
            refreshed = adapter.refresh_credentials(creds)
            if refreshed:
                creds = refreshed
                cfg = _store_encrypted_credentials(cfg, creds)
                integ.config_json = cfg
                db.commit()
        except Exception:
            pass

    return integ, creds, cfg, None


# ─── Core Lifecycle Endpoints ─────────────────────────────────────────────────

@router.get("", response_model=List[IntegrationResponse])
@router.get("/", response_model=List[IntegrationResponse])
def get_integrations_status(
    current_user: User = Depends(AuthManager.get_current_user),
    db: Session = Depends(get_db),
):
    user_integrations = {
        i.provider: i
        for i in db.query(UserIntegration).filter(UserIntegration.user_id == current_user.id).all()
    }
    return [
        _serialize_integration(provider, user_integrations.get(prov_id))
        for prov_id, provider in INTEGRATION_PROVIDERS.items()
    ]


@router.post("/{provider}/connect", response_model=IntegrationResponse)
def connect_integration(
    provider: str,
    req: ConnectIntegrationRequest,
    current_user: User = Depends(AuthManager.get_current_user),
    db: Session = Depends(get_db),
):
    adapter = INTEGRATION_PROVIDERS.get(provider)
    if not adapter:
        raise HTTPException(status_code=400, detail=f"Unsupported integration provider '{provider}'")

    if not adapter.is_implemented:
        raise HTTPException(
            status_code=status.HTTP_501_NOT_IMPLEMENTED,
            detail=f"Integration provider '{provider}' is not implemented yet.",
        )

    credentials, public_meta = adapter.extract_connect_credentials(req)
    validation_data = adapter.validate_credentials(credentials)
    verified_account = adapter.get_account_identity(credentials, validation_data)

    integration = db.query(UserIntegration).filter(
        UserIntegration.user_id == current_user.id,
        UserIntegration.provider == provider,
    ).first()

    config_payload = _store_encrypted_credentials(
        integration.config_json if integration else {},
        credentials,
        public_meta,
    )
    config_payload["last_verified_at"] = utc_now().isoformat()
    config_payload["health_status"] = "HEALTHY"

    if not integration:
        integration = UserIntegration(
            id=uuid.uuid4(),
            user_id=current_user.id,
            provider=provider,
            account_name=verified_account or f"{adapter.name} Account",
            connected=True,
            config_json=config_payload,
            created_at=utc_now(),
            updated_at=utc_now(),
        )
        db.add(integration)
    else:
        integration.account_name = verified_account or integration.account_name
        integration.connected = True
        integration.config_json = config_payload
        integration.updated_at = utc_now()

    db.commit()
    db.refresh(integration)
    return _serialize_integration(adapter, integration)


@router.post("/{provider}/disconnect", response_model=IntegrationResponse)
def disconnect_integration(
    provider: str,
    current_user: User = Depends(AuthManager.get_current_user),
    db: Session = Depends(get_db),
):
    adapter = INTEGRATION_PROVIDERS.get(provider)
    if not adapter:
        raise HTTPException(status_code=400, detail=f"Unsupported integration provider '{provider}'")

    integration = db.query(UserIntegration).filter(
        UserIntegration.user_id == current_user.id,
        UserIntegration.provider == provider,
    ).first()

    if integration:
        integration.connected = False
        integration.config_json = {}
        integration.updated_at = utc_now()
        db.commit()
        db.refresh(integration)

    return _serialize_integration(adapter, integration)


@router.post("/{provider}/revalidate", response_model=IntegrationResponse)
def revalidate_integration(
    provider: str,
    current_user: User = Depends(AuthManager.get_current_user),
    db: Session = Depends(get_db),
):
    adapter = INTEGRATION_PROVIDERS.get(provider)
    if not adapter:
        raise HTTPException(status_code=400, detail=f"Unsupported integration provider '{provider}'")

    if not adapter.is_implemented:
        raise HTTPException(
            status_code=status.HTTP_501_NOT_IMPLEMENTED,
            detail=f"Integration provider '{provider}' is not implemented yet.",
        )

    integration = db.query(UserIntegration).filter(
        UserIntegration.user_id == current_user.id,
        UserIntegration.provider == provider,
    ).first()
    if not integration:
        raise HTTPException(status_code=404, detail="Integration not found.")

    creds, cfg = _load_decrypted_credentials(integration, db)
    cfg["last_verified_at"] = utc_now().isoformat()

    if not creds:
        integration.connected = False
        cfg["health_status"] = "ERROR"
    else:
        try:
            validation_data = adapter.validate_credentials(creds)
            integration.account_name = adapter.get_account_identity(creds, validation_data) or integration.account_name
            integration.connected = True
            cfg["health_status"] = "HEALTHY"
        except Exception:
            # Attempt token refresh once before marking ERROR
            refreshed = None
            try:
                refreshed = adapter.refresh_credentials(creds)
            except Exception:
                refreshed = None
            if refreshed:
                try:
                    validation_data = adapter.validate_credentials(refreshed)
                    cfg = _store_encrypted_credentials(cfg, refreshed)
                    cfg["last_verified_at"] = utc_now().isoformat()
                    cfg["health_status"] = "HEALTHY"
                    integration.account_name = adapter.get_account_identity(refreshed, validation_data) or integration.account_name
                    integration.connected = True
                except Exception:
                    integration.connected = False
                    cfg["health_status"] = "ERROR"
            else:
                integration.connected = False
                cfg["health_status"] = "ERROR"

    integration.config_json = cfg
    integration.updated_at = utc_now()
    db.commit()
    db.refresh(integration)
    return _serialize_integration(adapter, integration)


# ─── Provider Resource Operations ─────────────────────────────────────────────

@router.get("/github/repos")
async def list_github_repositories(
    current_user: User = Depends(AuthManager.get_current_user),
    db: Session = Depends(get_db),
):
    """Lists repositories accessible to user's connected GitHub integration."""
    gh_integration = db.query(UserIntegration).filter(
        UserIntegration.user_id == current_user.id,
        UserIntegration.provider == "github",
        UserIntegration.connected == True,
    ).first()
    if not gh_integration:
        return {"connected": False, "repositories": []}

    cfg = dict(gh_integration.config_json or {})
    if not cfg.get("encrypted_token") and not cfg.get("encrypted_credentials"):
        return {
            "connected": False,
            "account": gh_integration.account_name,
            "repositories": [],
            "error": "No authenticated GitHub access token stored for this account.",
        }

    creds, cfg = _load_decrypted_credentials(gh_integration, db)
    raw_token = (creds or {}).get("access_token")
    if not raw_token:
        _mark_integration_revoked(gh_integration, cfg, db)
        return {
            "connected": False,
            "account": gh_integration.account_name,
            "repositories": [],
            "error": "Failed to decrypt GitHub credentials. Please reconnect.",
        }

    try:
        req = urllib.request.Request(
            "https://api.github.com/user/repos?sort=updated&per_page=30",
            headers={
                "Authorization": f"Bearer {raw_token}",
                "User-Agent": "Sakura-AI-Platform",
                "Accept": "application/vnd.github.v3+json",
            },
        )
        with urllib.request.urlopen(req, timeout=UPSTREAM_TIMEOUT_SECONDS) as resp:
            data = json.loads(resp.read().decode("utf-8"))
            repos = [
                {
                    "name": r.get("name"),
                    "full_name": r.get("full_name"),
                    "default_branch": r.get("default_branch", "main"),
                    "clone_url": r.get("clone_url"),
                    "private": r.get("private", False),
                }
                for r in data
                if isinstance(r, dict)
            ]
            cfg["health_status"] = "HEALTHY"
            cfg["last_verified_at"] = utc_now().isoformat()
            gh_integration.config_json = cfg
            db.commit()
            return {"connected": True, "account": gh_integration.account_name, "repositories": repos}
    except urllib.error.HTTPError as he:
        if he.code in (401, 403):
            _mark_integration_revoked(gh_integration, cfg, db)
            return {
                "connected": False,
                "account": gh_integration.account_name,
                "repositories": [],
                "error": "GitHub credentials expired or revoked. Please reconnect.",
            }
        cfg["health_status"] = "DEGRADED"
        gh_integration.config_json = cfg
        db.commit()
        msg = "GitHub API rate limit reached. Please try again later." if he.code == 429 else f"Upstream GitHub service error ({he.code})."
        return {"connected": True, "account": gh_integration.account_name, "repositories": [], "error": msg}
    except Exception:
        cfg["health_status"] = "DEGRADED"
        gh_integration.config_json = cfg
        db.commit()
        return {
            "connected": True,
            "account": gh_integration.account_name,
            "repositories": [],
            "error": "Network timeout or error communicating with GitHub.",
        }


@router.get("/google_drive/files")
def list_google_drive_files(
    current_user: User = Depends(AuthManager.get_current_user),
    db: Session = Depends(get_db),
):
    """Lists recent non-trashed files from the user's connected Google Drive account."""
    integ, creds, cfg, err = _resolve_active_credentials("google_drive", current_user, db)
    if not integ or not creds:
        return {"connected": False, "files": [], **({"error": err} if err and integ else {})}

    adapter = INTEGRATION_PROVIDERS["google_drive"]
    url = "https://www.googleapis.com/drive/v3/files?pageSize=25&q=trashed%3Dfalse&fields=files(id,name,mimeType,modifiedTime,webViewLink)"

    def _fetch(tok: str) -> Dict[str, Any]:
        return _json_http_request(url, headers={"Authorization": f"Bearer {tok}"})

    try:
        try:
            data = _fetch(creds["access_token"])
        except urllib.error.HTTPError as he:
            if he.code == 401:
                refreshed = adapter.refresh_credentials(creds)
                if refreshed:
                    creds = refreshed
                    cfg = _store_encrypted_credentials(cfg, creds)
                    data = _fetch(creds["access_token"])
                else:
                    raise
            else:
                raise
        files = [
            {
                "id": f.get("id"),
                "name": f.get("name"),
                "mime_type": f.get("mimeType"),
                "modified_time": f.get("modifiedTime"),
                "web_view_link": f.get("webViewLink"),
            }
            for f in (data.get("files") or [])
            if isinstance(f, dict)
        ]
        cfg["health_status"] = "HEALTHY"
        cfg["last_verified_at"] = utc_now().isoformat()
        integ.config_json = cfg
        db.commit()
        return {"connected": True, "account": integ.account_name, "files": files}
    except urllib.error.HTTPError as he:
        if he.code in (401, 403):
            _mark_integration_revoked(integ, cfg, db)
            return {
                "connected": False,
                "account": integ.account_name,
                "files": [],
                "error": "Google Drive credentials expired, revoked, or lack permission.",
            }
        return {"connected": True, "account": integ.account_name, "files": [], "error": f"Google Drive error ({he.code})."}
    except Exception:
        return {"connected": True, "account": integ.account_name, "files": [], "error": "Unable to reach Google Drive API."}


@router.get("/notion/pages")
def list_notion_pages(
    current_user: User = Depends(AuthManager.get_current_user),
    db: Session = Depends(get_db),
):
    """Searches accessible pages and databases in the user's connected Notion workspace."""
    integ, creds, cfg, err = _resolve_active_credentials("notion", current_user, db)
    if not integ or not creds:
        return {"connected": False, "pages": [], **({"error": err} if err and integ else {})}

    try:
        data = _json_http_request(
            "https://api.notion.com/v1/search",
            method="POST",
            headers={
                "Authorization": f"Bearer {creds['access_token']}",
                "Notion-Version": "2022-06-28",
            },
            json_body={"page_size": 25},
        )
        pages = [
            {
                "id": item.get("id"),
                "object": item.get("object"),
                "url": item.get("url"),
                "last_edited_time": item.get("last_edited_time"),
            }
            for item in (data.get("results") or [])
            if isinstance(item, dict)
        ]
        cfg["health_status"] = "HEALTHY"
        cfg["last_verified_at"] = utc_now().isoformat()
        integ.config_json = cfg
        db.commit()
        return {"connected": True, "account": integ.account_name, "pages": pages}
    except urllib.error.HTTPError as he:
        if he.code in (401, 403):
            _mark_integration_revoked(integ, cfg, db)
            return {
                "connected": False,
                "account": integ.account_name,
                "pages": [],
                "error": "Notion token expired or revoked. Please reconnect.",
            }
        return {"connected": True, "account": integ.account_name, "pages": [], "error": f"Notion API error ({he.code})."}
    except Exception:
        return {"connected": True, "account": integ.account_name, "pages": [], "error": "Unable to reach Notion API."}


@router.get("/slack/channels")
def list_slack_channels(
    current_user: User = Depends(AuthManager.get_current_user),
    db: Session = Depends(get_db),
):
    """Lists accessible Slack channels for the user's connected Slack workspace."""
    integ, creds, cfg, err = _resolve_active_credentials("slack", current_user, db)
    if not integ or not creds:
        return {"connected": False, "channels": [], **({"error": err} if err and integ else {})}

    adapter = INTEGRATION_PROVIDERS["slack"]

    def _call_list(tok: str) -> Dict[str, Any]:
        return _json_http_request(
            "https://slack.com/api/conversations.list?types=public_channel,private_channel&limit=30",
            headers={"Authorization": f"Bearer {tok}"},
        )

    try:
        data = _call_list(creds["access_token"])
        if not data.get("ok") and data.get("error") == "token_expired":
            refreshed = adapter.refresh_credentials(creds)
            if refreshed:
                creds = refreshed
                cfg = _store_encrypted_credentials(cfg, creds)
                data = _call_list(creds["access_token"])

        if not data.get("ok"):
            err_code = data.get("error", "slack_error")
            if err_code in {"invalid_auth", "token_revoked", "token_expired", "account_inactive", "not_authed"}:
                _mark_integration_revoked(integ, cfg, db)
                return {
                    "connected": False,
                    "account": integ.account_name,
                    "channels": [],
                    "error": f"Slack credentials invalid or revoked ({err_code}).",
                }
            return {
                "connected": True,
                "account": integ.account_name,
                "channels": [],
                "error": f"Slack API returned error '{err_code}'.",
            }

        channels = [
            {
                "id": ch.get("id"),
                "name": ch.get("name"),
                "is_private": bool(ch.get("is_private", False)),
                "num_members": ch.get("num_members", 0),
            }
            for ch in (data.get("channels") or [])
            if isinstance(ch, dict)
        ]
        cfg["health_status"] = "HEALTHY"
        cfg["last_verified_at"] = utc_now().isoformat()
        integ.config_json = cfg
        db.commit()
        return {"connected": True, "account": integ.account_name, "channels": channels}
    except urllib.error.HTTPError as he:
        if he.code in (401, 403):
            _mark_integration_revoked(integ, cfg, db)
            return {"connected": False, "account": integ.account_name, "channels": [], "error": "Slack authorization failed."}
        return {"connected": True, "account": integ.account_name, "channels": [], "error": f"Slack HTTP error ({he.code})."}
    except Exception:
        return {"connected": True, "account": integ.account_name, "channels": [], "error": "Unable to reach Slack API."}


@router.get("/jira/issues")
def list_jira_issues(
    current_user: User = Depends(AuthManager.get_current_user),
    db: Session = Depends(get_db),
):
    """Lists recent Jira issues accessible to the user's connected Jira Cloud account."""
    integ, creds, cfg, err = _resolve_active_credentials("jira", current_user, db)
    if not integ or not creds:
        return {"connected": False, "issues": [], **({"error": err} if err and integ else {})}

    try:
        site_url = validate_public_https_url(creds.get("site_url", ""), label="Jira site_url")
        auth_hdr = JiraIntegrationProvider.build_auth_header(creds)
        data = _json_http_request(
            f"{site_url}/rest/api/3/search?maxResults=25&fields=summary,status,priority,updated",
            headers={"Authorization": auth_hdr, "Accept": "application/json"},
        )
        issues = []
        for item in (data.get("issues") or []):
            if not isinstance(item, dict):
                continue
            fields = item.get("fields") or {}
            issues.append({
                "key": item.get("key"),
                "summary": fields.get("summary"),
                "status": (fields.get("status") or {}).get("name"),
                "priority": (fields.get("priority") or {}).get("name"),
                "updated": fields.get("updated"),
            })
        cfg["health_status"] = "HEALTHY"
        cfg["last_verified_at"] = utc_now().isoformat()
        integ.config_json = cfg
        db.commit()
        return {"connected": True, "account": integ.account_name, "issues": issues}
    except urllib.error.HTTPError as he:
        if he.code in (401, 403):
            _mark_integration_revoked(integ, cfg, db)
            return {"connected": False, "account": integ.account_name, "issues": [], "error": "Jira credentials expired or lack permission."}
        return {"connected": True, "account": integ.account_name, "issues": [], "error": f"Jira API error ({he.code})."}
    except HTTPException:
        raise
    except Exception:
        return {"connected": True, "account": integ.account_name, "issues": [], "error": "Unable to reach Jira API."}


@router.get("/postgres/schema")
def inspect_postgres_schema(
    current_user: User = Depends(AuthManager.get_current_user),
    db: Session = Depends(get_db),
):
    """Inspects user-accessible tables and columns on the connected external PostgreSQL database."""
    integ, creds, cfg, err = _resolve_active_credentials("postgres", current_user, db)
    if not integ or not creds:
        return {"connected": False, "tables": [], **({"error": err} if err and integ else {})}

    conn = None
    try:
        conn = PostgresIntegrationProvider.open_readonly_connection(creds)
        with conn.cursor() as cur:
            cur.execute("SET TRANSACTION READ ONLY")
            cur.execute(
                """
                SELECT table_schema, table_name, column_name, data_type
                FROM information_schema.columns
                WHERE table_schema NOT IN ('pg_catalog', 'information_schema')
                ORDER BY table_schema, table_name, ordinal_position
                LIMIT 500
                """
            )
            rows = cur.fetchall()

        tables_map: Dict[str, List[Dict[str, str]]] = {}
        for schema_name, table_name, col_name, dtype in rows:
            fq = f"{schema_name}.{table_name}"
            tables_map.setdefault(fq, []).append({"column": col_name, "type": dtype})

        tables = [{"table": k, "columns": v} for k, v in tables_map.items()]
        cfg["health_status"] = "HEALTHY"
        cfg["last_verified_at"] = utc_now().isoformat()
        integ.config_json = cfg
        db.commit()
        return {"connected": True, "account": integ.account_name, "tables": tables}
    except HTTPException:
        raise
    except Exception as exc:
        if "authentication" in str(exc).lower():
            _mark_integration_revoked(integ, cfg, db)
            return {"connected": False, "account": integ.account_name, "tables": [], "error": "PostgreSQL credentials rejected."}
        return {"connected": True, "account": integ.account_name, "tables": [], "error": "Unable to inspect external PostgreSQL schema."}
    finally:
        if conn is not None:
            try:
                conn.close()
            except Exception:
                pass


_FORBIDDEN_PG_SQL = re.compile(
    r"\b(insert|update|delete|drop|alter|truncate|create|grant|revoke|copy|call|do|execute|set\s+role|pg_read_file|pg_ls_dir|lo_import|lo_export)\b",
    re.IGNORECASE,
)


def _validate_readonly_sql(sql: str) -> str:
    clean = (sql or "").strip()
    if not clean:
        raise HTTPException(status_code=400, detail="SQL query cannot be empty.")
    if len(clean) > 4000:
        raise HTTPException(status_code=400, detail="SQL query exceeds 4000 character limit.")
    # Strip single trailing semicolon, then forbid any remaining semicolons (no multi-statement queries)
    if clean.endswith(";"):
        clean = clean[:-1].strip()
    if ";" in clean:
        raise HTTPException(status_code=400, detail="Multiple SQL statements are prohibited.")
    if not re.match(r"^(select|with)\b", clean, re.IGNORECASE):
        raise HTTPException(status_code=400, detail="Only read-only SELECT / WITH queries are permitted.")
    if _FORBIDDEN_PG_SQL.search(clean):
        raise HTTPException(status_code=400, detail="Query contains prohibited write or administrative keywords.")
    return clean


@router.post("/postgres/query")
def execute_postgres_readonly_query(
    req: PostgresQueryRequest,
    current_user: User = Depends(AuthManager.get_current_user),
    db: Session = Depends(get_db),
):
    """Executes a bounded, read-only analytical SELECT query on the user's external PostgreSQL integration."""
    clean_sql = _validate_readonly_sql(req.query)
    row_cap = max(1, min(int(req.max_rows or 100), 200))

    integ, creds, cfg, err = _resolve_active_credentials("postgres", current_user, db)
    if not integ or not creds:
        raise HTTPException(status_code=400, detail=err or "PostgreSQL integration is not connected.")

    conn = None
    try:
        conn = PostgresIntegrationProvider.open_readonly_connection(creds)
        with conn.cursor() as cur:
            cur.execute("SET TRANSACTION READ ONLY")
            cur.execute("SET LOCAL statement_timeout = '5000ms'")
            cur.execute(clean_sql)
            columns = [desc[0] for desc in (cur.description or [])]
            fetched = cur.fetchmany(row_cap)
            rows = [
                [val.isoformat() if hasattr(val, "isoformat") else val for val in r]
                for r in fetched
            ]
        return {
            "status": "success",
            "columns": columns,
            "rows": rows,
            "row_count": len(rows),
            "truncated": len(rows) >= row_cap,
        }
    except HTTPException:
        raise
    except Exception as exc:
        msg = str(exc).lower()
        if "read-only" in msg or "cannot execute" in msg:
            raise HTTPException(status_code=400, detail="Write operations are blocked by read-only transaction policy.")
        if "statement timeout" in msg or "canceling statement" in msg:
            raise HTTPException(status_code=504, detail="Analytical query exceeded 5-second timeout.")
        raise HTTPException(status_code=400, detail="PostgreSQL query execution failed.")
    finally:
        if conn is not None:
            try:
                conn.close()
            except Exception:
                pass
