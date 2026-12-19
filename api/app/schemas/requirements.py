from typing import Literal

from pydantic import BaseModel, ConfigDict, Field

RequirementCategory = Literal[
    "bom_design",
    "mrp_supply",
    "sales_project",
    "field_service",
    "mfg_quality",
    "finance_cost",
    "erp_data_sync",
    "ai_efficiency",
]

RequirementPriority = Literal["P0", "P1", "P2", "P3"]
RequirementFrequency = Literal["daily", "weekly", "monthly", "project"]
RequirementStatus = Literal[
    "submitted",
    "triaged",
    "in_progress",
    "completed",
    "rejected",
]


class RequirementBaseModel(BaseModel):
    model_config = ConfigDict(from_attributes=True)


class RequirementImageAttachment(RequirementBaseModel):
    url: str = Field(..., min_length=1, max_length=500)
    name: str = Field(default="image.png", max_length=200)
    size: int = Field(default=0, ge=0)


class RequirementImageUploadRequest(RequirementBaseModel):
    filename: str = Field(default="screenshot.png", max_length=200)
    content_type: str = Field(default="image/png", max_length=80)
    data_base64: str = Field(..., min_length=16)


class RequirementImageUploadResponse(RequirementBaseModel):
    url: str
    name: str
    size: int


class OptionItem(RequirementBaseModel):
    value: str
    label: str
    hint: str | None = None
    default_route: str | None = None


class RequirementMetaResponse(RequirementBaseModel):
    categories: list[OptionItem]
    delivery_channels: list[OptionItem]
    departments: list[str]
    current_user_name: str
    current_user_department: str
    can_triage: bool


class RequirementItem(RequirementBaseModel):
    id: str
    req_code: str
    title: str
    category: str
    category_label: str
    business_scenario: str
    expected_outcome: str | None = None
    frequency: str
    priority: str
    submitter_id: str
    submitter_name: str
    department_name: str
    source_route: str | None = None
    attachments: list[RequirementImageAttachment] = Field(default_factory=list)
    is_read: bool
    read_by: str | None = None
    read_at: str | None = None
    status: str
    is_completed: bool
    refined_title: str | None = None
    refined_plan: str | None = None
    owner_name: str | None = None
    delivery_channel: str | None = None
    delivery_channel_label: str | None = None
    delivery_route: str | None = None
    target_release: str | None = None
    completion_note: str | None = None
    completed_at: str | None = None
    created_at: str
    updated_at: str


class RequirementSummary(RequirementBaseModel):
    total: int
    unread_count: int
    read_count: int
    in_progress_count: int
    completed_count: int
    pending_count: int


class RequirementListResponse(RequirementBaseModel):
    data: list[RequirementItem]
    total: int
    page: int
    page_size: int
    summary: RequirementSummary


class RequirementCreateRequest(RequirementBaseModel):
    title: str = Field(..., min_length=2, max_length=160)
    category: RequirementCategory
    business_scenario: str = Field(..., min_length=4, max_length=4000)
    expected_outcome: str | None = Field(default=None, max_length=2000)
    frequency: RequirementFrequency = "weekly"
    priority: RequirementPriority = "P2"
    department_name: str | None = Field(default=None, max_length=120)
    source_route: str | None = Field(default=None, max_length=200)
    attachments: list[RequirementImageAttachment] = Field(default_factory=list, max_length=5)


class RequirementReadToggleRequest(RequirementBaseModel):
    is_read: bool = True


class RequirementTriageRequest(RequirementBaseModel):
    is_read: bool | None = None
    status: RequirementStatus | None = None
    is_completed: bool | None = None
    refined_title: str | None = Field(default=None, max_length=160)
    refined_plan: str | None = Field(default=None, max_length=4000)
    owner_name: str | None = Field(default=None, max_length=80)
    delivery_channel: str | None = Field(default=None, max_length=64)
    delivery_route: str | None = Field(default=None, max_length=200)
    target_release: str | None = Field(default=None, max_length=64)
    completion_note: str | None = Field(default=None, max_length=2000)


class RequirementSingleResponse(RequirementBaseModel):
    data: RequirementItem
