"""统一工作区聚合服务包（独立于 dms_service / ai_hub_service）。"""

from app.services.workspace.federated_project_service import get_project_federated_view
from app.services.workspace.home_service import get_workspace_home_summary

__all__ = [
    "get_project_federated_view",
    "get_workspace_home_summary",
]
