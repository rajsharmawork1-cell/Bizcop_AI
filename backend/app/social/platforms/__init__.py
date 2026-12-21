from app.social.platforms.base import BasePlatformInspector
from app.social.platforms.facebook import FacebookInspector
from app.social.platforms.instagram import InstagramInspector
from app.social.platforms.linkedin import LinkedInInspector
from app.social.platforms.other import OtherSocialInspector
from app.social.platforms.pinterest import PinterestInspector
from app.social.platforms.tiktok import TikTokInspector
from app.social.platforms.x_twitter import XTwitterInspector
from app.social.platforms.youtube import YouTubeInspector

PLATFORM_INSPECTORS: dict[str, BasePlatformInspector] = {
    "instagram": InstagramInspector(),
    "facebook": FacebookInspector(),
    "linkedin": LinkedInInspector(),
    "youtube": YouTubeInspector(),
    "tiktok": TikTokInspector(),
    "x": XTwitterInspector(),
    "pinterest": PinterestInspector(),
    "other": OtherSocialInspector(),
}


def get_platform_inspector(platform: str) -> BasePlatformInspector:
    return PLATFORM_INSPECTORS.get(platform.lower(), PLATFORM_INSPECTORS["other"])
