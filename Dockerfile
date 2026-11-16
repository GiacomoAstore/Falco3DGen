FROM ubuntu:24.04

ENV DEBIAN_FRONTEND=noninteractive \
    PIP_BREAK_SYSTEM_PACKAGES=1 \
    PIP_NO_CACHE_DIR=1 \
    PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    NVIDIA_VISIBLE_DEVICES=all \
    NVIDIA_DRIVER_CAPABILITIES=compute,utility,graphics \
    ATTN_BACKEND=sdpa \
    SPARSE_ATTN_BACKEND=sdpa \
    LOW_VRAM=1 \
    BG_INIT=1 \
    GRADIO_SERVER_NAME=0.0.0.0 \
    GRADIO_SERVER_PORT=7860

RUN apt-get update && apt-get install -y --no-install-recommends \
    python3 \
    python3-pip \
    python3-dev \
    python3-venv \
    git \
    curl \
    ca-certificates \
    ffmpeg \
    blender \
    libgl1 \
    libegl1 \
    libglib2.0-0 \
    libsm6 \
    libxext6 \
    libxrender1 \
    libgomp1 \
    ninja-build \
    build-essential \
    && ln -sf /usr/bin/python3 /usr/bin/python \
    && rm -rf /var/lib/apt/lists/*

WORKDIR /app

# PyTorch 2.11.0 + CUDA 13.0 for native Blackwell (sm_120 / RTX 5070 Ti) support
RUN pip install --index-url https://download.pytorch.org/whl/cu130 \
    torch==2.11.0 torchvision==0.26.0 \
    && python -c "import pathlib, nvidia; dirs=[pathlib.Path(d) for d in nvidia.__path__]; print('\n'.join(sorted({str(p.parent) for root in dirs for p in root.rglob('*.so*') if p.parent.name=='lib'})))" > /etc/ld.so.conf.d/nvidia-pip.conf \
    && ldconfig

# Build/helper tooling
RUN pip install packaging ninja nest_asyncio

# Prebuilt sm_120 (cu130 + Python 3.12) CUDA extensions & utils3d
RUN pip install --no-deps \
    "https://github.com/LDYang694/Storages/releases/download/20260430/utils3d-0.0.2-py3-none-any.whl" \
    "https://github.com/SHI-Labs/NATTEN/releases/download/v0.21.6/natten-0.21.6%2Btorch2110cu130-cp312-cp312-linux_x86_64.whl" \
    "https://github.com/LDYang694/Storages/releases/download/rtxpro6000/cumesh-0.0.1%2Btorch2.11.0.cu130-cp312-cp312-linux_x86_64.whl" \
    "https://github.com/LDYang694/Storages/releases/download/rtxpro6000/flex_gemm-1.0.0%2Btorch2.11.0.cu130-cp312-cp312-linux_x86_64.whl" \
    "https://github.com/LDYang694/Storages/releases/download/rtxpro6000/nvdiffrast-0.4.0%2Btorch2.11.0.cu130-cp312-cp312-linux_x86_64.whl" \
    "https://github.com/LDYang694/Storages/releases/download/rtxpro6000/nvdiffrec_render-0.0.0%2Btorch2.11.0.cu130-cp312-cp312-linux_x86_64.whl" \
    "https://github.com/LDYang694/Storages/releases/download/rtxpro6000/o_voxel-0.0.1%2Btorch2.11.0.cu130-cp312-cp312-linux_x86_64.whl"

# Core Python application requirements (preserve torch+cu130 & sm_120 flex_gemm)
# Install MoGe with --no-deps so MoGe 3.0 dependencies do not conflict with trimesh==4.10.1 or rebuild flex_gemm
COPY requirements.txt /app/requirements.txt
RUN grep -v -i "MoGe" /app/requirements.txt > /tmp/req_base.txt \
    && pip install --extra-index-url https://download.pytorch.org/whl/cu130 -r /tmp/req_base.txt \
    && pip install einops scipy requests huggingface-hub \
    && pip install --no-deps git+https://github.com/microsoft/MoGe.git \
    && rm -f /tmp/req_base.txt \
    && python -c "import torch; assert '2.11.0+cu130' in torch.__version__, torch.__version__"

COPY . /app
RUN mkdir -p /app/tmp /app/exports

EXPOSE 7860

CMD ["python", "app.py", "--low_vram", "--bg_init", "--host", "0.0.0.0", "--port", "7860"]
