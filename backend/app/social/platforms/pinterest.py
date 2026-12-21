from app.social.platforms.base import BasePlatformInspector


class PinterestInspector(BasePlatformInspector):
    """Independent Pinterest public profile inspector."""

    platform = "pinterest"
    source_name = "Pinterest Public Metadata"
