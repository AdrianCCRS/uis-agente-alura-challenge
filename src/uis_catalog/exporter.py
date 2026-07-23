"""Exportacion del catalogo a Excel, CSV y JSON.

Genera siempre el mismo conjunto de archivos en `data/exports/`:

- catalogo_fuentes_uis.xlsx (7 hojas, con formato)
- catalogo_fuentes_uis.csv
- paginas_semilla.csv
- enlaces_bloqueados.csv
- posibles_duplicados.csv
- resumen_ejecucion.json
"""

from __future__ import annotations

import json
from datetime import UTC, datetime
from pathlib import Path

import pandas as pd
from openpyxl.styles import Alignment, Font, PatternFill
from openpyxl.utils import get_column_letter
from sqlalchemy import Engine

from uis_catalog import database

_HEADER_FILL = PatternFill(start_color="1F4E78", end_color="1F4E78", fill_type="solid")
_HEADER_FONT = Font(color="FFFFFF", bold=True)

_PRIORITY_FILLS = {
    "high": PatternFill(start_color="F8CBAD", end_color="F8CBAD", fill_type="solid"),
    "medium": PatternFill(start_color="FFE699", end_color="FFE699", fill_type="solid"),
    "low": PatternFill(start_color="D9E1F2", end_color="D9E1F2", fill_type="solid"),
}

_STATUS_FILLS = {
    "available": PatternFill(start_color="C6E0B4", end_color="C6E0B4", fill_type="solid"),
    "redirected": PatternFill(start_color="D9E1F2", end_color="D9E1F2", fill_type="solid"),
    "forbidden": PatternFill(start_color="F8CBAD", end_color="F8CBAD", fill_type="solid"),
    "not_found": PatternFill(start_color="F8CBAD", end_color="F8CBAD", fill_type="solid"),
    "misdirected": PatternFill(start_color="FFE699", end_color="FFE699", fill_type="solid"),
    "server_error": PatternFill(start_color="F8CBAD", end_color="F8CBAD", fill_type="solid"),
    "timeout": PatternFill(start_color="FFE699", end_color="FFE699", fill_type="solid"),
    "rate_limited": PatternFill(start_color="FFE699", end_color="FFE699", fill_type="solid"),
    "ssl_error": PatternFill(start_color="F8CBAD", end_color="F8CBAD", fill_type="solid"),
    "invalid_content": PatternFill(start_color="F8CBAD", end_color="F8CBAD", fill_type="solid"),
    "unknown": PatternFill(start_color="D9D9D9", end_color="D9D9D9", fill_type="solid"),
}

_CATALOG_COLUMNS = [
    "id",
    "titulo",
    "url",
    "url_normalizada",
    "url_final",
    "pagina_origen",
    "dominio",
    "tipo_recurso",
    "content_type",
    "categoria",
    "subcategoria",
    "organismo_emisor",
    "tipo_documento",
    "numero_documento",
    "anio",
    "fecha_documento",
    "sede",
    "poblacion",
    "prioridad",
    "estado_acceso",
    "codigo_http",
    "profundidad",
    "tamano_bytes",
    "nombre_archivo",
    "fecha_descubrimiento",
    "fecha_verificacion",
    "requiere_revision_manual",
    "posible_duplicado",
    "url_canonica",
    "observaciones",
]


def _resources_dataframe(engine: Engine) -> pd.DataFrame:
    rows = database.fetch_all_resources(engine)
    if not rows:
        return pd.DataFrame(columns=_CATALOG_COLUMNS)
    df = pd.DataFrame(rows)
    for col in _CATALOG_COLUMNS:
        if col not in df.columns:
            df[col] = None
    return df[_CATALOG_COLUMNS].sort_values(by=["prioridad", "categoria", "titulo"], na_position="last")


def _seed_pages_dataframe(engine: Engine) -> pd.DataFrame:
    rows = database.fetch_seed_pages(engine)
    columns = [
        "slug",
        "name",
        "url",
        "category",
        "priority",
        "max_depth",
        "enabled",
        "last_crawled_at",
        "last_crawl_run_id",
    ]
    if not rows:
        return pd.DataFrame(columns=columns)
    df = pd.DataFrame(rows)
    return df[columns]


