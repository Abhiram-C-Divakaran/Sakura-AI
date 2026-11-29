import os
import tempfile
from typing import Optional
from fastapi import APIRouter, Depends, HTTPException, UploadFile, File, Form, status
from sqlalchemy.orm import Session
from openai import AsyncOpenAI, BadRequestError, AuthenticationError, PermissionDeniedError

from database.db import get_db
from database.models import User
from auth.manager import AuthManager

router = APIRouter(prefix="/audio", tags=["audio"])

MAX_AUDIO_UPLOAD_BYTES = 25 * 1024 * 1024  # 25 MB (Whisper upstream hard cap)
AUDIO_PROVIDER_TIMEOUT_SECONDS = float(os.getenv("AUDIO_TIMEOUT_SECONDS", "30.0"))
ALLOWED_AUDIO_EXTENSIONS = frozenset({
    ".webm", ".wav", ".mp3", ".m4a", ".ogg", ".mp4", ".flac", ".mpeg", ".mpga"
})


@router.post("/transcribe")
async def transcribe_audio(
    file: UploadFile = File(...),
    language: Optional[str] = Form(None),
    current_user: User = Depends(AuthManager.get_current_user),
    db: Session = Depends(get_db)
):
    """
    Transcribes audio file to text using Groq Whisper (ultra low-latency) or OpenAI Whisper.
    Supports .webm, .wav, .mp3, .m4a, .ogg, .mp4, .flac, .mpeg, .mpga formats (max 25 MB).
    Separates unconfigured providers (503), invalid client audio (400), and upstream gateway errors (502).
    """
    if not file:
        raise HTTPException(status_code=400, detail="No audio file provided")

    raw_filename = (file.filename or "recording.webm").replace("\\", "/")
    safe_basename = os.path.basename(raw_filename.strip()) or "recording.webm"
    ext = (os.path.splitext(safe_basename)[1] or ".webm").lower()
    if ext not in ALLOWED_AUDIO_EXTENSIONS:
        raise HTTPException(
            status_code=400,
            detail=f"Unsupported audio file extension '{ext}'.",
        )

    groq_key = (os.getenv("GROQ_API_KEY") or "").strip()
    openai_key = (os.getenv("OPENAI_API_KEY") or "").strip()

    total_bytes = 0
    tmp_path = None
    try:
        with tempfile.NamedTemporaryFile(suffix=ext, delete=False) as tmp:
            tmp_path = tmp.name
            while True:
                chunk = await file.read(1024 * 1024)
                if not chunk:
                    break
                total_bytes += len(chunk)
                if total_bytes > MAX_AUDIO_UPLOAD_BYTES:
                    raise HTTPException(
                        status_code=413,
                        detail="Audio file exceeds maximum allowed size of 25MB.",
                    )
                tmp.write(chunk)

        if total_bytes == 0:
            raise HTTPException(status_code=400, detail="Empty audio recording received")

        if not groq_key and not openai_key:
            raise HTTPException(
                status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
                detail="Voice transcription is unavailable because audio processing models are not configured on this server.",
            )

        clean_lang = (language or "").strip() or None
        last_upstream_error: Optional[str] = None

        # Priority 1: Groq Whisper
        if groq_key:
            try:
                groq_client = AsyncOpenAI(
                    api_key=groq_key,
                    base_url="https://api.groq.com/openai/v1",
                    timeout=AUDIO_PROVIDER_TIMEOUT_SECONDS,
                )
                with open(tmp_path, "rb") as audio_f:
                    kwargs = {
                        "file": audio_f,
                        "model": "whisper-large-v3",
                        "response_format": "json",
                        "temperature": 0.0,
                    }
                    if clean_lang:
                        kwargs["language"] = clean_lang
                    transcription = await groq_client.audio.transcriptions.create(**kwargs)
                text = transcription.text if hasattr(transcription, "text") else str(transcription)
                return {
                    "status": "success",
                    "text": (text or "").strip(),
                    "provider": "groq-whisper-large-v3",
                    "duration_bytes": total_bytes,
                }
            except BadRequestError as e:
                raise HTTPException(
                    status_code=status.HTTP_400_BAD_REQUEST,
                    detail="Invalid or unreadable audio file format.",
                ) from e
            except (AuthenticationError, PermissionDeniedError):
                last_upstream_error = "Groq audio credentials were rejected."
            except Exception:
                last_upstream_error = "Groq transcription service is temporarily unavailable."

        # Priority 2: OpenAI Whisper
        if openai_key:
            try:
                openai_client = AsyncOpenAI(
                    api_key=openai_key,
                    timeout=AUDIO_PROVIDER_TIMEOUT_SECONDS,
                )
                with open(tmp_path, "rb") as audio_f:
                    kwargs = {
                        "file": audio_f,
                        "model": "whisper-1",
                        "response_format": "json",
                        "temperature": 0.0,
                    }
                    if clean_lang:
                        kwargs["language"] = clean_lang
                    transcription = await openai_client.audio.transcriptions.create(**kwargs)
                text = transcription.text if hasattr(transcription, "text") else str(transcription)
                return {
                    "status": "success",
                    "text": (text or "").strip(),
                    "provider": "openai-whisper-1",
                    "duration_bytes": total_bytes,
                }
            except BadRequestError as e:
                raise HTTPException(
                    status_code=status.HTTP_400_BAD_REQUEST,
                    detail="Invalid or unreadable audio file format.",
                ) from e
            except (AuthenticationError, PermissionDeniedError):
                last_upstream_error = "OpenAI audio credentials were rejected."
            except Exception:
                last_upstream_error = "OpenAI transcription service is temporarily unavailable."

        raise HTTPException(
            status_code=status.HTTP_502_BAD_GATEWAY,
            detail=last_upstream_error or "Audio transcription provider failed to process the recording.",
        )

    finally:
        if tmp_path and os.path.exists(tmp_path):
            try:
                os.remove(tmp_path)
            except Exception:
                pass
