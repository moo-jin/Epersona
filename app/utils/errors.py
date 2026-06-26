class SimulatorError(Exception):
    """Base exception for user-visible simulator failures."""


class MissingApiKeyError(SimulatorError):
    """Raised when OPENAI_API_KEY is not configured."""


class InputValidationError(SimulatorError):
    """Raised when required user input is missing or invalid."""


class OpenAIServiceError(SimulatorError):
    """Raised when an OpenAI API call fails or returns invalid data."""


class CacheError(SimulatorError):
    """Raised when cache IO fails in a way that should be surfaced."""


class SimulationCancelledError(SimulatorError):
    """Raised when the user requests cancellation."""
