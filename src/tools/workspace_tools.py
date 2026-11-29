import os
import subprocess
from pathlib import Path
from langchain_core.tools import tool

WORKSPACE_ROOT = Path("/mnt/dados/workspace").resolve()

def _resolver_caminho_seguro(caminho_relativo: str) -> Path:
    """Garante que o agente opere estritamente dentro de /mnt/dados/workspace."""
    alvo = (WORKSPACE_ROOT / caminho_relativo).resolve()
    if WORKSPACE_ROOT not in alvo.parents and alvo != WORKSPACE_ROOT:
        raise PermissionError(f"Acesso negado fora do workspace: {alvo}")
    return alvo

@tool
def clonar_repositorio(url_git: str, nome_pasta: str) -> str:
    """Clona um repositório Git para dentro de /mnt/dados/workspace/<nome_pasta>."""
    destino = _resolver_caminho_seguro(nome_pasta)
    if destino.exists():
        return f"Erro: A pasta '{nome_pasta}' já existe no workspace."
    res = subprocess.run(
        ["git", "clone", url_git, str(destino)],
        capture_output=True,
        text=True,
        timeout=120,
    )
    if res.returncode != 0:
        return f"Falha ao clonar: {res.stderr.strip()}"
    return f"Repositório clonado com sucesso em {destino}."

@tool
def listar_arquivos_projeto(caminho_relativo: str = "") -> str:
    """Lista arquivos e subpastas dentro de um projeto no workspace (até 2 níveis)."""
    alvo = _resolver_caminho_seguro(caminho_relativo)
    if not alvo.exists():
        return f"Caminho não encontrado: {caminho_relativo}"
    itens = []
    for root, dirs, files in os.walk(alvo):
        dirs[:] = [d for d in dirs if d not in {".git", ".venv", "node_modules", "__pycache__", "bin", "obj"}]
        nivel = Path(root).relative_to(alvo).parts
        if len(nivel) > 2:
            continue
        rel = Path(root).relative_to(WORKSPACE_ROOT)
        for f in files:
            itens.append(str(rel / f))
    return "\n".join(itens[:80]) if itens else "Pasta vazia."

@tool
def ler_arquivo_projeto(caminho_relativo: str) -> str:
    """Lê o conteúdo de um arquivo de texto/código dentro de /mnt/dados/workspace."""
    alvo = _resolver_caminho_seguro(caminho_relativo)
    if not alvo.is_file():
        return f"Arquivo não encontrado: {caminho_relativo}"
    conteudo = alvo.read_text(encoding="utf-8", errors="replace")
    return conteudo[:6000]

@tool
def escrever_arquivo_projeto(caminho_relativo: str, conteudo: str) -> str:
    """Cria ou sobrescreve um arquivo dentro de /mnt/dados/workspace (cria pastas pai se necessário)."""
    alvo = _resolver_caminho_seguro(caminho_relativo)
    alvo.parent.mkdir(parents=True, exist_ok=True)
    alvo.write_text(conteudo, encoding="utf-8")
    return f"Arquivo salvo com sucesso em: {caminho_relativo}"

@tool
def executar_comando_workspace(comando: str, pasta_projeto: str = "") -> str:
    """Executa um comando shell dentro de uma pasta do workspace (ex: dotnet restore, npm install, pytest)."""
    cwd = _resolver_caminho_seguro(pasta_projeto)
    if not cwd.is_dir():
        return f"Diretório inválido: {pasta_projeto}"
    res = subprocess.run(
        comando,
        shell=True,
        cwd=str(cwd),
        capture_output=True,
        text=True,
        timeout=180,
    )
    saida = (res.stdout + "\n" + res.stderr).strip()
    return f"Exit code: {res.returncode}\n{saida[-4000:]}"
