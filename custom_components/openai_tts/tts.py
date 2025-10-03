"""
Setting up TTS entity.
"""
from __future__ import annotations
import logging
import os
import subprocess
import tempfile
import time
from asyncio import CancelledError
from collections.abc import AsyncGenerator

from homeassistant.components.tts import TextToSpeechEntity, TtsAudioType
from homeassistant.config_entries import ConfigEntry
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity_platform import AddEntitiesCallback
from homeassistant.helpers.entity import generate_entity_id
from .const import (
    CONF_API_KEY,
    CONF_MODEL,
    CONF_SPEED,
    CONF_VOICE,
    CONF_INSTRUCTIONS,
    CONF_URL,
    DOMAIN,
    UNIQUE_ID,
    CONF_CHIME_ENABLE,
    CONF_CHIME_SOUND,
    CONF_NORMALIZE_AUDIO,
    CONF_ENGINE,
    CONF_STREAM,
)
from .openaitts_engine import OpenAITTSEngine
from homeassistant.exceptions import MaxLengthExceeded

_LOGGER = logging.getLogger(__name__)


async def async_setup_entry(
    hass: HomeAssistant,
    config_entry: ConfigEntry,
    async_add_entities: AddEntitiesCallback,
) -> None:
    """Set up OpenAI TTS entry."""
    engine = OpenAITTSEngine(
        api_key=config_entry.data.get(CONF_API_KEY),
        voice=config_entry.data[CONF_VOICE],
        model=config_entry.data[CONF_MODEL],
        speed=config_entry.data.get(CONF_SPEED, 1.0),
        url=config_entry.data[CONF_URL],
        engine=config_entry.data.get(CONF_ENGINE, "OpenAI"),
    )
    async_add_entities([OpenAITTSEntity(hass, config_entry, engine)])


