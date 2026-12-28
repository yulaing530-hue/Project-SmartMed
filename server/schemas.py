from __future__ import annotations

from typing import Any

from pydantic import BaseModel, Field


class ProfileUpdateRequest(BaseModel):
    elder_name: str = ""
    age: int | None = Field(default=None, ge=0, le=125)
    gender: str = ""
    allergies: list[str] = Field(default_factory=list)
    caregiver_name: str = ""
    caregiver_phone: str = ""
    pharmacist_phone: str = ""
    caregiver_webhook_url: str | None = None


class DraftMedInput(BaseModel):
    name: str
    name_zh: str = ""
    purpose_zh: str = ""
    nickname: str = Field(default="", max_length=30)
    nhi_code: str | None = None
    license_no: str | None = None
    visual_hint: str = ""
    dose_per_time: float = Field(default=1.0, gt=0)
    unit: str | None = None
    times_per_day: int = Field(default=3, ge=0, le=12)
    days: int = Field(default=3, ge=1, le=180)
    total: float | None = None
    timing: str = "PC"
    is_prn: bool = False
    strength_mg: float | None = None
    start_date: str | None = None
    end_date: str | None = None


class PrescriptionPreviewRequest(BaseModel):
    hospital_name: str = "本次藥單"
    clinic_nhi_id: str | None = None
    visit_date: str | None = None
    start_date: str | None = None
    meds: list[DraftMedInput] = Field(default_factory=list)


class PrescriptionCreateRequest(PrescriptionPreviewRequest):
    department: str = ""
    notice: str = ""
    acknowledge_critical_alerts: bool = False


class AdherenceSlotRequest(BaseModel):
    slot_key: str
    scheduled_date: str | None = None
    status: str = "TAKEN"
    med_id: int | None = None
    verified_by_pill_check: bool = False


class AdherenceSyncItem(BaseModel):
    prescription_med_id: int
    scheduled_date: str
    slot_key: str
    status: str = "TAKEN"
    verified_by_pill_check: bool = False
    recorded_at: str | None = None


class AdherenceSyncRequest(BaseModel):
    items: list[AdherenceSyncItem] = Field(default_factory=list)


class CaregiverPairRequest(BaseModel):
    pairing_code: str


class DemoSimulateRequest(BaseModel):
    action: str = "adherence"  # "adherence" | "scan" | "pill_verify"
    slot_key: str = "noon"


class ClinicMemoryPinRequest(BaseModel):
    clinic_nhi_id: str
    drug_key: str
    license_no: str


class MedNicknameRequest(BaseModel):
    nickname: str = Field(default="", max_length=30)


class WebhookUpdateRequest(BaseModel):
    caregiver_webhook_url: str = ""


class WebhookTestRequest(BaseModel):
    webhook_url: str | None = None


class OverdueCheckRequest(BaseModel):
    grace_minutes: int = Field(default=30, ge=0, le=720)
    target_date: str | None = None
    now_hhmm: str | None = None


class LoadPersonaRequest(BaseModel):
    persona: str = Field(default="wang_conflict", max_length=40)


class BugReportRequest(BaseModel):
    reporter_name: str = Field(default="", max_length=60)
    category: str = Field(default="other", max_length=32)
    screen_name: str = Field(default="", max_length=80)
    description: str = Field(default="", max_length=2000)
    app_version: str = Field(default="", max_length=40)
    device_model: str = Field(default="", max_length=80)
    android_sdk: str = Field(default="", max_length=32)
    server_url: str = Field(default="", max_length=200)
    log_excerpt: str = Field(default="", max_length=4000)


class ApiError(Exception):
    def __init__(self, status_code: int, code: str, message_zh: str, details: dict[str, Any] | None = None):
        super().__init__(message_zh)
        self.status_code = status_code
        self.code = code
        self.message_zh = message_zh
        self.details = details or {}
