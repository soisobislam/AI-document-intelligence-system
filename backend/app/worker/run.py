"""Worker entry point: `python -m app.worker.run`."""

import logging

from rq import SimpleWorker

from app.config import get_settings
from app.db import init_db
from app.search.embeddings import get_embedder
from app.worker.queue import get_queue


def main() -> None:
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s: %(message)s")
    init_db()
    get_embedder(get_settings())  # load the embedding model once, before taking jobs
    queue = get_queue()
    # SimpleWorker keeps the warm model in this process (no fork per job).
    SimpleWorker([queue], connection=queue.connection).work(with_scheduler=True)


if __name__ == "__main__":
    main()
