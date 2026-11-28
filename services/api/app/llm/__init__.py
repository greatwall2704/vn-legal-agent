"""LLM layer: the `LLMProvider` interface, the Gemini adapter, the fallback chain and the free-tier call counter.

Business logic does not call the SDK or httpx directly; it only uses `FallbackChain` (see architecture.md §5).
"""
