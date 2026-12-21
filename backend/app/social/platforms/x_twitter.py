from app.social.platforms.base import BasePlatformInspector


class XTwitterInspector(BasePlatformInspector):
    """Independent X (Twitter) public profile inspector."""

    platform = "x"
    source_name = "X Public Metadata"
