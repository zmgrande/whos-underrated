"""
apicalls.py — one function per external endpoint.

Every function does the same four things:

    1. build the URL from a base URL in settings.py
    2. send the request (with headers / params / a polite delay)
    3. response.raise_for_status() — fail here, not three steps later
    4. return the parsed response (JSON, or HTML text for scraping)

No loops, no DataFrames, no caching: those belong to pipeline.py.
"""

import requests  # noqa: F401  (used once the functions below are written)

from .settings import (  # noqa: F401
    ARCTIC_BASE_URL,
    ARCTIC_DELAY_SECONDS,
    BBREF_ADVANCED_URL,
    BBREF_DELAY_SECONDS,
    LLM_MODEL,
    LLM_REASONING_EFFORT,
    PORTAL_BASE_URL,
    USER_AGENT,
    get_api_key,
)

# --- Arctic Shift (Reddit archive) -------------------------------------------------


def search_posts(subreddit: str, title: str, after: str, before: str) -> dict:
    """GET /api/posts/search — posts in a subreddit whose title matches, in a
    UTC date window. Verify parameter names against the Arctic Shift docs."""
    raise NotImplementedError


def comment_tree(post_id: str) -> dict:
    """GET /api/comments/tree?link_id=<post_id> — every comment in one thread."""
    raise NotImplementedError


# --- Basketball-Reference ----------------------------------------------------------


def bbref_advanced_html(year: int) -> str:
    """The season Advanced page as HTML text, for pandas.read_html."""
    raise NotImplementedError


# --- Course portal (evaluation baseline) -------------------------------------------


def azure_sentiment(text: str) -> dict:
    """POST /api/azure/sentiment with form data; X-API-KEY header."""
    raise NotImplementedError


def ask_llm(messages: list) -> str:
    """POST /api/azure/foundry/chat/completions; returns the reply text."""
    raise NotImplementedError
