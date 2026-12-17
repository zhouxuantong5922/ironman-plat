from __future__ import annotations

from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field

RuleCode = Literal["MISSING_BOM", "CODE_MISMATCH", "BOM_DIFF", "SUPPLY_DEMAND_GATE"]
Severity = Literal["CRITICAL", "WARNING", "INFO"]
AckStatus = Literal["OPEN", "ACKNOWLEDGED", "IGNORED_WHITELIST", "RESOLVED"]


class MrpAuditBaseModel(BaseModel):
    model_config = ConfigDict(populate_by_name=True)


class PageMeta(MrpAuditBaseModel):
    page: int
    pageSize: int
    total: int
    totalPages: int


class NotifyLogItem(MrpAuditBaseModel):
    id: str
    runId: str
    channel: str
    recipients: str | None = None
    subject: str | None = None
    issueCount: int
    status: str
    errorMessage: str | None = None
    sentAt: str | None = None
    createdAt: str


class RunItem(MrpAuditBaseModel):
    id: str
    runNo: str
    triggerType: str
    status: str
    startedAt: str
    finishedAt: str | None = None
    durationMs: int | None = None
    summary: dict[str, Any] = Field(default_factory=dict)
    errorMessage: str | None = None
    notifyStatus: str | None = None
    notifyLogs: list[NotifyLogItem] = Field(default_factory=list)


class IssueItem(MrpAuditBaseModel):
    id: str
    runId: str
    ruleCode: str
    severity: str
    fingerprint: str
    docType: str
    docNo: str | None = None
    lineNo: str | None = None
    materialCode: str | None = None
    materialName: str | None = None
    projectCode: str | None = None
    ownerName: str | None = None
    title: str
    detail: dict[str, Any] = Field(default_factory=dict)
    qty: float | None = None
    ackStatus: AckStatus
    ackBy: str | None = None
    ackNote: str | None = None
    ackAt: str | None = None
    createdAt: str


class IssueListResponse(MrpAuditBaseModel):
    data: list[IssueItem]
    meta: PageMeta


class IssueResponse(MrpAuditBaseModel):
    data: IssueItem


class IssueAckRequest(MrpAuditBaseModel):
    ackStatus: Literal["ACKNOWLEDGED", "IGNORED_WHITELIST", "OPEN"]
    ackNote: str | None = Field(default=None, max_length=500)


class RunListResponse(MrpAuditBaseModel):
    data: list[RunItem]
    meta: PageMeta


class RunResponse(MrpAuditBaseModel):
    data: RunItem


class OverviewKpis(MrpAuditBaseModel):
    missingBomIssueCount: int = 0
    missingBomDocCount: int = 0
    missingBomQty: float = 0.0
    missingBomCritical: int = 0
    missingBomWarning: int = 0
    codeMismatchCritical: int = 0
    codeMismatchWarning: int = 0
    codeMismatchTotal: int = 0
    bomDiffCritical: int = 0
    bomDiffInfo: int = 0
    bomDiffTotal: int = 0
    pendingTotal: int = 0
    totalIssues: int = 0
    acknowledgedCount: int = 0
    ignoredWhitelistCount: int = 0
    resolvedCount: int = 0


class TrendPoint(MrpAuditBaseModel):
    date: str
    missingBom: int = 0
    codeMismatch: int = 0
    bomDiff: int = 0
    critical: int = 0
    total: int = 0


class SchedulerInfo(MrpAuditBaseModel):
    enabled: bool
    cronTimes: list[str]
    emailEnabled: bool
    projectCodeRegex: str
    dataSource: str


class OverviewResponse(MrpAuditBaseModel):
    latestRun: RunItem | None = None
    kpis: OverviewKpis
    trend: list[TrendPoint]
    scheduler: SchedulerInfo


class EmailPreviewResponse(MrpAuditBaseModel):
    runId: str
    runNo: str
    subject: str
    html: str
    recipients: list[str]
    recipientGroups: dict[str, list[str]]
    issueCount: int
    emailEnabled: bool
