from __future__ import annotations

from typing import Any, Literal

from pydantic import BaseModel, Field

BusinessTrack = Literal["EPC", "STORAGE_CATL", "STORAGE_NON_CATL"]
TrackFilter = Literal["ALL", "EPC", "STORAGE_CATL", "STORAGE_NON_CATL"]
IntakeStatus = Literal["DRAFT", "BLOCKED_MISSING", "REVIEWING", "APPROVED", "RETURNED"]
RuleType = Literal[
    "COMPLIANCE_GATE",
    "BRAND_WEIGHTS",
    "ITP_BLOCK",
    "SOP_BLOCK",
    "BRAND_CATALOG",
]


class MissingFieldItem(BaseModel):
    category: str
    field: str
    label: str
    reason: str


class GeometryParams(BaseModel):
    container_size: str = ""
    zone_count: int = Field(default=1, ge=0, le=64)
    zone_volume_m3: float = Field(default=0.0, ge=0.0, le=100000.0)
    ambient_temp_range: str = ""
    ambient_humidity: str = ""
    altitude_m: int | None = Field(default=None, ge=-500, le=6000)
    vent_condition: str = ""


class ComplianceParams(BaseModel):
    country_region: str = ""
    fire_standard: str = ""
    cert_requirements: list[str] = Field(default_factory=list)
    agent_type: str = "HFC-227ea"


class OwnerParams(BaseModel):
    owner_shortlist: list[str] = Field(default_factory=list)
    redundancy_level: str = ""
    comm_protocol: str = ""
    delivery_language: str = ""


class MaterialParams(BaseModel):
    brand_modules: list[str] = Field(default_factory=list)
    prefer_existing_stock: bool = True
    ip_rating_required: str = "IP54"


class QualityDeliveryParams(BaseModel):
    fat_sat_level: str = ""
    assembly_notes: str = ""


class IntakeInputPayload(BaseModel):
    geometry: GeometryParams = Field(default_factory=GeometryParams)
    compliance: ComplianceParams = Field(default_factory=ComplianceParams)
    owner: OwnerParams = Field(default_factory=OwnerParams)
    material: MaterialParams = Field(default_factory=MaterialParams)
    quality: QualityDeliveryParams = Field(default_factory=QualityDeliveryParams)


class IntakeCreateRequest(BaseModel):
    project_name: str = Field(min_length=2, max_length=255)
    sales_opp_ref: str = Field(default="", max_length=128)
    business_track: BusinessTrack = "EPC"
    owner_group: str = Field(default="", max_length=64)
    input_payload: IntakeInputPayload = Field(default_factory=IntakeInputPayload)
    submit_for_review: bool = False


class IntakeUpdateRequest(BaseModel):
    project_name: str | None = Field(default=None, min_length=2, max_length=255)
    sales_opp_ref: str | None = Field(default=None, max_length=128)
    business_track: BusinessTrack | None = None
    owner_group: str | None = Field(default=None, max_length=64)
    input_payload: IntakeInputPayload | None = None
    submit_for_review: bool = False


class IntakeReviewRequest(BaseModel):
    action: Literal["APPROVE", "RETURN", "SUBMIT"]
    review_note: str = Field(default="", max_length=1000)


class IntakeItem(BaseModel):
    id: str
    intake_no: str
    project_name: str
    sales_opp_ref: str
    business_track: str
    owner_group: str
    status: str
    container_size: str
    zone_count: int
    zone_volume_m3: float
    altitude_m: int
    ambient_temp_range: str
    country_region: str
    fire_standard: str
    cert_requirements: list[str]
    owner_shortlist: list[str]
    redundancy_level: str
    comm_protocol: str
    delivery_language: str
    prefer_existing_stock: bool
    fat_sat_level: str
    input_payload: dict[str, Any]
    missing_fields: list[MissingFieldItem]
    review_note: str
    reviewed_by: str | None = None
    reviewed_at: str | None = None
    created_by: str
    created_at: str
    updated_at: str


class IntakeListResponse(BaseModel):
    items: list[IntakeItem]
    total: int


class SelectionRunRequest(BaseModel):
    weight_override: dict[str, float] | None = None


class SelectionLockRequest(BaseModel):
    selected_brand_code: str = Field(min_length=1, max_length=64)
    lock_note: str = Field(default="", max_length=500)


class SelectionSnapshotItem(BaseModel):
    id: str
    intake_id: str
    intake_no: str = ""
    project_name: str = ""
    business_track: str = ""
    snapshot_version: int
    is_locked: bool
    locked_by: str | None = None
    locked_at: str | None = None
    calc_result: dict[str, Any]
    veto_gate_results: list[dict[str, Any]]
    scoring_matrix: list[dict[str, Any]]
    top1_option: dict[str, Any] | None = None
    top2_option: dict[str, Any] | None = None
    selected_option: dict[str, Any] | None = None
    stock_snapshot: dict[str, Any]
    bom_preview: list[dict[str, Any]]
    itp_sop_preview: dict[str, Any]
    created_by: str
    created_at: str
    updated_at: str


class SelectionSnapshotListResponse(BaseModel):
    items: list[SelectionSnapshotItem]
    total: int


class StandardRuleUpsertRequest(BaseModel):
    rule_type: RuleType
    business_track: TrackFilter = "ALL"
    rule_key: str = Field(min_length=1, max_length=128)
    title: str = Field(min_length=1, max_length=255)
    payload: dict[str, Any]
    is_active: bool = True


class StandardRuleItem(BaseModel):
    id: str
    rule_type: str
    business_track: str
    rule_key: str
    title: str
    version: int
    payload: dict[str, Any]
    is_active: bool
    created_by: str
    created_at: str
    updated_at: str


class StandardRuleListResponse(BaseModel):
    items: list[StandardRuleItem]
    total: int


class EngineeringPermissionProfile(BaseModel):
    user_id: str
    user_name: str
    dept_name: str
    matched_group: str
    default_track: TrackFilter
    allowed_tracks: list[TrackFilter]
    track_locked: bool
    menu_permissions: dict[str, str]
    can_edit_standards: bool
    sensitive_price_access: bool


class EngineeringGroupMappingItem(BaseModel):
    id: str
    dept_keyword: str
    group_label: str
    default_track: TrackFilter
    menu_permissions: dict[str, str]
    is_active: bool
    updated_by: str
    updated_at: str


class EngineeringGroupMappingUpdateRequest(BaseModel):
    default_track: TrackFilter
    menu_permissions: dict[str, str]
    is_active: bool = True
