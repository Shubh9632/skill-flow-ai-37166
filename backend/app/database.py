from motor.motor_asyncio import AsyncIOMotorClient
from .config import settings
from typing import Optional
import logging

# Configure logging
logging.basicConfig(level=logging.INFO)
logger = logging.getLogger(__name__)

class Database:
    client: AsyncIOMotorClient = None
    db = None
    
    @classmethod
    async def connect_to_mongo(cls):
        try:
            cls.client = AsyncIOMotorClient(settings.MONGODB_URI)
            cls.db = cls.client[settings.DATABASE_NAME]
            logger.info("Connected to MongoDB")
            await cls._ensure_indexes()
        except Exception as e:
            logger.error(f"Failed to connect to MongoDB: {e}")
            raise
    
    @classmethod
    async def close_mongo_connection(cls):
        if cls.client:
            cls.client.close()
            logger.info("Closed MongoDB connection")
    
    @classmethod
    async def _ensure_indexes(cls):
        try:
            await cls.db.jobs.create_index([("url", 1)], unique=True)
            await cls.db.jobs.create_index([("posted_at", -1)])
            await cls.db.jobs.create_index([("tags", 1)])
            
            # User indexes
            await cls.db.users.create_index([("email", 1)], unique=True)
            await cls.db.users.create_index([("updated_at", -1)])
            
            logger.info("Ensured MongoDB indexes")
        except Exception as e:
            logger.error(f"Failed to ensure indexes: {e}")
            raise

db = Database()
