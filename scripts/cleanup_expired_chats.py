import logging

from api.database import cleanup_expired_chat_messages


logging.basicConfig(level=logging.INFO, format="%(levelname)s %(message)s")
logger = logging.getLogger(__name__)


def main():
    deleted = cleanup_expired_chat_messages()
    logger.info("Removed %s chat-history messages older than 24 hours", deleted)


if __name__ == "__main__":
    main()
