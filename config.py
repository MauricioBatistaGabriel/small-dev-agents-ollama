import sqlite3
from datetime import datetime
from langchain_core.callbacks import BaseCallbackHandler
from langchain_ollama import ChatOllama
from langgraph.checkpoint.sqlite import SqliteSaver

MODELO_PADRAO = "qwen2.5:3b"
DB_TELEMETRIA = "/mnt/dados/historico/telemetria.db"
DB_CHECKPOINT = "/mnt/dados/historico/agentes_estado.db"

PRECOS_1M = {
    "economico": {"input": 0.15, "output": 0.60},
    "opus": {"input": 15.00, "output": 75.00},
}

class AuditoriaTokensCallback(BaseCallbackHandler):
    def __init__(self, db_path: str = DB_TELEMETRIA):
        self.db_path = db_path
        with sqlite3.connect(self.db_path) as conn:
            conn.execute("""
                CREATE TABLE IF NOT EXISTS consumo_tokens (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    data_hora TEXT,
                    modelo TEXT,
                    input_tokens INTEGER,
                    output_tokens INTEGER,
                    custo_economico_usd REAL,
                    custo_opus_usd REAL
                )
            """)

    def on_llm_end(self, response, **kwargs):
        for geracao in response.generations:
            msg = geracao[0].message
            uso = getattr(msg, "usage_metadata", None)
            if uso:
                inp = uso.get("input_tokens", 0)
                out = uso.get("output_tokens", 0)
                custo_eco = (inp / 1_000_000 * PRECOS_1M["economico"]["input"]) + (
                    out / 1_000_000 * PRECOS_1M["economico"]["output"]
                )
                custo_opus = (inp / 1_000_000 * PRECOS_1M["opus"]["input"]) + (
                    out / 1_000_000 * PRECOS_1M["opus"]["output"]
                )
                with sqlite3.connect(self.db_path) as conn:
                    conn.execute(
                        """INSERT INTO consumo_tokens
                           (data_hora, modelo, input_tokens, output_tokens, custo_economico_usd, custo_opus_usd)
                           VALUES (?, ?, ?, ?, ?, ?)""",
                        (
                            datetime.now().isoformat(),
                            msg.response_metadata.get("model", MODELO_PADRAO),
                            inp,
                            out,
                            custo_eco,
                            custo_opus,
                        ),
                    )

def get_llm(temperature: float = 0.0) -> ChatOllama:
    return ChatOllama(
        model=MODELO_PADRAO,
        temperature=temperature,
        num_ctx=4096,
        num_predict=1024,
        base_url="http://127.0.0.1:11434",
        callbacks=[AuditoriaTokensCallback()],
    )

def get_checkpointer() -> SqliteSaver:
    conn = sqlite3.connect(DB_CHECKPOINT, check_same_thread=False)
    return SqliteSaver(conn)
