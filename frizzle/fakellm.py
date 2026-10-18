class FakeLLM:
    def __init__(self, replies: list, model: str = "fake-model"):
        self.replies = list(replies)
        self.model_id = model
        self.calls: list[dict] = []

    def model_name(self) -> str:
        return self.model_id

    def chat(
        self,
        role,
        messages,
        *,
        max_tokens,
        temperature,
        schema=None,
        timeout_s=60,
    ) -> tuple[str, int]:
        self.calls.append(
            {
                "role": role,
                "messages": messages,
                "schema": schema,
                "max_tokens": max_tokens,
                "temperature": temperature,
            }
        )
        if not self.replies:
            raise AssertionError("FakeLLM has no replies left")
        r = self.replies.pop(0)
        if isinstance(r, Exception):
            raise r
        if callable(r):
            return (str(r(role, messages)), 5)
        return (r, 5)

    def ping(self) -> bool:
        return True
