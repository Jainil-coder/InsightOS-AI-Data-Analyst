import json
import os
import time
from pathlib import Path

from google import genai
from google.genai import types, errors


# --------------------------------------------------
# CONFIGURATION
# --------------------------------------------------

BASE_DIR = Path(__file__).resolve().parent.parent
CONFIG_PATH = BASE_DIR / "config.json"

# Preserve existing model configuration.
MODEL = os.getenv("GEMINI_MODEL", "gemini-3.8-flash")

# Three retries after the initial request.
RETRY_DELAYS = (2, 4, 8)

# Temporary API failures that are safe to retry.
RETRYABLE_STATUS_CODES = {
    408,
    429,
    500,
    502,
    503,
    504
}


# --------------------------------------------------
# API KEY MANAGEMENT
# --------------------------------------------------

def _get_streamlit_secret():
    """
    Read the API key from Streamlit Secrets.
    Returns None when Streamlit Secrets are unavailable.
    """
    try:
        import streamlit as st

        return st.secrets.get("GEMINI_API_KEY")

    except Exception:
        return None


def _get_api_key():
    """
    Resolve the Gemini API key in this order:

    1. Streamlit Secrets
    2. Environment variable
    3. Local config.json

    Supports GEMINI_API_KEY and legacy API_KEY.
    """

    # 1. Streamlit Secrets
    api_key = _get_streamlit_secret()

    if api_key:
        api_key = str(api_key).strip()

        if api_key:
            return api_key

    # 2. Environment variable
    api_key = os.getenv("GEMINI_API_KEY")

    if api_key:
        api_key = api_key.strip()

        if api_key:
            return api_key

    # 3. Local config.json
    if CONFIG_PATH.exists():

        try:
            with open(
                CONFIG_PATH,
                "r",
                encoding="utf-8"
            ) as file:

                config = json.load(file)

        except json.JSONDecodeError as exc:

            raise ValueError(
                "config.json contains invalid JSON."
            ) from exc

        api_key = (
            config.get("GEMINI_API_KEY")
            or config.get("API_KEY")
        )

        if api_key:

            api_key = str(api_key).strip()

            if api_key:
                return api_key

    raise ValueError(
        "Gemini API key not found. Configure GEMINI_API_KEY "
        "in Streamlit Secrets, an environment variable, "
        "or config.json."
    )


# --------------------------------------------------
# LAZY GEMINI CLIENT INITIALIZATION
# --------------------------------------------------

_gemini_client = None


def get_gemini_client():
    """
    Initialize Gemini only when the application needs it.
    """

    global _gemini_client

    if _gemini_client is None:

        api_key = _get_api_key()

        _gemini_client = genai.Client(
            api_key=api_key
        )

    return _gemini_client


# --------------------------------------------------
# API ERROR HANDLING
# --------------------------------------------------

def _get_status_code(exc):
    """
    Extract the HTTP status code from a Gemini API error.
    """

    status_code = getattr(exc, "code", None)

    try:
        return int(status_code)

    except (TypeError, ValueError):
        return None


def _format_api_error(exc):
    """
    Convert Gemini API errors into understandable messages.
    """

    status_code = _get_status_code(exc)

    if status_code == 503:

        return RuntimeError(
            "Gemini is temporarily experiencing high demand. "
            "InsightOS attempted automatic retries, but the "
            "service is still unavailable. Please try again shortly."
        )

    if status_code == 429:

        return RuntimeError(
            "The Gemini API request limit or available quota "
            "has been reached. InsightOS attempted automatic "
            "retries. Please check your API quota and try again later."
        )

    if status_code in (401, 403):

        return RuntimeError(
            "Gemini authentication failed. "
            "Please verify your API key and permissions."
        )

    if status_code == 400:

        return RuntimeError(
            "Gemini rejected the request because it was invalid. "
            "Please check the prompt, model, and request configuration."
        )

    if status_code is not None:

        return RuntimeError(
            f"Gemini API error ({status_code}): {exc}"
        )

    return RuntimeError(
        f"Gemini API request failed: {exc}"
    )


# --------------------------------------------------
# CENTRALIZED REQUEST RETRY ENGINE
# --------------------------------------------------

def _generate_content_with_retry(generate_function, **kwargs):
    """
    Execute a Gemini request with automatic retries.

    Retry schedule:
        Initial request
        Retry 1: 2 seconds
        Retry 2: 4 seconds
        Retry 3: 8 seconds

    Both the analysis planner and insight generator
    use this shared request handler.
    """

    total_attempts = len(RETRY_DELAYS) + 1

    for attempt in range(total_attempts):

        try:

            return generate_function(**kwargs)

        except errors.APIError as exc:

            status_code = _get_status_code(exc)

            is_retryable = (
                status_code in RETRYABLE_STATUS_CODES
            )

            retries_remaining = (
                attempt < len(RETRY_DELAYS)
            )

            if is_retryable and retries_remaining:

                delay = RETRY_DELAYS[attempt]

                print(
                    f"Gemini temporary API error "
                    f"({status_code}). "
                    f"Retrying in {delay} seconds. "
                    f"Attempt {attempt + 1}/{total_attempts}."
                )

                time.sleep(delay)

                continue

            # Permanent failure or all retries exhausted.
            raise _format_api_error(exc) from exc

    raise RuntimeError(
        "Gemini request failed after all retry attempts."
    )


# --------------------------------------------------
# RETRY-COMPATIBLE MODELS WRAPPER
# --------------------------------------------------

class _RetryingModels:
    """
    Wrap the Gemini models interface so direct calls
    to client.models.generate_content() also use retries.
    """

    def __init__(self, models):
        self._models = models

    def generate_content(self, **kwargs):

        return _generate_content_with_retry(
            self._models.generate_content,
            **kwargs
        )

    def __getattr__(self, name):

        return getattr(self._models, name)


class _LazyClient:
    """
    Compatibility wrapper.

    Existing usage remains supported:

        from utils.gemini_client import client, MODEL

        client.models.generate_content(...)
    """

    @property
    def models(self):

        gemini = get_gemini_client()

        return _RetryingModels(
            gemini.models
        )


# Existing imports continue to work.
client = _LazyClient()


# --------------------------------------------------
# GEMINI RESPONSE GENERATION
# --------------------------------------------------

def generate_response(prompt, system_instruction=None):
    """
    Generate a Gemini response with automatic retries.

    Supports optional system instructions.
    """

    if not prompt or not str(prompt).strip():

        raise ValueError(
            "The prompt cannot be empty."
        )

    gemini = get_gemini_client()

    generation_config = None

    if system_instruction:

        generation_config = types.GenerateContentConfig(
            system_instruction=system_instruction
        )

    response = _generate_content_with_retry(
        gemini.models.generate_content,
        model=MODEL,
        contents=prompt,
        config=generation_config
    )

    if not response or not response.text:

        raise RuntimeError(
            "Gemini returned an empty response. "
            "Please try again."
        )

    return response.text.strip()
