import subprocess
from typing import Annotated, TypedDict
from langchain_core.messages import HumanMessage, SystemMessage
from langgraph.graph.message import add_messages

from config import get_llm
from src.tools.workspace_tools import (
    _resolver_caminho_seguro,
    clonar_repositorio,
    escrever_arquivo_projeto,
    executar_comando_workspace,
    ler_arquivo_projeto,
    listar_arquivos_projeto,
)

TOOLS_EXECUTOR = [
    clonar_repositorio,
    listar_arquivos_projeto,
    ler_arquivo_projeto,
    escrever_arquivo_projeto,
    executar_comando_workspace,
]

class DevState(TypedDict):
    objetivo: str
    pasta_projeto: str
    comando_validacao: str
    plano: str
    messages: Annotated[list, add_messages]
    ultimo_erro: str
    tentativas: int
    aprovado: bool

def arquiteto_node(state: DevState) -> dict:
    llm = get_llm(temperature=0.0)
    arquivos_atuais = listar_arquivos_projeto.invoke({"caminho_relativo": state["pasta_projeto"]})

    prompt = [
        SystemMessage(
            content=(
                "Você é um Arquiteto de Software sênior. "
                "Crie um plano numerado ultra-curto (máximo 4 linhas) listando apenas os arquivos a criar/editar e comandos não-interativos. "
                "NUNCA sugira editores interativos como nano, vim ou touch — os arquivos serão criados diretamente pela ferramenta escrever_arquivo_projeto."
            )
        ),
        HumanMessage(
            content=(
                f"Pasta do projeto: {state['pasta_projeto']}\n"
                f"Arquivos atuais:\n{arquivos_atuais}\n\n"
                f"Objetivo: {state['objetivo']}"
            )
        ),
    ]
    resposta = llm.invoke(prompt)
    print(f"\n[ARQUITETO] Plano gerado:\n{resposta.content}\n", flush=True)
    return {
        "plano": resposta.content,
        "tentativas": 0,
        "aprovado": False,
        "ultimo_erro": "",
    }

def executor_node(state: DevState) -> dict:
    print("[EXECUTOR] Pensando...", flush=True)
    llm = get_llm(temperature=0.0).bind_tools(TOOLS_EXECUTOR)

    sistema = SystemMessage(
        content=(
            "Você é um Engenheiro de Software executor. "
            "Use SEMPRE a ferramenta 'escrever_arquivo_projeto' para criar ou editar arquivos (NUNCA use nano, vim ou touch). "
            "Os caminhos relativos devem incluir a pasta do projeto (ex: 'demo-soma/app.py'). "
            "Quando terminar todas as ações necessárias, responda apenas 'CONCLUIDO' com um resumo curto."
        )
    )

    mensagens = list(state.get("messages", []))
    if not mensagens:
        mensagens.append(
            HumanMessage(
                content=(
                    f"Pasta do projeto: {state['pasta_projeto']}\n"
                    f"Objetivo: {state['objetivo']}\n\n"
                    f"Siga este plano:\n{state['plano']}"
                )
            )
        )
    elif state.get("ultimo_erro"):
        mensagens.append(
            HumanMessage(
                content=f"A validação falhou com o erro abaixo. Corrija o problema:\n{state['ultimo_erro']}"
            )
        )

    resposta = llm.invoke([sistema] + mensagens)
    if getattr(resposta, "tool_calls", None):
        nomes = [tc["name"] for tc in resposta.tool_calls]
        print(f"[EXECUTOR] Chamando ferramentas: {nomes}", flush=True)
    else:
        print(f"[EXECUTOR] Resposta: {resposta.content}", flush=True)

    return {"messages": [resposta], "ultimo_erro": ""}

def validador_node(state: DevState) -> dict:
    cmd = state.get("comando_validacao", "").strip()
    tentativas = state.get("tentativas", 0) + 1

    if not cmd:
        print("\n[VALIDADOR] Sem comando de validação definido. Aprovado.", flush=True)
        return {"aprovado": True, "tentativas": tentativas}

    cwd = _resolver_caminho_seguro(state["pasta_projeto"])
    if not cwd.exists():
        erro = f"Pasta do projeto '{state['pasta_projeto']}' não foi criada."
        print(f"\n[VALIDADOR] Falha ({tentativas}): {erro}", flush=True)
        return {"aprovado": False, "ultimo_erro": erro, "tentativas": tentativas}

    res = subprocess.run(cmd, shell=True, cwd=str(cwd), capture_output=True, text=True, timeout=120)
    if res.returncode == 0:
        print(f"\n[VALIDADOR] Sucesso (exit 0) na tentativa {tentativas}!", flush=True)
        return {"aprovado": True, "ultimo_erro": "", "tentativas": tentativas}

    erro = f"Exit code {res.returncode}:\n{(res.stdout + res.stderr)[-1500:]}"
    print(f"\n[VALIDADOR] Falha na tentativa {tentativas}:\n{erro}", flush=True)
    return {"aprovado": False, "ultimo_erro": erro, "tentativas": tentativas}
