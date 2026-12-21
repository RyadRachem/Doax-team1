from contextvars import ContextVar

request_id_var: ContextVar[str] = ContextVar("request_id", default="-")
# Set from the X-AI-Assisted header: an audit indicator only, never a permission.
ai_assisted_var: ContextVar[bool] = ContextVar("ai_assisted", default=False)
# Set from the Idempotency-Key header (the agent sends its pending action id there).
operation_key_var: ContextVar[str | None] = ContextVar("operation_key", default=None)
