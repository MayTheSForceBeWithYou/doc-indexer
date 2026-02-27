"""URL normalization utilities."""
import re
from urllib.parse import urljoin, urlparse

# Relative link pattern in Markdown: [text](/path) or [text](../path)
_REL_LINK_RE = re.compile(r'\[([^\]]*)\]\((/[^)]+)\)')

MSLEARN_BASE = "https://learn.microsoft.com"


def fix_relative_links(content: str, base_url: str | None) -> str:
    """Convert Markdown relative links to absolute using *base_url* as context.

    Only handles root-relative paths starting with '/'.
    """
    if not base_url:
        return content

    def _replace(m: re.Match) -> str:
        text = m.group(1)
        path = m.group(2)
        abs_url = urljoin(MSLEARN_BASE, path)
        return f"[{text}]({abs_url})"

    return _REL_LINK_RE.sub(_replace, content)


def strip_view_param(url: str) -> str:
    """Remove ?view=... query parameter for a cleaner canonical URL."""
    return re.sub(r'\?view=[^&]+&?', '?', url).rstrip('?').rstrip('&')


def slugify(text: str, max_len: int = 60) -> str:
    """Convert text to a filesystem-safe slug."""
    text = text.lower()
    text = re.sub(r'[^\w\s-]', '', text)
    text = re.sub(r'[\s_]+', '-', text)
    text = re.sub(r'-+', '-', text).strip('-')
    return text[:max_len]