class OpenAITTSEntity(TextToSpeechEntity):
    """OpenAI TTS entity."""

    _attr_has_entity_name = True
    _attr_should_poll = False

    def __init__(
        self, hass: HomeAssistant, config: ConfigEntry, engine: OpenAITTSEngine
    ) -> None:
        """Initialize the entity."""
        self.hass = hass
        self._engine = engine
        self._config = config
        self._attr_unique_id = config.data.get(UNIQUE_ID)
        if not self._attr_unique_id:
            self._attr_unique_id = (
                f"{config.data.get(CONF_URL)}_{config.data.get(CONF_MODEL)}"
            )
        base_name = self._config.data.get(CONF_MODEL, "").upper()
        self.entity_id = generate_entity_id(
            "tts.openai_tts_{}", base_name.lower(), hass=hass
        )
        self._stream = self._config.options.get(
            CONF_STREAM, self._config.data.get(CONF_STREAM, False)
        )

    @property
    def default_language(self) -> str:
        """Return the default language."""
        return "en"

    @property
    def supported_options(self) -> list:
        """Return list of supported options."""
        return ["instructions", "chime", "chime_sound"]

    @property
    def supported_languages(self) -> list:
        """Return list of supported languages."""
        return self._engine.get_supported_langs()

    @property
    def device_info(self) -> dict:
        """Return device info."""
        return {
            "identifiers": {(DOMAIN, self._attr_unique_id)},
            "model": self._config.data.get(CONF_MODEL),
            "manufacturer": self._config.data.get(CONF_ENGINE, "OpenAI"),
        }

    @property
    def name(self) -> str:
        """Return the name of the entity."""
        return self._config.data.get(CONF_MODEL, "").upper()

    @property
    def stream_audio_format(self) -> TtsAudioType:
        """Return the audio format for streaming."""
        return "mp3"

    @property
    def support_stream(self) -> bool:
        """Return true if streaming is supported."""
        return self._stream

    async def async_stream_from_text(
        self, message: str, language: str, options: dict | None = None
    ) -> AsyncGenerator[bytes, None]:
        """Stream TTS audio."""
        current_speed = self._config.options.get(
            CONF_SPEED, self._config.data.get(CONF_SPEED, 1.0)
        )
        effective_voice = self._config.options.get(
            CONF_VOICE, self._config.data.get(CONF_VOICE)
        )
        instructions = options.get(
            CONF_INSTRUCTIONS,
            self._config.options.get(
                CONF_INSTRUCTIONS, self._config.data.get(CONF_INSTRUCTIONS)
            ),
        )

        stream = await self.hass.async_add_executor_job(
            self._engine.get_tts_stream,
            message,
            current_speed,
            instructions,
            effective_voice,
        )
        for chunk in stream:
            yield chunk

    def get_tts_audio(
        self, message: str, language: str, options: dict | None = None
    ) -> tuple[str, bytes] | tuple[None, None]:
        """Get TTS audio for non-streaming."""
        overall_start = time.monotonic()
        _LOGGER.debug(" -------------------------------------------")
        _LOGGER.debug("|  OpenAI TTS (non-streaming)               |")
        _LOGGER.debug("|  https://github.com/sfortis/openai_tts    |")
        _LOGGER.debug(" -------------------------------------------")

        try:
            if len(message) > 4096:
                raise MaxLengthExceeded("Message exceeds maximum allowed length")

            current_speed = self._config.options.get(
                CONF_SPEED, self._config.data.get(CONF_SPEED, 1.0)
            )
            effective_voice = self._config.options.get(
                CONF_VOICE, self._config.data.get(CONF_VOICE)
            )
            instructions = options.get(
                CONF_INSTRUCTIONS,
                self._config.options.get(
                    CONF_INSTRUCTIONS, self._config.data.get(CONF_INSTRUCTIONS)
                ),
            )

            api_start = time.monotonic()
            audio_content = self._engine.get_tts(
                message,
                speed=current_speed,
                voice=effective_voice,
                instructions=instructions,
            )
            api_duration = (time.monotonic() - api_start) * 1000
            _LOGGER.debug("TTS API call completed in %.2f ms", api_duration)

            chime_enabled = options.get(
                CONF_CHIME_ENABLE,
                self._config.options.get(
                    CONF_CHIME_ENABLE,
                    self._config.data.get(CONF_CHIME_ENABLE, False),
                ),
            )
            normalize_audio = self._config.options.get(
                CONF_NORMALIZE_AUDIO,
                self._config.data.get(CONF_NORMALIZE_AUDIO, False),
            )

            if chime_enabled:
                with tempfile.NamedTemporaryFile(
                    suffix=".mp3", delete=False
                ) as tts_file:
                    tts_file.write(audio_content)
                    tts_path = tts_file.name

                chime_file = options.get(
                    CONF_CHIME_SOUND,
                    self._config.options.get(
                        CONF_CHIME_SOUND,
                        self._config.data.get(CONF_CHIME_SOUND, "threetone.mp3"),
                    ),
                )
                if not chime_file.lower().endswith(".mp3"):
                    chime_file = f"{chime_file}.mp3"
                chime_path = os.path.join(os.path.dirname(__file__), "chime", chime_file)

                with tempfile.NamedTemporaryFile(
                    suffix=".mp3", delete=False
                ) as out_file:
                    merged_output_path = out_file.name

                if normalize_audio:
                    cmd = [
                        "ffmpeg", "-y", "-i", chime_path, "-i", tts_path,
                        "-filter_complex", "[1:a]loudnorm=I=-16:TP=-1:LRA=5[tts_norm]; [0:a][tts_norm]concat=n=2:v=0:a=1[out]",
                        "-map", "[out]", "-ac", "1", "-ar", "24000", "-b:a", "128k",
                        "-preset", "superfast", "-threads", "4", merged_output_path,
                    ]
                    subprocess.run(
                        cmd, check=True, stdout=subprocess.PIPE, stderr=subprocess.PIPE
                    )
                else:
                    with tempfile.NamedTemporaryFile(mode="w", delete=False) as list_file:
                        list_file.write(f"file '{chime_path}'\n")
                        list_file.write(f"file '{tts_path}'\n")
                        list_path = list_file.name
                    cmd = [
                        "ffmpeg", "-y", "-f", "concat", "-safe", "0", "-i", list_path,
                        "-ac", "1", "-ar", "24000", "-b:a", "128k",
                        "-preset", "superfast", "-threads", "4", merged_output_path,
                    ]
                    subprocess.run(
                        cmd, check=True, stdout=subprocess.PIPE, stderr=subprocess.PIPE
                    )
                    os.remove(list_path)

                with open(merged_output_path, "rb") as merged_file:
                    final_audio = merged_file.read()

                os.remove(tts_path)
                os.remove(merged_output_path)
                return "mp3", final_audio

            elif normalize_audio:
                with tempfile.NamedTemporaryFile(
                    suffix=".mp3", delete=False
                ) as tts_file:
                    tts_file.write(audio_content)
                    norm_input_path = tts_file.name
                with tempfile.NamedTemporaryFile(
                    suffix=".mp3", delete=False
                ) as out_file:
                    norm_output_path = out_file.name
                cmd = [
                    "ffmpeg", "-y", "-i", norm_input_path, "-ac", "1", "-ar", "24000",
                    "-b:a", "128k", "-preset", "superfast", "-threads", "4",
                    "-af", "loudnorm=I=-16:TP=-1:LRA=5", norm_output_path,
                ]
                subprocess.run(
                    cmd, check=True, stdout=subprocess.PIPE, stderr=subprocess.PIPE
                )
                with open(norm_output_path, "rb") as norm_file:
                    normalized_audio = norm_file.read()
                os.remove(norm_input_path)
                os.remove(norm_output_path)
                return "mp3", normalized_audio
            else:
                return "mp3", audio_content

        except CancelledError:
            _LOGGER.exception("TTS task cancelled")
            return None, None
        except MaxLengthExceeded:
            _LOGGER.exception("Maximum message length exceeded")
        except Exception:
            _LOGGER.exception("Unknown error in get_tts_audio")
        return None, None

    async def async_get_tts_audio(
        self, message: str, language: str, options: dict | None = None
    ) -> tuple[str, bytes] | tuple[None, None]:
        """Get TTS audio."""
        from functools import partial
        import asyncio

        try:
            return await asyncio.shield(
                self.hass.async_add_executor_job(
                    partial(self.get_tts_audio, message, language, options=options)
                )
            )
        except asyncio.CancelledError:
            _LOGGER.exception("async_get_tts_audio cancelled")
            raise