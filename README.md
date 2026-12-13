# Roteiro: Segurança Residencial IoT (Cenário 1)

Cenário 1 · Responsável: Cauã · Disciplina: Redes Convergentes

Este roteiro parte do repositório do projeto e vai até os testes com o resultado. Todos os comandos são o `docker compose` real, sem atalhos.

## 0. Pré-requisitos

Linux, WSL2 ou macOS com Docker e Docker Compose v2, além de openssl e bash. Use um terminal com pelo menos 120 colunas para ver as tabelas inteiras.

```bash
docker --version
docker compose version
openssl version
```

## 1. Baixar o projeto

Escolha uma das opções.

**Opção A: clonar com git** (recomendada, para poder atualizar depois):

```bash
git clone https://github.com/caua-p/cenario1.git
cd cenario1
```

**Opção B: baixar o zip** pelo site: na página do repositório, clique em **Code → Download ZIP**, depois:

```bash
unzip cenario1-main.zip
cd cenario1-main
```

## 2. Gerar certificados e usuários do broker

```bash
./scripts/gerar_certs.sh
./scripts/criar_usuarios.sh
```

Isso cria a CA e o certificado do Mosquitto, e os usuários `g1`, `z1` a `z4`, `atuador`, `controle` e `monitor`, com senhas de laboratório no formato `lab-<usuario>-2026`. Os avisos «world readable permissions» são normais.

## 3. Subir os containers

```bash
docker compose up -d --build mosquitto atuador monitor sensores
docker compose ps
```

Os quatro serviços devem aparecer como `Up`.

## 4. Abrir os três terminais

Deixe os três terminais na pasta do projeto.

**Terminal 1: painel ao vivo.** Abra primeiro, para ver os testes acontecendo:

```bash
docker compose run --rm painel
```

Para sair, use Ctrl+C.

**Terminal 2: log dos serviços.** Abra em seguida:

```bash
docker compose logs -f atuador monitor
```

Aqui aparecem as decisões do atuador (nível, sirene, motivo) e os eventos recebidos. Para sair, use Ctrl+C.

**Terminal 3: testes.** Rode os dois testes em sequência:

```bash
docker compose run --rm simulador testes/teste_acl.py
docker compose run --rm simulador testes/teste_cenarios.py
```

Resultado esperado:

- `teste_acl.py`: 23/23 verificações (TLS, autenticação e ACL de cada usuário)
- `teste_cenarios.py`: 9/9 critérios (entrega sem perda, latência, nível 1, nível 2, retain, auto-desligamento, modo presente x ausente, sabotagem)

Para incluir o teste da janela de 30 segundos (leva uns 35 segundos a mais):

```bash
docker compose run --rm simulador testes/teste_cenarios.py --completo
```

## 5. Disparar cenários para ver no painel

Com o painel aberto no Terminal 1, use o Terminal 3 para rodar:

```bash
# Nível 1: um sensor só acende a luz da zona
docker compose run --rm simulador src/sensor_sim.py --zona z1 --tipo pir --eventos 3

# Nível 2: duas zonas detectam juntas, sirene e refletores ligam
docker compose run --rm simulador src/sensor_sim.py --cenario nivel2

# Sabotagem: o sensor cai sem aviso e a zona fica vermelha
docker compose run --rm simulador src/sensor_sim.py --zona z3 --sabotar
```

Depois de 10 segundos sem novos eventos, o atuador volta ao repouso.

## 6. Conferir o relatório

```bash
cat resultados/relatorio.md
```

O relatório lista cada critério com Passou ou FALHOU e o detalhe medido.

## 7. Encerrar

```bash
docker compose down --remove-orphans
```
