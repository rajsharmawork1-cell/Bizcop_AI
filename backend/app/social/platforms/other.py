from app.social.platforms.base import BasePlatformInspector


class OtherSocialInspector(BasePlatformInspector):
    """Fallback inspector for other publicly accessible social profiles."""

    platform = "other"
    source_name = "Public Social Profile"
