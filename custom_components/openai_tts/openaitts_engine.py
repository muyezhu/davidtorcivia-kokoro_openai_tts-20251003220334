"""
TTS Engine for OpenAI TTS.
"""
import json
import logging
import time
import requests
from asyncio import CancelledError
from collections.abc import Generator

from homeassistant.exceptions import HomeAssistantError

_LOGGER = logging.getLogger(__name__)


class OpenAITTSEngine:
    """TTS Engine for OpenAI and compatible services."""

    def __init__(
        self,
        api_key: str,
        voice: str,
        model: str,
        speed: float,
        url: str,
        engine: str,
    ):
        """Initialize the TTS engine."""
        self._api_key = api_key
        self._voice = voice
        self._model = model
        self._speed = speed
        self._url = url
        self._engine = engine
        self._session = requests.Session()

    def _make_request(
        self,
        text: str,
        speed: float | None = None,
        instructions: str | None = None,
        voice: str | None = None,
        stream: bool = False,
    ) -> requests.Response:
        """Helper to make the HTTP request."""
        if speed is None:
            speed = self._speed
        if voice is None:
            voice = self._voice

        headers = {"Content-Type": "application/json"}
        if self._api_key and self._engine == "OpenAI":
            headers["Authorization"] = f"Bearer {self._api_key}"

        model = "kokoro" if self._engine == "Kokoro" else self._model

        data = {
            "model": model,
            "input": text,
            "voice": voice,
            "response_format": "mp3",
            "speed": speed,
        }

        # Only add instructions if they are provided and the engine is OpenAI with a compatible model
        if (
            instructions is not None
            and self._model == "gpt-4o-mini-tts"
            and self._engine == "OpenAI"
        ):
            data["instructions"] = instructions

        max_retries = 1
        attempt = 0
        while True:
            try:
                response = self._session.post(
                    self._url,
                    data=json.dumps(data),
                    headers=headers,
                    timeout=30,
                    stream=stream,
                )
                response.raise_for_status()
                return response
            except CancelledError:
                _LOGGER.exception("TTS request cancelled")
                raise
            except requests.exceptions.RequestException as net_err:
                _LOGGER.exception(
                    "Network error in TTS request on attempt %d", attempt + 1
                )
                if attempt < max_retries:
                    attempt += 1
                    time.sleep(1)
                    _LOGGER.debug("Retrying HTTP call (attempt %d)", attempt + 1)
                    continue
                else:
                    raise HomeAssistantError(
                        "Network error occurred while fetching TTS audio"
                    ) from net_err
            except Exception as exc:
                _LOGGER.exception(
                    "Unknown error in TTS request on attempt %d", attempt + 1
                )
                if attempt < max_retries:
                    attempt += 1
                    time.sleep(1)
                    _LOGGER.debug("Retrying HTTP call (attempt %d)", attempt + 1)
                    continue
                else:
                    raise HomeAssistantError(
                        "An unknown error occurred while fetching TTS audio"
                    ) from exc

    def get_tts(
        self,
        text: str,
        speed: float | None = None,
        instructions: str | None = None,
        voice: str | None = None,
    ) -> bytes:
        """Synchronous TTS request to get all audio data at once."""
        response = self._make_request(
            text, speed, instructions, voice, stream=False
        )
        return response.content

    def get_tts_stream(
        self,
        text: str,
        speed: float | None = None,
        instructions: str | None = None,
        voice: str | None = None,
    ) -> Generator[bytes, None, None]:
        """Stream TTS request."""
        response = self._make_request(
            text, speed, instructions, voice, stream=True
        )
        for chunk in response.iter_content(chunk_size=8192):
            yield chunk

    def close(self):
        """Close the session."""
        self._session.close()

    @staticmethod
    def get_supported_langs() -> list[str]:
        """Return a list of supported languages."""
        return [
            "af", "ar", "hy", "az", "be", "bs", "bg", "ca", "zh", "hr",
            "cs", "da", "nl", "en", "et", "fi", "fr", "gl", "de", "el",
            "he", "hi", "hu", "is", "id", "it", "ja", "kn", "kk", "ko",
            "lv", "lt", "mk", "ms", "mr", "mi", "ne", "no", "fa", "pl",
            "pt", "ro", "ru", "sr", "sk", "sl", "es", "sw", "sv", "tl",
            "ta", "th", "tr", "uk", "ur", "vi", "cy",
        ]