def _blocked_dataframe(engine: Engine) -> pd.DataFrame:
    rows = database.fetch_request_errors(engine)
    columns = ["url", "dominio", "codigo_http", "tipo_error", "mensaje", "intento", "fecha", "crawl_run_id"]
    if not rows:
        return pd.DataFrame(columns=columns)
    df = pd.DataFrame(rows)[columns]
    # Conservar el intento mas reciente por (url, tipo_error) para no repetir ruido de reintentos.
    df = df.sort_values("fecha").drop_duplicates(subset=["url", "tipo_error"], keep="last")
    return df.sort_values(["dominio", "url"])


def _duplicates_dataframe(engine: Engine) -> pd.DataFrame:
    rows = database.fetch_duplicate_candidates(engine)
    columns = ["resource_id", "duplicate_of_resource_id", "nivel", "detalle", "fecha"]
    if not rows:
        df = pd.DataFrame(columns=[*columns, "url", "url_duplicado_de"])
        return df

    df = pd.DataFrame(rows)[columns]
    resources_by_id = {r["id"]: r for r in database.fetch_all_resources(engine)}
    df["url"] = df["resource_id"].map(lambda rid: resources_by_id.get(rid, {}).get("url"))
    df["url_duplicado_de"] = df["duplicate_of_resource_id"].map(lambda rid: resources_by_id.get(rid, {}).get("url"))
    return df


def export_catalog_csv(engine: Engine, path: Path) -> None:
    _resources_dataframe(engine).to_csv(path, index=False, encoding="utf-8-sig")


def export_seed_pages_csv(engine: Engine, path: Path) -> None:
    _seed_pages_dataframe(engine).to_csv(path, index=False, encoding="utf-8-sig")


def export_blocked_csv(engine: Engine, path: Path) -> None:
    _blocked_dataframe(engine).to_csv(path, index=False, encoding="utf-8-sig")


def export_duplicates_csv(engine: Engine, path: Path) -> None:
    _duplicates_dataframe(engine).to_csv(path, index=False, encoding="utf-8-sig")


def build_summary(engine: Engine, *, crawl_run: dict | None = None) -> dict:
    resources = database.fetch_all_resources(engine)
    blocked = database.fetch_request_errors(engine)
    duplicates = database.fetch_duplicate_candidates(engine)

    def _count_by(field: str) -> dict:
        counts: dict[str, int] = {}
        for r in resources:
            key = str(r.get(field) or "desconocido")
            counts[key] = counts.get(key, 0) + 1
        return counts

    return {
        "generado_en": datetime.now(UTC).isoformat(),
        "total_recursos": len(resources),
        "por_tipo_recurso": _count_by("tipo_recurso"),
        "por_categoria": _count_by("categoria"),
        "por_prioridad": _count_by("prioridad"),
        "por_estado_acceso": _count_by("estado_acceso"),
        "requieren_revision_manual": sum(1 for r in resources if r.get("requiere_revision_manual")),
        "posibles_duplicados": sum(1 for r in resources if r.get("posible_duplicado")),
        "total_enlaces_bloqueados_o_problematicos": len(blocked),
        "total_relaciones_duplicado": len(duplicates),
        "ultima_ejecucion": crawl_run,
    }


def export_summary_json(engine: Engine, path: Path, *, crawl_run: dict | None = None) -> dict:
    summary = build_summary(engine, crawl_run=crawl_run)
    with path.open("w", encoding="utf-8") as fh:
        json.dump(summary, fh, ensure_ascii=False, indent=2, default=str)
    return summary


def _autosize_columns(ws, df: pd.DataFrame, *, max_width: int = 60) -> None:
    for idx, col in enumerate(df.columns, start=1):
        series_len = df[col].astype(str).map(len).max() if len(df) else 0
        width = min(max(len(str(col)) + 2, (series_len or 0) + 2), max_width)
        ws.column_dimensions[get_column_letter(idx)].width = width


def _style_header(ws, ncols: int) -> None:
    for col_idx in range(1, ncols + 1):
        cell = ws.cell(row=1, column=col_idx)
        cell.fill = _HEADER_FILL
        cell.font = _HEADER_FONT
        cell.alignment = Alignment(vertical="center", wrap_text=False)
    ws.freeze_panes = "A2"
    if ws.max_row >= 1 and ncols >= 1:
        ws.auto_filter.ref = f"A1:{get_column_letter(ncols)}{max(ws.max_row, 1)}"


