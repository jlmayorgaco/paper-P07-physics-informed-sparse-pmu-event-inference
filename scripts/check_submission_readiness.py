"""Fail closed when review evidence or the user's scientific target is missing."""
import argparse
import csv
from collections import Counter
import hashlib
import json
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path)
    parser.add_argument("--markdown", type=Path, help="generate a response register from the same canonical requirements")
    args = parser.parse_args()
    closure_path = ROOT / "reproducibility/review_closure.json"
    closure = json.loads(closure_path.read_text())
    required = {f"{prefix}{i}" for prefix in ("M", "S") for i in range(1, 8)}
    rows = closure["requirements"]
    ids = [r["id"] for r in rows]
    if set(ids) != required or len(ids) != len(required):
        raise ValueError("review register must contain each M1-M7 and S1-S7 exactly once")
    if any(r["status"] not in {"open", "partial", "closed"} for r in rows):
        raise ValueError("unrecognized review-closure state")
    scores_path = ROOT / closure["primary_results"]
    result = json.loads(scores_path.read_text())
    reader = result["readers"][closure["primary_reader"]]
    metrics = reader["point_metrics"]
    targets = closure["targets"]
    gates = {key: metrics[key] >= targets[key] for key in ("detection", "macro_f1", "family", "joint")}
    gates["extras"] = reader["counts"]["extras"] <= targets["max_extras"]
    remaining = [r["id"] for r in rows if r["status"] != "closed"]
    output = {
        "ready_to_submit_under_requested_contract": not remaining and all(gates.values()),
        "review_states": dict(Counter(r["status"] for r in rows)),
        "unclosed_requirements": remaining,
        "primary_metrics": metrics,
        "primary_extras": reader["counts"]["extras"],
        "scientific_gates": gates,
        "results_sha256": hashlib.sha256(scores_path.read_bytes()).hexdigest(),
        "closure_sha256": hashlib.sha256(closure_path.read_bytes()).hexdigest(),
        "note": "Algebra tests and manuscript edits do not satisfy unexecuted experimental requirements."
    }
    text = json.dumps(output, indent=2, allow_nan=False)+"\n"
    if args.output:
        args.output.parent.mkdir(parents=True, exist_ok=True)
        args.output.write_text(text, encoding="utf-8")
    if args.markdown:
        with (ROOT / "tables/review_cohorts.csv").open(newline="", encoding="utf-8-sig") as stream:
            cohort_count = len(list(csv.DictReader(stream)))
        lines = [f"# Cierre de la revisión — {closure['review_date']}", "",
                 "Registro generado desde `reproducibility/review_closure.json`. No convierte correcciones editoriales ni pruebas algebraicas en experimentos ejecutados.", "",
                 "El lector principal es MET_BAYES_GRAFO con respuestas nativas ANDES, evaluado en `reproducibility/andes7/results.json`: 413/510 diagnósticos exactos y 100 extras. El conjunto de siete clases permanece como objetivo. Los lectores y cohortes anteriores se conservan en `validation_details.tex`.", "",
                 "La nueva derivación secante, paridad y horizonte móvil está implementada y comprobada en módulos de referencia. El MHE no lineal combinado no está integrado ni evaluado como lector de siete clases.", "",
                 "## Respuesta por objeción", "",
                 "| ID | Estado | Corrección realizada | Evidencia todavía necesaria |",
                 "|---|---|---|---|"]
        for row in rows:
            lines.append("| " + " | ".join(str(row[k]).replace("|", "/") for k in ("id", "status", "done", "remaining")) + " |")
        lines += ["", "## Evidencia y controles", "",
                  "- `tables/review_parameters.csv`: 40 configuraciones, función, valor ejecutado, archivo/línea y procedencia recuperable. Los orígenes no documentados permanecen señalados.",
                  f"- `tables/review_cohorts.csv`: {cohort_count} cohortes separadas, incluyendo los bloques pareados de 15, paneles de 30 y 12 tripletes secundarios. Eventos y reportes no se tratan como réplicas independientes.",
                  "- `docs/recovery_exposure.md` y `tables/generated/recovery_exposure_audit.json`: exposición, tasas y descomposición de extras, con análisis BCa exploratorio de diferencias de conteo.",
                  "- `docs/atlas_core_verification.md`: identidades y referencia lineal, con 13 pruebas numéricas. No son eventos de evaluación.",
                  "- El fallo de transferencia, la pérdida de sensibilidad de la variante condicional y los controles aprendidos con pocos datos siguen visibles y no se han convertido en afirmaciones de superioridad general.",
                  "- RAW0001 ya se usó retrospectivamente. Volver a ejecutarlo no crea un ciego final. Un límite TVE tampoco especifica por sí solo una distribución de ruido.", "",
                  "## Criterio de cierre", "",
                  f"Estado automático actual: **{'ready' if output['ready_to_submit_under_requested_contract'] else 'not ready'}**. Requisitos sin cerrar: " + ", ".join(remaining) + ".", "",
                  "Comando: `python scripts/check_submission_readiness.py`. Un código de salida distinto de cero indica que los requisitos o las métricas solicitadas siguen sin cumplirse.", "",
                  "La fotografía provisional autorizada y los datos biográficos no verificados requieren confirmación de los autores antes de enviar a la revista. No se inventaron títulos, años ni cableado para cerrar esas observaciones.", ""]
        args.markdown.parent.mkdir(parents=True, exist_ok=True)
        args.markdown.write_text("\n".join(lines), encoding="utf-8")
    print(text, end="")
    raise SystemExit(0 if output["ready_to_submit_under_requested_contract"] else 2)


if __name__ == "__main__":
    main()
