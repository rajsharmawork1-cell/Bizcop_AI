from app.social.platforms.base import BasePlatformInspector


class InstagramInspector(BasePlatformInspector):
    """Independent Instagram public profile inspector (respects login walls/robots)."""

    platform = "instagram"
    source_name = "Instagram Public Metadata"
