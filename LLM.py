from __future__ import annotations

from typing import Any

from langchain.chat_models import init_chat_model

from cc_switch_config import load_codex_provider_config
from Model import (
    ModelProfile,
    env_key_for_provider,
    has_provider_key,
    profile_for_agent,
    resolve_provider_base_url,
    resolve_provider_key,
)


class MissingModelKey(RuntimeError):
    pass


def active_codex_model_name() -> str:
    profile = profile_for_agent("master")
    return profile.model


def active_codex_provider_summary() -> dict[str, str | bool | None]:
    config = load_codex_provider_config()
    profile = profile_for_agent("master")
    return {
        "model": profile.model,
        "provider_kind": profile.provider,
        "provider": "local" if config else "environment",
        "base_url": None,
        "has_api_key": bool(resolve_provider_key(profile.provider, "master")),
    }


def build_chat_model(profile: ModelProfile, agent_id: str | None = None) -> Any:
    provider_key = resolve_provider_key(profile.provider, agent_id)
    if not provider_key and not has_provider_key(profile.provider):
        key_name = env_key_for_provider(profile.provider)
        fallback = " or CODEX_API_KEY" if profile.provider == "openai" else ""
        raise MissingModelKey(f"Missing {key_name}{fallback}; set it before calling {profile.provider}:{profile.model}.")

    if profile.provider == "deepseek":
        from langchain_openai import ChatOpenAI

        return ChatOpenAI(
            model=profile.model,
            api_key=provider_key,
            base_url=resolve_provider_base_url("deepseek", agent_id) or "https://api.deepseek.com",
            temperature=profile.temperature,
            max_tokens=profile.max_tokens,
            timeout=90,
            max_retries=0,
        )

    model_id = profile.model
    kwargs = {
        "temperature": profile.temperature,
        "max_tokens": profile.max_tokens,
    }
    if profile.provider == "openai":
        # Never overwrite process-wide settings shared with concurrent agents.
        # Orchestrator owns the retry budget.
        kwargs.update(api_key=provider_key, timeout=90, max_retries=0)
        base_url = resolve_provider_base_url("openai", agent_id)
        if base_url:
            kwargs["base_url"] = base_url
        model_id = f"openai:{profile.model}"
    else:
        kwargs["model_provider"] = profile.provider

    return init_chat_model(model_id, **kwargs)


def invoke_agent(agent_id: str, prompt: str) -> str:
    from qflow_app.connections import current_connection
    connection = current_connection.get()
    if connection:
        return connection.complete(prompt)
    profile = profile_for_agent(agent_id)
    model = build_chat_model(profile, agent_id)
    response = model.invoke(prompt)
    if (getattr(response, "response_metadata", None) or {}).get("finish_reason") == "length":
        raise ValueError("incomplete output: token limit reached")
    return getattr(response, "content", str(response))


def invoke_codex_rag(question: str, rag_context: str) -> str:
    prompt = f"""你是 QuantumFlow 里的 Codex AI Assistant。
请用中文回答，语气简洁、工程化、可执行。
必须优先遵循 RAG 上下文；如果上下文不足，明确说明你是在基于当前系统设计做推断。
不要泄露或复述任何 API Key、token、secret。

RAG 上下文：
{rag_context or "暂无额外片段。"}

用户问题：
{question}
"""
    return invoke_agent("master", prompt).strip()


if __name__ == "__main__":
    try:
        print(invoke_agent("frontend", "用一句话说明 QuantumFlow 是什么。"))
    except MissingModelKey as exc:
        print(exc)
