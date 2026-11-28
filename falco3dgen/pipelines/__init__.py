import importlib
import sys

__attributes = {
    "Pixal3DImageTo3DPipeline": "falco3dgen_image_to_3d",
    "Pixal3DMVImageTo3DPipeline": "falco3dgen_mv_image_to_3d",
    "Falco3DGenImageTo3DPipeline": "falco3dgen_image_to_3d",
    "Falco3DGenMVImageTo3DPipeline": "falco3dgen_mv_image_to_3d",
    "Trellis2ImageTo3DPipeline": "falco3dgen_image_to_3d",
}


__submodules = ['samplers', 'rembg']

__all__ = list(__attributes.keys()) + __submodules

def __getattr__(name):
    if name not in globals():
        if name in __attributes:
            module_name = __attributes[name]
            module = importlib.import_module(f".{module_name}", __name__)
            globals()[name] = getattr(module, name)
        elif name in __submodules:
            module = importlib.import_module(f".{name}", __name__)
            globals()[name] = module
        else:
            raise AttributeError(f"module {__name__} has no attribute {name}")
    return globals()[name]


def from_pretrained(path: str):
    """
    Load a pipeline from a model folder or a Hugging Face model hub.

    Args:
        path: The path to the model. Can be either local path or a Hugging Face model name.
    """
    import os
    import json
    is_local = os.path.exists(f"{path}/pipeline.json")

    if is_local:
        config_file = f"{path}/pipeline.json"
    else:
        from huggingface_hub import hf_hub_download
        config_file = hf_hub_download(path, "pipeline.json")

    with open(config_file, 'r') as f:
        config = json.load(f)
    cls_name = config['name']
    pipe_cls = getattr(sys.modules[__name__], cls_name)
    return pipe_cls.from_pretrained(path)


# For Pylance
if __name__ == '__main__':
    from . import samplers, rembg
    from .falco3dgen_image_to_3d import Falco3DGenImageTo3DPipeline, Pixal3DImageTo3DPipeline
    from .falco3dgen_mv_image_to_3d import Falco3DGenMVImageTo3DPipeline, Pixal3DMVImageTo3DPipeline
