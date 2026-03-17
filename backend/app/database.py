from motor.motor_asyncio import AsyncIOMotorClient
from .config import settings
from typing import Optional
import logging

# Configure logging
logging.basicConfig(level=logging.INFO)
logger = logging.getLogger(__name__)

class Database:
    client: Optional[AsyncIOMotorClient] = None
    db = None
    
    @classmethod
    async def connect_to_mongo(cls):
        try:
            # Use a short timeout for the initial connection attempt
            cls.client = AsyncIOMotorClient(
                settings.MONGODB_URI,
                serverSelectionTimeoutMS=5000
            )
            
            # Simple ping to verify connection BEFORE assigning db
            await cls.client.admin.command('ping')
            
            # Only assign db after successful ping
            cls.db = cls.client[settings.DATABASE_NAME]
            
            logger.info("MongoDB connected successfully")
            print("MongoDB connected")
            await cls._ensure_indexes()
        except Exception as e:
            logger.error(f"MongoDB connection failed: {e}")
            cls.client = None
            cls.db = None
            # DO NOT raise exception here to allow the app to boot in a 
            # partially available state (e.g. for health checks)
            print("MongoDB connection failed")
    
    @classmethod
    async def close_mongo_connection(cls):
        if cls.client is not None:
            cls.client.close()
            logger.info("Closed MongoDB connection")
    
    @classmethod
    async def _ensure_indexes(cls):
        if cls.db is None:
            logger.warning("Skipping index creation: Database connection not established")
            return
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

    @classmethod
    async def get_db(cls):
        if cls.db is None:
            try:
                cls.client = AsyncIOMotorClient(
                    settings.MONGODB_URI,
                    serverSelectionTimeoutMS=5000
                )
                await cls.client.admin.command('ping')
                cls.db = cls.client[settings.DATABASE_NAME]
                logger.info("MongoDB reconnected")
                # Attempt to ensure indexes on recovery
                await cls._ensure_indexes()
            except Exception as e:
                logger.error(f"DB reconnect failed: {e}")
                return None
        return cls.db

db = Database()

async def get_db():
    return await Database.get_db()
