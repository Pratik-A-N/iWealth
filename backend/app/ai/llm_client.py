import anthropic
from openai import OpenAI

DEFAULT_MODELS: dict[str, str] = {
    "grok": "grok-3-mini",
    "anthropic": "claude-sonnet-4-6",
    "openai": "gpt-4o-mini",
}


def call_llm(
    prompt: str,
    system_prompt: str,
    provider: str,
    api_key: str,
    model: str = "",
    max_tokens: int = 600,
) -> tuple[str, int, int]:
    """
    Call the specified LLM provider and return (text, input_tokens, output_tokens).
    Timeout = 30 s. Raises on any API error (auth, network, etc.).
    """
    resolved_model = model or DEFAULT_MODELS[provider]

    if provider == "anthropic":
        client = anthropic.Anthropic(api_key=api_key, timeout=30)
        resp = client.messages.create(
            model=resolved_model,
            max_tokens=max_tokens,
            system=system_prompt,
            messages=[{"role": "user", "content": prompt}],
        )
        return resp.content[0].text, resp.usage.input_tokens, resp.usage.output_tokens

    # grok and openai both use the OpenAI-compatible SDK
    base_url = "https://api.x.ai/v1" if provider == "grok" else None
    client = OpenAI(api_key=api_key, base_url=base_url, timeout=30)
    resp = client.chat.completions.create(
        model=resolved_model,
        max_tokens=max_tokens,
        messages=[
            {"role": "system", "content": system_prompt},
            {"role": "user", "content": prompt},
        ],
    )
    text = resp.choices[0].message.content or ""
    return text, resp.usage.prompt_tokens, resp.usage.completion_tokens
