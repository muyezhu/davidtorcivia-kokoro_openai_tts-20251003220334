"""TTS Engine for OpenAI TTS."""

from __future__ import annotations

import io
import json
import logging
import time
from asyncio import CancelledError
from typing import Iterable
from urllib.error import HTTPError, URLError
from urllib.request import Request, urlopen

from homeassistant.exceptions import HomeAssistantError

_LOGGER = logging.getLogger(__name__)


class AudioResponse:
    """A simple response wrapper with a 'content' attribute to hold audio bytes."""

    def __init__(self, content: bytes) -> None:
        self.content = content


class OpenAITTSEngine:
    def __init__(self, api_key: str, voice: str, model: str, speed: float, url: str):
        self._api_key = api_key
        self._voice = voice
        self._model = model
        self._speed = speed
        self._url = url

    def _iter_stream(self, response) -> Iterable[bytes]:
        """Yield audio chunks from the HTTP response."""

        chunk_size = 32 * 1024  # 32 KB chunks offer a good latency/memory trade-off.
        while True:
            chunk = response.read(chunk_size)
            if not chunk:
                break
            yield chunk

    def _collect_audio(self, response) -> bytes:
        """Collect the streamed audio response into bytes."""

        content_type = response.headers.get("Content-Type", "")
        if "application/json" in content_type:
            payload = response.read().decode("utf-8", errors="replace")
            _LOGGER.error(
                "TTS backend returned JSON response instead of audio: %s", payload
            )
            raise HomeAssistantError(
                "TTS backend returned an error payload instead of audio"
            )

        buffer = io.BytesIO()
        for chunk in self._iter_stream(response):
            buffer.write(chunk)
        return buffer.getvalue()

    def get_tts(
        self,
        text: str,
        speed: float | None = None,
        instructions: str | None = None,
        voice: str | None = None,
    ) -> AudioResponse:
        """Synchronous TTS request using urllib.request with streaming support.

        Kokoro FastAPI and other OpenAI-compatible servers begin emitting audio
        chunks as soon as they are ready. Streaming the response allows us to
        handle these servers efficiently while remaining compatible with
        OpenAI's hosted API.
        """

        if speed is None:
            speed = self._speed
        if voice is None:
            voice = self._voice

        headers = {
            "Content-Type": "application/json",
            "Accept": "application/octet-stream, audio/*;q=0.9, */*;q=0.1",
        }
        if self._api_key:
            headers["Authorization"] = f"Bearer {self._api_key}"

        data = {
            "model": self._model,
            "input": text,
            "voice": voice,
            "response_format": "mp3",
            "speed": speed,
        }
        if instructions is not None and self._model == "gpt-4o-mini-tts":
            data["instructions"] = instructions

        max_retries = 1
        attempt = 0
        while True:
            try:
                req = Request(
                    self._url,
                    data=json.dumps(data).encode("utf-8"),
                    headers=headers,
                    method="POST",
                )
                with urlopen(req, timeout=30) as response:
                    content = self._collect_audio(response)
                return AudioResponse(content)
            except CancelledError:
                _LOGGER.exception("TTS request cancelled")
                raise
            except (HTTPError, URLError, TimeoutError) as net_err:
                _LOGGER.exception(
                    "Network error in synchronous get_tts on attempt %d",
                    attempt + 1,
                )
                if attempt < max_retries:
                    attempt += 1
                    time.sleep(1)
                    _LOGGER.debug("Retrying HTTP call (attempt %d)", attempt + 1)
                    continue
                raise HomeAssistantError(
                    "Network error occurred while fetching TTS audio"
                ) from net_err
            except HomeAssistantError:
                raise
            except Exception as exc:
                _LOGGER.exception(
                    "Unknown error in synchronous get_tts on attempt %d",
                    attempt + 1,
                )
                if attempt < max_retries:
                    attempt += 1
                    time.sleep(1)
                    _LOGGER.debug("Retrying HTTP call (attempt %d)", attempt + 1)
                    continue
                raise HomeAssistantError(
                    "An unknown error occurred while fetching TTS audio"
                ) from exc

    def close(self):
        """Nothing to close in the synchronous version."""

        pass

    @staticmethod
    def get_supported_langs() -> list:
        return [
            "af",
            "ar",
            "hy",
            "az",
            "be",
            "bs",
            "bg",
            "ca",
            "zh",
            "hr",
            "cs",
            "da",
            "nl",
            "en",
            "et",
            "fi",
            "fr",
            "gl",
            "de",
            "el",
            "he",
            "hi",
            "hu",
            "is",
            "id",
            "it",
            "ja",
            "kn",
            "kk",
            "ko",
            "lv",
            "lt",
            "mk",
            "ms",
            "mr",
            "mi",
            "ne",
            "no",
            "fa",
            "pl",
            "pt",
            "ro",
            "ru",
            "sr",
            "sk",
            "sl",
            "es",
            "sw",
            "sv",
            "tl",
            "ta",
            "th",
            "tr",
            "uk",
            "ur",
            "vi",
            "cy",
        ]
