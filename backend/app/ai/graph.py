"""LangGraph state machine for the AI Assistant (Module 18).

Canonical two-node ReAct loop (AI_ASSISTANT_ARCHITECTURE.md §2): an
`agent` node calls the LLM (with the role-scoped tools from
`app/ai/tools.py` bound); if the LLM's response includes tool calls, a
`tools` node executes them (via LangGraph's prebuilt `ToolNode`, which
never does anything but invoke the already-authorization-checked tool
functions) and loops back to `agent`; otherwise the graph ends and the
last AI message is the final response.

No custom retry/circuit-breaker wiring here (AI_ASSISTANT_ARCHITECTURE.md
§12/§14 describe those as infra-level concerns) — `ChatService` is where
LLM-provider failures are caught and mapped to `ExternalServiceError`,
consistent with every other external-dependency failure in this codebase.
"""

from __future__ import annotations

from typing import Annotated, TypedDict

from langchain_anthropic import ChatAnthropic
from langchain_core.messages import AnyMessage, SystemMessage
from langchain_core.tools import StructuredTool
from langgraph.graph import END, StateGraph
from langgraph.graph.message import add_messages
from langgraph.prebuilt import ToolNode

from app.core.config import Settings


class AssistantState(TypedDict):
    messages: Annotated[list[AnyMessage], add_messages]


def build_graph(*, tools: list[StructuredTool], system_prompt: str, settings: Settings):
    """Compile the assistant's LangGraph state machine for one request.

    Args:
        tools: The role-scoped tool list this conversation may call
            (already filtered by `app/ai/tools.py::build_tools`).
        system_prompt: The composed system prompt (`app/ai/prompts.py`).
        settings: Application settings — supplies the model name/API key.

    Returns:
        A compiled LangGraph graph, ready for `.invoke()`/`.stream()` with
        an `AssistantState`.
    """
    if settings.LLM_PROVIDER == "groq":
        from langchain_groq import ChatGroq

        model_name = (
            settings.LLM_MODEL_NAME
            if settings.LLM_MODEL_NAME and "claude" not in settings.LLM_MODEL_NAME
            else "llama-3.3-70b-versatile"
        )
        llm = ChatGroq(
            model=model_name,
            api_key=settings.GROQ_API_KEY,
            max_tokens=settings.LLM_MAX_TOKENS,
            temperature=settings.LLM_TEMPERATURE,
            request_timeout=10,
        )
    else:
        llm = ChatAnthropic(
            model=settings.LLM_MODEL_NAME,
            api_key=settings.ANTHROPIC_API_KEY,
            max_tokens=settings.LLM_MAX_TOKENS,
            temperature=settings.LLM_TEMPERATURE,
            timeout=10,
        )
    llm_with_tools = llm.bind_tools(tools) if tools else llm

    def agent_node(state: AssistantState) -> AssistantState:
        messages = [SystemMessage(content=system_prompt), *state["messages"]]
        response = llm_with_tools.invoke(messages)
        return {"messages": [response]}

    def should_continue(state: AssistantState) -> str:
        last = state["messages"][-1]
        if getattr(last, "tool_calls", None):
            return "tools"
        return END

    graph = StateGraph(AssistantState)
    graph.add_node("agent", agent_node)
    # Always wire the tools node/edges, even when `tools` is empty — with
    # no tools bound to the LLM (`llm_with_tools = llm` above) it will
    # never emit a tool call, so `should_continue` always routes straight
    # to END; keeping the graph shape uniform avoids a second code path.
    graph.add_node("tools", ToolNode(tools))
    graph.add_conditional_edges("agent", should_continue, {"tools": "tools", END: END})
    graph.add_edge("tools", "agent")
    graph.set_entry_point("agent")
    return graph.compile()
