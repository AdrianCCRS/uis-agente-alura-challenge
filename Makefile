.PHONY: help conda-env docker-build docker-init docker-crawl docker-export lint typecheck test check init crawl export report agent-index agent-chat agent-serve agent-evaluate

help:
	@echo "Objetivos disponibles:"
	@echo "  conda-env      Crea el entorno Conda uis-fase0 desde environment.yml"
	@echo "  init           Ejecuta 'uis-catalog init' en el entorno activo"
	@echo "  crawl          Ejecuta 'uis-catalog crawl' en el entorno activo"
	@echo "  export         Ejecuta 'uis-catalog export' en el entorno activo"
	@echo "  report         Ejecuta 'uis-catalog report' en el entorno activo"
	@echo "  docker-build   Construye la imagen Docker (scripts/build-image.sh)"
	@echo "  docker-init    Ejecuta 'init' dentro de Docker Compose"
	@echo "  docker-crawl   Ejecuta 'crawl' dentro de Docker Compose"
	@echo "  docker-export  Ejecuta 'export' dentro de Docker Compose"
	@echo "  agent-index    Fase 1: indexa los documentos descargados en Chroma"
	@echo "  agent-chat     Fase 1: REPL de chat en terminal"
	@echo "  agent-serve    Fase 1: levanta la API FastAPI del agente"
	@echo "  agent-evaluate Fase 1: corre el set de preguntas de prueba"
	@echo "  lint           Ejecuta ruff"
	@echo "  typecheck      Ejecuta mypy"
	@echo "  test           Ejecuta pytest con cobertura"
	@echo "  check          lint + typecheck + test"

conda-env:
	conda env create -f environment.yml

init:
	python -m uis_catalog init

crawl:
	python -m uis_catalog crawl

export:
	python -m uis_catalog export

report:
	python -m uis_catalog report

docker-build:
	./scripts/build-image.sh

docker-init:
	docker compose run --rm cataloger init

docker-crawl:
	docker compose run --rm cataloger crawl

docker-export:
	docker compose run --rm cataloger export

agent-index:
	python -m uis_agent index

agent-chat:
	python -m uis_agent chat

agent-serve:
	python -m uis_agent serve

agent-evaluate:
	python -m uis_agent evaluate

lint:
	ruff check src tests

typecheck:
	mypy src

test:
	pytest --cov=uis_catalog --cov=uis_agent --cov-report=term-missing

check: lint typecheck test
