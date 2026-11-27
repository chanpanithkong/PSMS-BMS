"""Maintain daily maturity snapshots without changing contract or custody status."""
import logging
from datetime import datetime
from time import sleep
from zoneinfo import ZoneInfo

from sqlalchemy import select
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.exc import SQLAlchemyError

from database import Session
from maturity import maturity_condition
from models import Contract, LifecyclePolicy, MaturityEvaluation

logger = logging.getLogger("psms.worker")


def evaluate(day):
    with Session.begin() as session:
        records = session.execute(select(Contract.id, Contract.maturity_date, LifecyclePolicy.grace_days)
            .outerjoin(LifecyclePolicy, (LifecyclePolicy.product_id == Contract.product_id) & (LifecyclePolicy.status == "ACTIVE"))
            .where(Contract.status == "ACTIVE"))
        for ident, maturity, grace in records:
            condition = maturity_condition(day, maturity, grace or 0)
            statement = insert(MaturityEvaluation).values(contract_id=ident, business_date=day, maturity_date=maturity, condition=condition)
            session.execute(statement.on_conflict_do_update(index_elements=["contract_id","business_date"],
                set_={"condition":condition,"maturity_date":maturity}))


if __name__ == "__main__":
    logging.basicConfig(level=logging.INFO)
    while True:
        try:
            evaluate(datetime.now(ZoneInfo("Asia/Phnom_Penh")).date())
        except SQLAlchemyError:
            logger.exception("Maturity evaluation failed")
        sleep(300)
