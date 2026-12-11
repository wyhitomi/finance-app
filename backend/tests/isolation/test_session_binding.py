"""The actor bound with SET LOCAL semantics must not leak across pooled connections."""

import uuid

from sqlalchemy import text
from sqlalchemy.ext.asyncio import create_async_engine

from app.db.session import ANONYMOUS, Actor, actor_session, make_sessionmaker
from tests.conftest import TestDatabase
from tests.isolation.conftest import World


async def test_actor_does_not_leak_to_next_transaction(test_db: TestDatabase, world: World) -> None:
    engine = create_async_engine(test_db.sqlalchemy(test_db.api_url), pool_size=1, max_overflow=0)
    sessions = make_sessionmaker(engine)
    ids = list(world.entities.values())
    query = text("SELECT count(*) FROM entities WHERE id = ANY(:ids)")
    try:
        async with actor_session(sessions, Actor(user_id=world.users["alice"])) as s:
            assert (await s.execute(query, {"ids": ids})).scalar_one() == 3
        # Same single pooled connection, no actor: nothing visible.
        async with actor_session(sessions, ANONYMOUS) as s:
            assert (await s.execute(query, {"ids": ids})).scalar_one() == 0
            setting = await s.execute(text("SELECT current_setting('app.user_id', true)"))
            assert setting.scalar_one() in ("", None)
        async with actor_session(sessions, Actor(user_id=uuid.uuid4())) as s:
            assert (await s.execute(query, {"ids": ids})).scalar_one() == 0
    finally:
        await engine.dispose()
