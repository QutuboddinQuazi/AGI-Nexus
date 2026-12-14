"""Central logging setup. Never log credentials or API keys."""
import logging

def configure_logging(level="INFO"):
    numeric_level = getattr(logging, str(level).upper(), logging.INFO)
    logging.basicConfig(
        level=numeric_level,
        format="%(asctime)s %(levelname)s %(name)s: %(message)s",
    )
    return logging.getLogger("agi_nexus")
