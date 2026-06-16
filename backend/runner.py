"""
Boot step 3 — orchestrates metrics computation and AI explanation generation.
M3 (metrics) and M5 (AI) are not yet implemented; this stub exits cleanly.
"""
import logging

from app.core.logging import setup_logging
from app.metrics.calculator import run_all as run_metrics
from app.ai.workflow import run_all as run_ai

setup_logging()
logger = logging.getLogger(__name__)


def main() -> None:
    logger.info("runner.py: computing metrics")
    run_metrics()
    logger.info("runner.py: generating AI explanations")
    run_ai()
    logger.info("runner.py: done")


if __name__ == "__main__":
    main()
