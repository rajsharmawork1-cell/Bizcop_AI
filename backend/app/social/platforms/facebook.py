from app.social.platforms.base import BasePlatformInspector


class FacebookInspector(BasePlatformInspector):
    """Independent Facebook public page inspector (respects login walls/robots)."""

    platform = "facebook"
    source_name = "Facebook Public Metadata"
