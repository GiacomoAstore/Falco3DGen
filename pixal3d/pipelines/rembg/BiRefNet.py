import os
from typing import *
from transformers import AutoModelForImageSegmentation, PreTrainedModel
import torch
from torchvision import transforms
from PIL import Image


_UNGATED_BIREFNET_MIRRORS = [
    "camenduru/RMBG-2.0",
    "1038lab/RMBG-2.0",
    "ZhengPeng7/BiRefNet",
]

_CONFIG_DEFAULTS = {
    "base_model_pp_plan": None,
    "base_model_tp_plan": None,
    "base_model_ep_plan": None,
    "is_encoder_decoder": False,
    "tie_encoder_decoder": False,
    "tie_word_embeddings": False,
    "pruned_heads": {},
    "_name_or_path": "",
    "return_dict": True,
}


def _ensure_pretrain_config_compat(cfg) -> None:
    """Attach missing PretrainedConfig-like attributes on custom BiRefNet Config."""
    if cfg is None:
        return
    for key, default in _CONFIG_DEFAULTS.items():
        if not hasattr(cfg, key):
            setattr(cfg, key, default.copy() if isinstance(default, dict) else default)
    if not hasattr(cfg, "get_text_config"):
        cfg.get_text_config = lambda decoder=False: cfg


def _build_candidate_repos(model_name: str) -> List[str]:
    has_token = bool(os.environ.get("HF_TOKEN") or os.environ.get("HUGGING_FACE_HUB_TOKEN"))
    if model_name == "briaai/RMBG-2.0" and not has_token:
        ordered = [*_UNGATED_BIREFNET_MIRRORS, model_name]
    else:
        ordered = [model_name, *_UNGATED_BIREFNET_MIRRORS]
    seen = set()
    candidates = []
    for repo in ordered:
        if repo and repo not in seen:
            seen.add(repo)
            candidates.append(repo)
    return candidates


def _load_birefnet_pretrained(model_name: str) -> PreTrainedModel:
    """Load BiRefNet/RMBG-2.0 with ungated HF fallback and transformers>=4.48 config compat."""
    orig_post_init = PreTrainedModel.post_init
    orig_tie = getattr(PreTrainedModel, "tie_embeddings_and_encoder_decoder", None)

    def _compat_post_init(self):
        _ensure_pretrain_config_compat(getattr(self, "config", None))
        return orig_post_init(self)

    def _compat_tie(self):
        _ensure_pretrain_config_compat(getattr(self, "config", None))
        return orig_tie(self)

    PreTrainedModel.post_init = _compat_post_init
    if orig_tie is not None:
        PreTrainedModel.tie_embeddings_and_encoder_decoder = _compat_tie

    last_err = None
    try:
        for repo in _build_candidate_repos(model_name):
            try:
                print(f"[BiRefNet] Loading segmentation weights from '{repo}'...")
                model = AutoModelForImageSegmentation.from_pretrained(
                    repo, trust_remote_code=True
                )
                print(f"[BiRefNet] Loaded successfully from '{repo}'.")
                return model
            except Exception as exc:
                print(f"[BiRefNet] Failed to load from '{repo}': {exc}")
                last_err = exc
        raise RuntimeError(f"Could not load BiRefNet from any candidate repo: {last_err}")
    finally:
        PreTrainedModel.post_init = orig_post_init
        if orig_tie is not None:
            PreTrainedModel.tie_embeddings_and_encoder_decoder = orig_tie


class BiRefNet:
    def __init__(self, model_name: str = "ZhengPeng7/BiRefNet"):
        self.model = _load_birefnet_pretrained(model_name)
        self.model.eval()
        self.transform_image = transforms.Compose(
            [
                transforms.Resize((1024, 1024)),
                transforms.ToTensor(),
                transforms.Normalize([0.485, 0.456, 0.406], [0.229, 0.224, 0.225]),
            ]
        )

    def to(self, device: str):
        self.model.to(device)

    def cuda(self):
        self.model.cuda()

    def cpu(self):
        self.model.cpu()

    def __call__(self, image: Image.Image) -> Image.Image:
        image_size = image.size
        device = next(self.model.parameters()).device
        input_images = self.transform_image(image).unsqueeze(0).to(device)
        # Prediction
        with torch.no_grad():
            preds = self.model(input_images)[-1].sigmoid().cpu()
        pred = preds[0].squeeze()
        pred_pil = transforms.ToPILImage()(pred)
        mask = pred_pil.resize(image_size)
        image.putalpha(mask)
        return image
