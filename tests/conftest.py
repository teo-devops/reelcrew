"""Los tests no leen el .env de quien los ejecuta: con él cambiarían según la instalación local
(p. ej. STUDIO_LLM_PROVIDER=litellm). Cada test parte de los valores por defecto de Settings."""

from studio.config import Settings, get_settings

Settings.model_config["env_file"] = None
get_settings.cache_clear()
