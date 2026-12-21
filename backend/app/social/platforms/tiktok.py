from app.social.platforms.base import BasePlatformInspector


class TikTokInspector(BasePlatformInspector):
    """Independent TikTok public profile inspector."""

    platform = "tiktok"
    source_name = "TikTok Public Metadata"