def _apply_row_colors(ws, df: pd.DataFrame, *, priority_col: str | None = None, status_col: str | None = None) -> None:
    columns = list(df.columns)
    for row_idx, (_, row) in enumerate(df.iterrows(), start=2):
        fill = None
        if status_col and status_col in columns:
            fill = _STATUS_FILLS.get(str(row.get(status_col)))
        if fill is None and priority_col and priority_col in columns:
            fill = _PRIORITY_FILLS.get(str(row.get(priority_col)))
        if fill is not None:
            for col_idx in range(1, len(columns) + 1):
                ws.cell(row=row_idx, column=col_idx).fill = fill


def _add_hyperlinks(ws, df: pd.DataFrame, *, url_columns: list[str]) -> None:
    columns = list(df.columns)
    for url_col in url_columns:
        if url_col not in columns:
            continue
        col_idx = columns.index(url_col) + 1
        for row_idx in range(2, ws.max_row + 1):
            cell = ws.cell(row=row_idx, column=col_idx)
            if cell.value and isinstance(cell.value, str) and cell.value.startswith("http"):
                cell.hyperlink = cell.value
                cell.font = Font(color="0563C1", underline="single")


def _write_sheet(writer: pd.ExcelWriter, df: pd.DataFrame, sheet_name: str) -> None:
    df.to_excel(writer, sheet_name=sheet_name[:31], index=False)


def export_excel(engine: Engine, path: Path, *, summary: dict | None = None) -> None:
    resources_df = _resources_dataframe(engine)
    seeds_df = _seed_pages_dataframe(engine)
    blocked_df = _blocked_dataframe(engine)
    duplicates_df = _duplicates_dataframe(engine)
    high_priority_df = resources_df[resources_df["prioridad"] == "high"]
    manual_review_df = resources_df[resources_df["requiere_revision_manual"] == True]  # noqa: E712

    if summary is None:
        summary = build_summary(engine)
    def _summary_value(value: object) -> object:
        if isinstance(value, dict):
            return json.dumps(value, ensure_ascii=False, default=str)
        return value

    summary_rows = [{"indicador": k, "valor": _summary_value(v)} for k, v in summary.items()]
    summary_df = pd.DataFrame(summary_rows)

    sheets: list[tuple[str, pd.DataFrame, str | None, str | None, list[str]]] = [
        ("Resumen", summary_df, None, None, []),
        ("Paginas semilla", seeds_df, "priority", None, ["url"]),
        ("Catalogo", resources_df, "prioridad", "estado_acceso", ["url", "url_final"]),
        ("Prioridad alta", high_priority_df, "prioridad", "estado_acceso", ["url", "url_final"]),
        ("Bloqueados", blocked_df, None, "tipo_error", ["url"]),
        ("Duplicados", duplicates_df, None, None, ["url", "url_duplicado_de"]),
        ("Revisión manual", manual_review_df, "prioridad", "estado_acceso", ["url", "url_final"]),
    ]

    path.parent.mkdir(parents=True, exist_ok=True)
    with pd.ExcelWriter(path, engine="openpyxl") as writer:
        for sheet_name, df, *_ in sheets:
            _write_sheet(writer, df, sheet_name)

        for sheet_name, df, priority_col, status_col, url_cols in sheets:
            ws = writer.sheets[sheet_name[:31]]
            if df.empty:
                if len(df.columns):
                    ws.append(list(df.columns))
                _style_header(ws, max(len(df.columns), 1))
                continue
            _style_header(ws, len(df.columns))
            _autosize_columns(ws, df)
            _apply_row_colors(ws, df, priority_col=priority_col, status_col=status_col)
            _add_hyperlinks(ws, df, url_columns=url_cols)


def export_all(engine: Engine, *, exports_dir: Path, crawl_run: dict | None = None) -> dict:
    exports_dir.mkdir(parents=True, exist_ok=True)

    export_catalog_csv(engine, exports_dir / "catalogo_fuentes_uis.csv")
    export_seed_pages_csv(engine, exports_dir / "paginas_semilla.csv")
    export_blocked_csv(engine, exports_dir / "enlaces_bloqueados.csv")
    export_duplicates_csv(engine, exports_dir / "posibles_duplicados.csv")
    summary = export_summary_json(engine, exports_dir / "resumen_ejecucion.json", crawl_run=crawl_run)
    export_excel(engine, exports_dir / "catalogo_fuentes_uis.xlsx", summary=summary)

    return summary
