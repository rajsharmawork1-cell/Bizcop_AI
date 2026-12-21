from app.social.platforms.base import BasePlatformInspector


class LinkedInInspector(BasePlatformInspector):
    """Independent LinkedIn public company profile inspector (respects authwall)."""

    platform = "linkedin"
    source_name = "LinkedIn Public Metadata"
