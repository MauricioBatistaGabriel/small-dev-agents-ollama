import sqlite3
from datetime import datetime
from langchain_core.callbacks import BaseCallbackHandler
from langchain_ollama import ChatOllama
from langgraph.checkpoint.sqlite import SqliteSaver

DEFAULT_MODEL = "qwen2.5:3b"
TELEMETRY_DB = "/mnt/dados/historico/telemetria.db"
CHECKPOINT_DB = "/mnt/dados/historico/agentes_estado.db"

PRICES_PER_1M = {
    "budget": {"input": 0.15, "output": 0.60},
    "opus": {"input": 15.00, "output": 75.00},
}


class TokenAuditCallback(BaseCallbackHandler):
    def __init__(self, db_path: str = TELEMETRY_DB):
        self.db_path = db_path
        with sqlite3.connect(self.db_path) as conn:
            conn.execute("""
                CREATE TABLE IF NOT EXISTS token_usage (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    timestamp TEXT,
                    model TEXT,
                    input_tokens INTEGER,
                    output_tokens INTEGER,
                    cost_budget_usd REAL,
                    cost_opus_usd REAL
                )
            """)

    def on_llm_end(self, response, **kwargs):
        for generation in response.generations:
            msg = generation[0].message
            usage = getattr(msg, "usage_metadata", None)
            if usage:
                input_tokens = usage.get("input_tokens", 0)
                output_tokens = usage.get("output_tokens", 0)
                cost_budget = (
                    input_tokens / 1_000_000 * PRICES_PER_1M["budget"]["input"]
                ) + (output_tokens / 1_000_000 * PRICES_PER_1M["budget"]["output"])
                cost_opus = (
                    input_tokens / 1_000_000 * PRICES_PER_1M["opus"]["input"]
                ) + (output_tokens / 1_000_000 * PRICES_PER_1M["opus"]["output"])
                with sqlite3.connect(self.db_path) as conn:
                    conn.execute(
                        """INSERT INTO token_usage
                           (timestamp, model, input_tokens, output_tokens, cost_budget_usd, cost_opus_usd)
                           VALUES (?, ?, ?, ?, ?, ?)""",
                        (
                            datetime.now().isoformat(),
                            msg.response_metadata.get("model", DEFAULT_MODEL),
                            input_tokens,
                            output_tokens,
                            cost_budget,
                            cost_opus,
                        ),
                    )


def get_llm(temperature: float = 0.0) -> ChatOllama:
    return ChatOllama(
        model=DEFAULT_MODEL,
        temperature=temperature,
        num_ctx=4096,
        num_predict=1024,
        base_url="http://127.0.0.1:11434",
        callbacks=[TokenAuditCallback()],
    )


def get_checkpointer() -> SqliteSaver:
    conn = sqlite3.connect(CHECKPOINT_DB, check_same_thread=False)
    return SqliteSaver(conn)
