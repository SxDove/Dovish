"""Formal Agent capability endpoint. Runtime generation is intentionally not wired yet."""
from fastapi import APIRouter

from app.agent import FRAMEWORK_VERSION
from app.agent.contracts import AgentCapabilities
from app.agent.tools.registry import build_default_registry

router = APIRouter(prefix="/api/v1/agent", tags=["agent"])


@router.get("/capabilities", response_model=AgentCapabilities)
def agent_capabilities():
    """Expose the Agent scaffold contract and its registered read-only tools."""
    registry = build_default_registry()
    return AgentCapabilities(
        name="Dovish Research Agent",
        framework_version=FRAMEWORK_VERSION,
        status="scaffold",
        runtime_connected=False,
        principles=[
            "tools are typed and narrow",
            "facts come from PostgreSQL or registered providers",
            "numeric calculations stay deterministic",
            "tool calls and evidence will be auditable",
        ],
        tools=registry.specs(),
    )
