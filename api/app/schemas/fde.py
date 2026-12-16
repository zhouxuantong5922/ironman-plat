from typing import Literal

from pydantic import BaseModel, ConfigDict, Field

FdeTaskStatus = Literal["draft", "queued", "running", "review", "merged", "failed"]
FdeTaskSortBy = Literal["updated_at", "created_at", "code", "status"]
SortOrder = Literal["asc", "desc"]


class FdeBaseModel(BaseModel):
    model_config = ConfigDict(populate_by_name=True)


class FdeDevTaskItem(FdeBaseModel):
    id: str
    code: str
    title: str
    target_domain: str
    spec_summary: str
    repo_url: str | None = None
    base_branch: str
    branch_name: str
    status: str
    latest_run_id: str | None = None
    assigned_agent_id: str | None = None
    report_summary: str | None = None
    owner_id: str | None = None
    created_by_id: str
    created_at: str
    updated_at: str


class FdePageMeta(FdeBaseModel):
    page: int
    page_size: int
    total: int
    total_pages: int


class FdeDevTaskPageResponse(FdeBaseModel):
    data: list[FdeDevTaskItem]
    meta: FdePageMeta


class FdeDevTaskResponse(FdeBaseModel):
    data: FdeDevTaskItem


class FdeDevTaskCreateRequest(FdeBaseModel):
    code: str | None = Field(default=None, max_length=64)
    title: str = Field(..., min_length=1, max_length=200)
    target_domain: str = Field(default="cockpit", min_length=1, max_length=64, alias="targetDomain")
    spec_summary: str = Field(..., min_length=1, alias="specSummary")
    repo_url: str | None = Field(default=None, max_length=512, alias="repoUrl")
    base_branch: str = Field(default="main", min_length=1, max_length=128, alias="baseBranch")
    branch_name: str | None = Field(default=None, max_length=128, alias="branchName")
    assigned_agent_id: str | None = Field(default=None, max_length=128, alias="assignedAgentId")


class FdeDevTaskUpdateRequest(FdeBaseModel):
    title: str | None = Field(default=None, min_length=1, max_length=200)
    target_domain: str | None = Field(default=None, min_length=1, max_length=64, alias="targetDomain")
    spec_summary: str | None = Field(default=None, min_length=1, alias="specSummary")
    repo_url: str | None = Field(default=None, max_length=512, alias="repoUrl")
    base_branch: str | None = Field(default=None, min_length=1, max_length=128, alias="baseBranch")
    branch_name: str | None = Field(default=None, min_length=1, max_length=128, alias="branchName")
    status: FdeTaskStatus | None = None
    assigned_agent_id: str | None = Field(default=None, max_length=128, alias="assignedAgentId")
    report_summary: str | None = Field(default=None, alias="reportSummary")
    owner_id: str | None = Field(default=None, max_length=64, alias="ownerId")


class FdeDevTaskDispatchRequest(FdeBaseModel):
    assigned_agent_id: str | None = Field(default=None, max_length=128, alias="assignedAgentId")
    prompt: str | None = Field(default=None, max_length=4000)
    idempotency_key: str | None = Field(default=None, max_length=64, alias="idempotencyKey")


class FdeDevTaskDispatchData(FdeBaseModel):
    task: FdeDevTaskItem
    run_id: str
    idempotent_replay: bool
    dispatch_mode: Literal["simulated"] = "simulated"
    message: str


class FdeDevTaskDispatchResponse(FdeBaseModel):
    data: FdeDevTaskDispatchData


class FdeDevlogItem(FdeBaseModel):
    date: str
    file_name: str
    relative_path: str
    title: str
    summary: str
    requirement_count: int
    updated_at: str
    content: str


class FdeDevlogListResponse(FdeBaseModel):
    data: list[FdeDevlogItem]
    total: int
