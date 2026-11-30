# syntax=docker/dockerfile:1
# ComfyUI de la plataforma: versión y nodos fijados para que las plantillas de workflows/comfyui funcionen
# siempre igual. Build: docker build -f infra/docker/comfyui.Dockerfile -t studio-comfyui infra/docker
#   - ComfyUI v0.46.3: nodos core LTXV (ltx_i2v / ltx_t2v), CreateVideo/SaveVideo, SDXL (txt2img_basic).
#   - ComfyUI-Chatterbox en el commit que usan voice_tts / voice_convert, con resemble-perth (marca de agua).
# Los pesos NO van en la imagen: se montan en /opt/ComfyUI/models (scripts/models.py los descarga).
# Redes con inspección TLS (WARP, proxy corporativo): kind-up pasa la CA como secreto de build (`--secret id=ca`);
# los RUN que salen a internet la usan si está y no queda en ninguna capa.
FROM pytorch/pytorch:2.9.1-cuda12.8-cudnn9-runtime

ARG COMFYUI_VERSION=v0.46.3
ARG CHATTERBOX_COMMIT=7175b1e42d652e12482da57c1b44f74194649c4a

ENV DEBIAN_FRONTEND=noninteractive PIP_NO_CACHE_DIR=1 PYTHONUNBUFFERED=1
RUN apt-get update && apt-get install -y --no-install-recommends git ffmpeg ca-certificates \
    && rm -rf /var/lib/apt/lists/*

WORKDIR /opt
RUN --mount=type=secret,id=ca,required=false if [ -s /run/secrets/ca ]; then export SSL_CERT_FILE=/run/secrets/ca REQUESTS_CA_BUNDLE=/run/secrets/ca PIP_CERT=/run/secrets/ca GIT_SSL_CAINFO=/run/secrets/ca NODE_EXTRA_CA_CERTS=/run/secrets/ca; fi; \
    git clone --depth 1 --branch "${COMFYUI_VERSION}" https://github.com/comfyanonymous/ComfyUI.git \
    && pip install -r ComfyUI/requirements.txt

RUN --mount=type=secret,id=ca,required=false if [ -s /run/secrets/ca ]; then export SSL_CERT_FILE=/run/secrets/ca REQUESTS_CA_BUNDLE=/run/secrets/ca PIP_CERT=/run/secrets/ca GIT_SSL_CAINFO=/run/secrets/ca NODE_EXTRA_CA_CERTS=/run/secrets/ca; fi; \
    git clone https://github.com/wildminder/ComfyUI-Chatterbox.git ComfyUI/custom_nodes/ComfyUI-Chatterbox \
    && git -C ComfyUI/custom_nodes/ComfyUI-Chatterbox checkout "${CHATTERBOX_COMMIT}" \
    && pip install -r ComfyUI/custom_nodes/ComfyUI-Chatterbox/requirements.txt resemble-perth librosa
# librosa: sin ella resemble-perth deja PerthImplicitWatermarker = None y todo job de voz falla
# («'NoneType' object is not callable»). La marca de agua es obligatoria en las voces de la plataforma.
RUN python -c "from perth.perth_net.perth_net_implicit.perth_watermarker import PerthImplicitWatermarker"

WORKDIR /opt/ComfyUI
EXPOSE 8188
# Escucha solo en la máquina: los workers edge hablan con él por localhost (red del host).
ENTRYPOINT ["python", "main.py", "--listen", "127.0.0.1", "--port", "8188"]
