from langgraph.checkpoint.postgres.aio import AsyncPostgresSaver
from psycopg_pool import AsyncConnectionPool
from shared.config import settings
from shared.logger import get_logger

logger = get_logger(__name__)

class DatabaseManager:
    def __init__(self):
        self.db_url = settings.POSTGRES_DB_URI.replace("postgresql+psycopg://", "postgresql://")
        self.pool: AsyncConnectionPool | None = None

    async def initialize(self) -> None:
        logger.info("[DB] 전역 PostgresSql 풀 초기화 시작")
        self.pool = AsyncConnectionPool(
            conninfo=self.db_url,
            max_size=20,
            open=False,
            kwargs={"autocommit": True, "prepare_threshold": 0},
        )
        await self.pool.open()

        async with self.pool.connection() as conn:
            saver = AsyncPostgresSaver(conn)
            await saver.setup()
        logger.info("[DB] PostgresSaver 테이블 마이그레이션 완료")

    async def close(self) -> None:
        if self.pool:
            await self.pool.close()
            logger.info("[DB] 전역 PostgresSQL 풀 종료 완료")

    def get_checkpointer(self, conn) -> AsyncPostgresSaver:
        return AsyncPostgresSaver(conn)

db_manager = DatabaseManager()
