"""Configuracion de la aplicacion via variables de entorno / .env.

Todas las opciones tienen un valor por defecto responsable (delay de 3s,
maximo 2 reintentos, HTTP/2 desactivado, robots.txt respetado). Nada aqui
depende de rutas absolutas del equipo local: las rutas de datos y config son
relativas al directorio de trabajo salvo que el usuario indique lo contrario,
lo que permite que la misma imagen funcione local y en OCI.
"""

from __future__ import annotations

from functools import lru_cache
from pathlib import Path

from pydantic import Field
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_prefix="UIS_",
        env_file=".env",
        env_file_encoding="utf-8",
        extra="ignore",
    )

    user_agent: str = Field(default="UISAdministrativeCatalog/0.1")
    request_delay_seconds: float = Field(default=3.0, ge=0)
    request_timeout_seconds: float = Field(default=30.0, gt=0)
    max_retries: int = Field(default=2, ge=0)
    max_depth: int = Field(default=1, ge=0)
    max_consecutive_errors: int = Field(default=3, ge=1)
    respect_robots_txt: bool = Field(default=True)
    http2: bool = Field(default=False)
    database_url: str = Field(default="sqlite:///data/catalog/uis_sources.db")
    log_level: str = Field(default="INFO")

    config_dir: Path = Field(default=Path("config"))
    data_dir: Path = Field(default=Path("data"))

    # Streaming: no bajar cuerpos completos de archivos grandes durante el
    # rastreo normal. Este umbral solo aplica a la fase de verificacion/GET
    # de respaldo cuando HEAD no esta permitido.
    max_probe_bytes: int = Field(default=65536, gt=0)

    @property
    def seed_pages_path(self) -> Path:
        return self.config_dir / "seed_pages.yaml"

    @property
    def allowed_domains_path(self) -> Path:
        return self.config_dir / "allowed_domains.yaml"

    @property
    def classification_rules_path(self) -> Path:
        return self.config_dir / "classification_rules.yaml"

    @property
    def catalog_dir(self) -> Path:
        return self.data_dir / "catalog"

    @property
    def downloads_dir(self) -> Path:
        return self.data_dir / "downloads"

    @property
    def exports_dir(self) -> Path:
        return self.data_dir / "exports"

    @property
    def logs_dir(self) -> Path:
        return self.data_dir / "logs"

    def ensure_data_dirs(self) -> None:
        for path in (self.catalog_dir, self.downloads_dir, self.exports_dir, self.logs_dir):
            path.mkdir(parents=True, exist_ok=True)


@lru_cache
def get_settings() -> Settings:
    return Settings()
