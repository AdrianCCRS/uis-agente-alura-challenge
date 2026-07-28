"""Evaluacion manual del agente: corre un set de preguntas reales y verifica
que la respuesta contenga al menos una de las palabras clave esperadas.

No es una metrica automatica tipo RAGAS: es una verificacion ligera de
regresion (¿el agente sigue respondiendo razonablemente bien tras un cambio
de prompt/retriever/proveedor?), pensada para poder correrse antes de cada
entrega. El resultado se guarda en `data/eval/resultados.json`.
"""

from __future__ import annotations

import json
import logging
import time
import unicodedata
from dataclasses import asdict, dataclass, field
from pathlib import Path

from uis_agent.agent import build_agent
from uis_agent.settings import AgentSettings

logger = logging.getLogger(__name__)

_DEFAULT_QUESTIONS_PATH = Path(__file__).resolve().parents[2] / "tests" / "agent_eval_questions.json"


def _normalize(text: str) -> str:
    text = unicodedata.normalize("NFKD", text).encode("ascii", "ignore").decode("ascii")
    return text.lower()


@dataclass
class EvalResult:
    pregunta: str
    respuesta: str
    keywords_esperadas: list[str]
    acierto: bool


@dataclass
class EvalSummary:
    resultados: list[EvalResult] = field(default_factory=list)

    @property
    def total(self) -> int:
        return len(self.resultados)

    @property
    def aciertos(self) -> int:
        return sum(1 for r in self.resultados if r.acierto)

    @property
    def tasa_acierto(self) -> float:
        return self.aciertos / self.total if self.total else 0.0


def load_questions(path: Path | None = None) -> list[dict]:
    path = path or _DEFAULT_QUESTIONS_PATH
    with path.open("r", encoding="utf-8") as fh:
        return json.load(fh)


def run_evaluation(
    settings: AgentSettings, *, questions_path: Path | None = None, delay_seconds: float = 15.0
) -> EvalSummary:
    """Corre el set de preguntas contra el agente. `delay_seconds` espacia las
    preguntas para no chocar con limites de solicitudes por minuto de la API
    del proveedor de LLM (ej. la capa gratuita de Gemini permite pocas
    solicitudes/minuto); se suma a los reintentos automaticos ante 429."""
    agent = build_agent(settings)
    questions = load_questions(questions_path)
    summary = EvalSummary()

    settings.ensure_dirs()
    out_path = settings.eval_dir / "resultados.json"

    for idx, item in enumerate(questions):
        if idx > 0:
            time.sleep(delay_seconds)

        answer = agent.ask_with_retry(item["pregunta"])
        respuesta_normalizada = _normalize(answer.respuesta)
        keywords = item["keywords_esperadas"]
        acierto = any(_normalize(kw) in respuesta_normalizada for kw in keywords)
        summary.resultados.append(
            EvalResult(
                pregunta=item["pregunta"],
                respuesta=answer.respuesta,
                keywords_esperadas=keywords,
                acierto=acierto,
            )
        )
        logger.info("%s | %s", "OK" if acierto else "FALLO", item["pregunta"])

        # Se guarda tras cada pregunta: una corrida larga que choque con un
        # limite de cuota no pierde el progreso ya hecho.
        with out_path.open("w", encoding="utf-8") as fh:
            json.dump(
                {
                    "total": summary.total,
                    "aciertos": summary.aciertos,
                    "tasa_acierto": summary.tasa_acierto,
                    "resultados": [asdict(r) for r in summary.resultados],
                },
                fh,
                ensure_ascii=False,
                indent=2,
            )

    return summary
