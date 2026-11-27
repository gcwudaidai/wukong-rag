"""增量索引 Worker：消费 Redis Queue 的文档索引任务。

Windows 下 RQ 的 fork Worker 不可用，这里使用 SimpleWorker（单进程循环）。
启动：
    python -m app.workers.index_worker
"""

from __future__ import annotations

import logging

from app.core.config import settings
from app.service.index_queue import _connection, get_queue

logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s %(message)s")
logger = logging.getLogger(__name__)


def main() -> None:
    from rq import SimpleWorker
    from rq.timeouts import BaseDeathPenalty

    class NoSignalDeathPenalty(BaseDeathPenalty):
        """Windows 没有 SIGALRM；这里禁用 RQ 的信号超时，由任务自身/上游超时控制。"""

        def setup_death_penalty(self) -> None:
            return None

        def cancel_death_penalty(self) -> None:
            return None

    class NoSignalWorker(SimpleWorker):
        death_penalty_class = NoSignalDeathPenalty

    queue = get_queue()
    logger.info(
        "index worker started queue=%s url=%s",
        settings.index_queue_name,
        settings.redis_url.split("@")[-1],
    )
    worker = NoSignalWorker([queue], connection=_connection())
    worker.work(with_scheduler=False)


if __name__ == "__main__":
    main()
