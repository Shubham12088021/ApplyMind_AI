class LLMError(Exception):
    """Provider, configuration or inference failure safe to display in the CLI."""


class InvalidResponse(LLMError):
    """The provider did not return a complete, usable answer."""
