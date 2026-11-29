from src.graphs.dev_graph import criar_grafo_dev

def main():
    grafo = criar_grafo_dev()
    config = {"configurable": {"thread_id": "teste-api-python-01"}}

    entrada = {
        "objetivo": "Crie um script Python simples 'app.py' com uma função somar(a, b) e um teste 'test_app.py' validando somar(2, 3) == 5.",
        "pasta_projeto": "demo-soma",
        "comando_validacao": "python3 test_app.py",
        "messages": [],
    }

    resultado = grafo.invoke(entrada, config=config)
    print("\n=== RESULTADO FINAL ===")
    print("Aprovado:", resultado["aprovado"])
    print("Tentativas:", resultado["tentativas"])

if __name__ == "__main__":
    main()
