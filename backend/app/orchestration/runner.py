"""Run graphs as background tasks in this process, and pick them up again after a restart."""

import asyncio
import logging
import uuid

from langgraph.types import Command
from sqlalchemy import select

from app.db.models import Run, RunDocument

log = logging.getLogger("procuremind.run")
WAITING = ("needs_review", "awaiting_approval")


class Runner:
    def __init__(self, graph, sessions):
        self.graph = graph
        self.sessions = sessions
        self.tasks: dict[str, asyncio.Task] = {}

    def start(self, run_id) -> None:
        self._schedule(str(run_id))

    # Starting and resuming are the same thing: continue from the checkpoint, whatever it is.
    resume = start

    def _schedule(self, run_id: str) -> None:
        previous = self.tasks.get(run_id)

        async def chained():
            if previous:
                await asyncio.wait([previous])
            await self._drive(run_id)

        self.tasks[run_id] = asyncio.create_task(chained())

    async def _drive(self, run_id: str) -> None:
        config = {"configurable": {"thread_id": run_id}}
        try:
            while True:
                snapshot = await self.graph.aget_state(config)
                if not snapshot.values:
                    step = await self._initial_state(run_id)
                elif snapshot.interrupts:
                    async with self.sessions() as session:
                        run = await session.get(Run, uuid.UUID(run_id))
                    if run.status in WAITING:
                        return
                    step = Command(resume=True)
                # `next` leaves out tasks whose results are saved but not yet checkpointed.
                elif not snapshot.next and not snapshot.tasks:
                    return
                else:
                    step = None
                await self.graph.ainvoke(step, config)
        except Exception as error:
            log.exception("run failed", extra={"run_id": run_id})
            async with self.sessions() as session:
                run = await session.get(Run, uuid.UUID(run_id))
                # A run that is waiting for a person, or already decided, keeps that status.
                if run.status == "processing":
                    run.status, run.error = "failed", f"{type(error).__name__}: {error}"[:500]
                    await session.commit()

    async def _initial_state(self, run_id: str) -> dict:
        async with self.sessions() as session:
            run = await session.get(Run, uuid.UUID(run_id))
            documents = await session.scalars(
                select(RunDocument.document_id).where(RunDocument.run_id == run.id)
            )
            return {
                "run_id": run_id, "request_id": str(run.request_id),
                "document_ids": [str(d) for d in documents], "extractions": {},
                "review_resolved": False, "ranking_id": None, "recommendation_id": None,
                "approval_id": None,
            }

    async def recover(self) -> None:
        async with self.sessions() as session:
            stuck = await session.scalars(select(Run.id).where(Run.status == "processing"))
            for run_id in stuck:
                self.start(run_id)

    async def wait(self, run_id) -> None:
        task = self.tasks.get(str(run_id))
        if task:
            await asyncio.wait_for(asyncio.shield(task), 30)

    async def shutdown(self) -> None:
        for task in self.tasks.values():
            task.cancel()
        await asyncio.gather(*self.tasks.values(), return_exceptions=True)
        self.tasks.clear()
