"""Acceso a la capa de datos: lakeFS (control de versiones tipo git) sobre S3.

Todo el I/O de objetos pasa por la pasarela S3 de lakeFS: bucket = repo, key = "{branch}/{path}".
Así cada campaña escribe en su rama y 'promocionar a gold' es literalmente un merge auditado.
"""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

import boto3
import httpx
from botocore.config import Config

from studio.config import Settings, get_settings
from studio.medallion.layers import layer_of
from studio.models import AssetRef, Layer

# La pasarela S3 de lakeFS exige SigV4: con la firma por defecto de boto3 (SigV2 en URLs firmadas) responde
# 400 MissingFields y la web no puede reproducir nada.
_SIGV4 = Config(signature_version="s3v4")


class MediaStore:
    def __init__(self, settings: Settings | None = None) -> None:
        self.s = settings or get_settings()
        self._api = httpx.Client(
            base_url=f"{self.s.lakefs_endpoint}/api/v1",
            auth=(self.s.lakefs_access_key, self.s.lakefs_secret_key),
            timeout=60,
        )
        self._s3 = boto3.client(
            "s3",
            endpoint_url=self.s.lakefs_endpoint,
            aws_access_key_id=self.s.lakefs_access_key,
            aws_secret_access_key=self.s.lakefs_secret_key,
            region_name="us-east-1",
            config=_SIGV4,
        )

    # ------------------------------------------------------------ ramas / commits
    def ensure_branch(self, branch: str, source: str | None = None) -> None:
        repo = self.s.lakefs_repo
        r = self._api.get(f"/repositories/{repo}/branches/{branch}")
        if r.status_code == 200:
            return
        self._api.post(
            f"/repositories/{repo}/branches",
            json={"name": branch, "source": source or self.s.lakefs_main_branch},
        ).raise_for_status()

    def commit(self, branch: str, message: str, metadata: dict[str, str] | None = None) -> str:
        r = self._api.post(
            f"/repositories/{self.s.lakefs_repo}/branches/{branch}/commits",
            json={"message": message, "metadata": metadata or {}},
        )
        if r.status_code == 400 and "no changes" in r.text.lower():
            return ""
        r.raise_for_status()
        return r.json()["id"]

    def merge(self, source: str, dest: str | None = None, message: str = "") -> str:
        dest = dest or self.s.lakefs_main_branch
        r = self._api.post(
            f"/repositories/{self.s.lakefs_repo}/refs/{source}/merge/{dest}",
            json={"message": message or f"promote {source} -> {dest}"},
        )
        r.raise_for_status()
        return r.json().get("reference", "")

    # ------------------------------------------------------------ objetos
    def put_file(self, local: Path, path: str, branch: str, kind: str = "video",
                 meta: dict[str, Any] | None = None) -> AssetRef:
        if layer_of(path) is Layer.BRONZE and self.exists(path, branch):
            raise FileExistsError(f"Bronze es inmutable: {path} ya existe")
        self._s3.upload_file(str(local), self.s.lakefs_repo, f"{branch}/{path}")
        return AssetRef(layer=layer_of(path), path=path, branch=branch, kind=kind, meta=meta or {})

    def put_json(self, data: Any, path: str, branch: str) -> AssetRef:
        self._s3.put_object(
            Bucket=self.s.lakefs_repo, Key=f"{branch}/{path}",
            Body=json.dumps(data, ensure_ascii=False, indent=2, default=str).encode(),
            ContentType="application/json",
        )
        return AssetRef(layer=layer_of(path), path=path, branch=branch, kind="json")

    def get_file(self, ref: AssetRef, dest: Path) -> Path:
        dest.parent.mkdir(parents=True, exist_ok=True)
        self._s3.download_file(self.s.lakefs_repo, f"{ref.branch}/{ref.path}", str(dest))
        return dest

    def exists(self, path: str, branch: str) -> bool:
        try:
            self._s3.head_object(Bucket=self.s.lakefs_repo, Key=f"{branch}/{path}")
            return True
        except self._s3.exceptions.ClientError:
            return False

    def branch_exists(self, branch: str) -> bool:
        return self._api.get(f"/repositories/{self.s.lakefs_repo}/branches/{branch}").status_code == 200

    def list(self, prefix: str, branch: str, limit: int = 1000) -> list[str]:
        """Rutas bajo `prefix` en `branch`. Una rama que aún no existe (p. ej. el playground de alguien que nunca lo
        ha usado) está vacía, no es un error: el lago la rechaza con 400 y aquí se devuelve []."""
        try:
            resp = self._s3.list_objects_v2(Bucket=self.s.lakefs_repo, Prefix=f"{branch}/{prefix}", MaxKeys=limit)
        except self._s3.exceptions.ClientError:
            if not self.branch_exists(branch):
                return []
            raise
        return [o["Key"].split("/", 1)[1] for o in resp.get("Contents", [])]

    def presigned_url(self, ref: AssetRef, expires_s: int = 3600) -> str:
        """URL firmada para el navegador: se firma contra el endpoint público (la firma incluye el host)."""
        public = self.s.lakefs_public_endpoint.rstrip("/")
        if public and public != self.s.lakefs_endpoint.rstrip("/"):
            if getattr(self, "_s3_public", None) is None:
                self._s3_public = boto3.client(
                    "s3",
                    endpoint_url=public,
                    aws_access_key_id=self.s.lakefs_access_key,
                    aws_secret_access_key=self.s.lakefs_secret_key,
                    region_name="us-east-1",
                    config=_SIGV4,
                )
            client = self._s3_public
        else:
            client = self._s3
        return client.generate_presigned_url(
            "get_object", Params={"Bucket": self.s.lakefs_repo, "Key": f"{ref.branch}/{ref.path}"},
            ExpiresIn=expires_s,
        )
