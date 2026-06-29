from __future__ import annotations


class SonarError(Exception):
    status = 500
    code = "sonar_error"

    def __init__(self, message: str | None = None):
        super().__init__(message or self.code)
        self.message = message or self.code

    def to_dict(self) -> dict:
        return {
            "ok": False,
            "error": {
                "code": self.code,
                "message": self.message,
            },
        }


class InvalidRequest(SonarError):
    status = 400
    code = "invalid_request"


class ModelUnavailable(SonarError):
    status = 503
    code = "model_unavailable"


class MicrophoneUnavailable(SonarError):
    status = 503
    code = "microphone_unavailable"


class CaptureFailed(SonarError):
    status = 500
    code = "capture_failed"
