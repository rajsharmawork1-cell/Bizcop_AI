from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from app.models.auth import PlatformSecuritySetting


async def disable_captcha_for_test(engine) -> None:
    session_factory = async_sessionmaker(
        engine,
        class_=AsyncSession,
        expire_on_commit=False,
    )
    async with session_factory() as session:
        session.add(PlatformSecuritySetting(require_login_captcha=False))
        await session.commit()
