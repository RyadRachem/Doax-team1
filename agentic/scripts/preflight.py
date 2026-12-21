"""Local preflight and optional warm-up. Never display a key or contact the gateway."""
import argparse
from contextlib import closing
import sqlite3

from app.core.gateway import Gateway, GatewayError, MODEL
from app.limits import LIMITS, demo, disabled, usage
from app.llm import DATABASE, SCHEMA
from app.rag.embeddings import Encoder


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--warm",action="store_true")
    args = parser.parse_args()
    try:
        Gateway()
        configured = True
    except GatewayError:
        configured = False
    DATABASE.parent.mkdir(exist_ok=True,parents=True)
    with closing(sqlite3.connect(DATABASE)) as db:
        db.executescript(SCHEMA)
        spent = usage(db)
    print("Gateway configuration", "present" if configured else "missing or invalid", MODEL)
    print("Local ETIC tokens including reservations",spent,"/",LIMITS.quota)
    print("Budget ceiling",int(LIMITS.quota*LIMITS.budget_share),"demo",demo(),"kill switch",disabled())
    encoder = Encoder()
    print("Local E5 verified")
    if args.warm:
        from app.prompts.loader import load_prompt
        for name in ("answer_writer","why_not","evidence_extraction"):
            load_prompt(name)
        vectors = encoder.embed(["SQL","Power BI","Python"],query=True)
        print("Warm-up query vectors",vectors.shape)
    if spent >= LIMITS.quota*LIMITS.budget_share:
        raise SystemExit("Budget limit reached")


if __name__ == "__main__":
    main()
