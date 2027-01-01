"""FDE 扩展网关服务子包（PAT 令牌、单体注册表、统一多服务类型×多协议通道、全局路由策略与代理）。"""

from app.services.fde_gateway.llm_providers import (
    create_llm_provider,
    delete_llm_provider,
    get_routing_policy,
    list_llm_providers,
    set_default_llm_provider,
    test_llm_provider_connection,
    update_llm_provider,
    update_routing_policy,
)
from app.services.fde_gateway.llm_proxy_service import (
    list_proxy_models,
    proxy_anthropic_messages,
    proxy_openai_chat_completions,
)
from app.services.fde_gateway.pat_service import (
    authenticate_pat_user,
    create_user_pat,
    list_user_pats,
    revoke_tokens_for_inactive_users,
    revoke_user_pat,
)
from app.services.fde_gateway.tool_registry_service import (
    build_tool_setup_snippet,
    create_lab_tool,
    delete_lab_tool,
    list_lab_tools,
    update_lab_tool,
)

__all__ = [
    "authenticate_pat_user",
    "build_tool_setup_snippet",
    "create_lab_tool",
    "create_llm_provider",
    "create_user_pat",
    "delete_lab_tool",
    "delete_llm_provider",
    "get_routing_policy",
    "list_lab_tools",
    "list_llm_providers",
    "list_proxy_models",
    "list_user_pats",
    "proxy_anthropic_messages",
    "proxy_openai_chat_completions",
    "revoke_tokens_for_inactive_users",
    "revoke_user_pat",
    "set_default_llm_provider",
    "test_llm_provider_connection",
    "update_lab_tool",
    "update_llm_provider",
    "update_routing_policy",
]
