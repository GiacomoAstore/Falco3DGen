import gc
import hashlib
import importlib
import inspect
import json
import os
import shutil
import time
import torch
import torch.nn as nn

__attributes = {
    # Sparse Structure
    'SparseStructureEncoder': 'sparse_structure_vae',
    'SparseStructureDecoder': 'sparse_structure_vae',
    'SparseStructureFlowModel': 'sparse_structure_flow',
    
    # SLat Generation
    'SLatFlowModel': 'structured_latent_flow',
    'ElasticSLatFlowModel': 'structured_latent_flow',
    
    # SC-VAEs
    'SparseUnetVaeEncoder': 'sc_vaes.sparse_unet_vae',
    'SparseUnetVaeDecoder': 'sc_vaes.sparse_unet_vae',
    'FlexiDualGridVaeEncoder': 'sc_vaes.fdg_vae',
    'FlexiDualGridVaeDecoder': 'sc_vaes.fdg_vae'
}

__submodules = []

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


def _str_dtype_to_torch(val):
    if isinstance(val, torch.dtype):
        return val
    mapping = {
        'float32': torch.float32,
        'fp32': torch.float32,
        'float16': torch.float16,
        'fp16': torch.float16,
        'bfloat16': torch.bfloat16,
        'bf16': torch.bfloat16,
    }
    return mapping.get(str(val).lower(), torch.float32)


class DiskOffloadedModel(nn.Module):
    """
    Lazy disk-backed model proxy for Low-VRAM / constrained host-RAM environments.

    Keeps model weights on disk in cached safetensors and materializes them directly
    into the target compute device only when `.to('cuda')` / `.cuda()` is called,
    then frees them completely when `.cpu()` / `.to('cpu')` is called.
    """

    _SCALAR_META_KEYS = (
        'resolution',
        'in_channels',
        'out_channels',
        'model_channels',
        'cond_channels',
        'num_blocks',
        'num_heads',
    )

    def __init__(self, config: dict, model_file: str, kwargs: dict):
        super().__init__()
        object.__setattr__(self, '_config', config)
        object.__setattr__(self, '_model_file', model_file)
        object.__setattr__(self, '_init_kwargs', dict(kwargs))
        object.__setattr__(self, '_loaded_model', None)
        object.__setattr__(self, '_pending_resolution', None)
        object.__setattr__(self, '_target_device', torch.device('cpu'))
        object.__setattr__(self, '_low_vram_flag', False)
        object.__setattr__(self, '_eval_mode', True)

        args = config.get('args', {})
        for key in self._SCALAR_META_KEYS:
            if key in args:
                object.__setattr__(self, key, args[key])
        if 'dtype' in args:
            object.__setattr__(self, 'dtype', _str_dtype_to_torch(args['dtype']))
        elif args.get('use_fp16', False):
            object.__setattr__(self, 'dtype', torch.float16)

    @property
    def low_vram(self) -> bool:
        return self.__dict__.get('_low_vram_flag', False)

    @low_vram.setter
    def low_vram(self, value: bool) -> None:
        val = bool(value)
        object.__setattr__(self, '_low_vram_flag', val)
        loaded = self.__dict__.get('_loaded_model')
        if loaded is not None:
            loaded.low_vram = val

    @property
    def device(self) -> torch.device:
        loaded = self.__dict__.get('_loaded_model')
        if loaded is not None:
            try:
                return next(loaded.parameters()).device
            except StopIteration:
                pass
        return self.__dict__.get('_target_device', torch.device('cpu'))

    def _get_fast_cache_path(self, dt_map: dict) -> str:
        """Build deterministic path in native Linux filesystem for pre-cast native-dtype checkpoints."""
        cache_dir = os.environ.get("FALCO_FAST_CKPT_CACHE", "/var/cache/falco3dgen_fast")
        st = os.stat(self._model_file)
        sig_h = hashlib.blake2b(digest_size=10)
        sig_h.update(f"{self._model_file}|{st.st_size}|{int(st.st_mtime)}|".encode("utf-8"))
        for k in sorted(dt_map.keys()):
            sig_h.update(f"{k}:{dt_map[k]};".encode("utf-8"))
        stem = os.path.splitext(os.path.basename(self._model_file))[0]
        return os.path.join(cache_dir, f"{stem}_{sig_h.hexdigest()}.safetensors")

    def _materialize(self, device: torch.device) -> nn.Module:
        loaded = self.__dict__.get('_loaded_model')
        if loaded is not None:
            cur_dev = next(loaded.parameters()).device
            if cur_dev != device:
                loaded.to(device)
            object.__setattr__(self, '_target_device', device)
            return loaded

        from safetensors import safe_open
        from safetensors.torch import save_file

        t0 = time.perf_counter()
        model_cls = __getattr__(self._config['name'])
        init_kwargs = dict(self._init_kwargs)
        sig = inspect.signature(model_cls.__init__)
        if any(p.kind == inspect.Parameter.VAR_KEYWORD for p in sig.parameters.values()) or 'skip_init' in sig.parameters:
            init_kwargs.setdefault('skip_init', True)

        with torch.device('meta'):
            real_model = model_cls(**self._config['args'], **init_kwargs)

        dt_map = {}
        for n, p in real_model.named_parameters():
            dt_map[n] = p.dtype
        for n, b in real_model.named_buffers():
            dt_map[n] = b.dtype

        use_fast_cache = os.environ.get("FALCO_DISABLE_FAST_CACHE", "0") != "1"
        fast_path = self._get_fast_cache_path(dt_map) if use_fast_cache else None
        cache_hit = bool(fast_path and os.path.isfile(fast_path))

        state_dict = {}
        if cache_hit:
            try:
                load_dev = 'cuda:0' if device.type == 'cuda' else 'cpu'
                if device.type == 'cuda' and device.index is not None:
                    load_dev = f'cuda:{device.index}'
                with safe_open(fast_path, framework='pt', device=load_dev) as f:
                    for k in f.keys():
                        target_dtype = dt_map.get(k)
                        tensor = f.get_tensor(k)
                        if (
                            target_dtype is not None
                            and tensor.dtype != target_dtype
                            and not (tensor.is_complex() and not target_dtype.is_complex())
                        ):
                            tensor = tensor.to(device=device, dtype=target_dtype)
                        elif tensor.device != device:
                            tensor = tensor.to(device=device)
                        state_dict[k] = tensor
            except Exception as cache_exc:
                print(f"[FastCache] Corrupt/unreadable cache {fast_path} ({cache_exc}), rebuilding from source...")
                state_dict.clear()
                cache_hit = False
                try:
                    os.remove(fast_path)
                except OSError:
                    pass

        if not cache_hit:
            cache_dir = os.path.dirname(fast_path) if fast_path else None
            can_write_cache = False
            if fast_path and cache_dir:
                try:
                    os.makedirs(cache_dir, exist_ok=True)
                    free_bytes = shutil.disk_usage(cache_dir).free
                    can_write_cache = free_bytes >= 12 * 1024**3
                except OSError:
                    can_write_cache = False

            cast_dict = {} if can_write_cache else None
            with safe_open(self._model_file, framework='pt', device='cpu') as f:
                for k in f.keys():
                    target_dtype = dt_map.get(k)
                    tensor_cpu = f.get_tensor(k)
                    if (
                        target_dtype is not None
                        and tensor_cpu.dtype != target_dtype
                        and not (tensor_cpu.is_complex() and not target_dtype.is_complex())
                    ):
                        tensor_cpu = tensor_cpu.to(dtype=target_dtype)
                    if cast_dict is not None:
                        cast_dict[k] = tensor_cpu.contiguous()
                    state_dict[k] = tensor_cpu.to(device=device)

            if cast_dict is not None and fast_path:
                tmp_fast = fast_path + f".tmp.{os.getpid()}"
                try:
                    save_file(cast_dict, tmp_fast)
                    os.replace(tmp_fast, fast_path)
                except Exception as save_exc:
                    print(f"[FastCache] Warning writing {fast_path}: {save_exc}")
                    try:
                        if os.path.exists(tmp_fast):
                            os.remove(tmp_fast)
                    except OSError:
                        pass
                finally:
                    cast_dict.clear()
                    del cast_dict

        real_model.load_state_dict(state_dict, strict=False, assign=True)
        del state_dict
        gc.collect()

        meta_leftovers = [
            n for n, t in list(real_model.named_parameters()) + list(real_model.named_buffers())
            if t.is_meta
        ]
        if meta_leftovers:
            raise RuntimeError(f"Unresolved meta tensors in {self._config['name']}: {meta_leftovers[:5]}")

        if self.__dict__.get('_eval_mode', True):
            real_model.eval()
        real_model.low_vram = self.low_vram
        pending_res = self.__dict__.get('_pending_resolution')
        if pending_res is not None and hasattr(real_model, 'set_resolution'):
            real_model.set_resolution(pending_res)

        object.__setattr__(self, '_loaded_model', real_model)
        object.__setattr__(self, '_target_device', device)
        dt = time.perf_counter() - t0
        if fast_path:
            print(f"[FastCache] Loaded {self._config['name']} ({'HIT' if cache_hit else 'BUILT'}) in {dt:.2f}s")
        return real_model

    def _offload(self) -> None:
        if self.__dict__.get('_loaded_model') is not None:
            object.__setattr__(self, '_loaded_model', None)
            gc.collect()
            if torch.cuda.is_available():
                torch.cuda.empty_cache()
        object.__setattr__(self, '_target_device', torch.device('cpu'))

    def _ensure_loaded(self) -> nn.Module:
        loaded = self.__dict__.get('_loaded_model')
        if loaded is not None:
            return loaded
        target = self.__dict__.get('_target_device', torch.device('cuda' if torch.cuda.is_available() else 'cpu'))
        if target.type == 'cpu' and torch.cuda.is_available():
            target = torch.device('cuda')
        return self._materialize(target)

    def to(self, *args, **kwargs):
        device = kwargs.get('device', None)
        if device is None:
            for arg in args:
                if isinstance(arg, (torch.device, str)):
                    device = arg
                    break
        if device is not None:
            dev = torch.device(device)
            if dev.type == 'cpu':
                self._offload()
            else:
                self._materialize(dev)
            return self
        loaded = self.__dict__.get('_loaded_model')
        if loaded is not None:
            loaded.to(*args, **kwargs)
        return self

    def cuda(self, device=None):
        dev = torch.device(f'cuda:{device}' if isinstance(device, int) else (device or 'cuda'))
        self._materialize(dev)
        return self

    def cpu(self):
        self._offload()
        return self

    def eval(self):
        object.__setattr__(self, '_eval_mode', True)
        loaded = self.__dict__.get('_loaded_model')
        if loaded is not None:
            loaded.eval()
        return self

    def train(self, mode: bool = True):
        object.__setattr__(self, '_eval_mode', not mode)
        loaded = self.__dict__.get('_loaded_model')
        if loaded is not None:
            loaded.train(mode)
        return self

    def set_resolution(self, resolution: int) -> None:
        object.__setattr__(self, '_pending_resolution', resolution)
        object.__setattr__(self, 'resolution', resolution)
        loaded = self.__dict__.get('_loaded_model')
        if loaded is not None and hasattr(loaded, 'set_resolution'):
            loaded.set_resolution(resolution)

    def upsample(self, *args, **kwargs):
        return self._ensure_loaded().upsample(*args, **kwargs)

    def forward(self, *args, **kwargs):
        return self._ensure_loaded()(*args, **kwargs)

    def parameters(self, recurse: bool = True):
        loaded = self.__dict__.get('_loaded_model')
        if loaded is not None:
            return loaded.parameters(recurse=recurse)
        return iter(())

    def named_parameters(self, prefix: str = '', recurse: bool = True, remove_duplicate: bool = True):
        loaded = self.__dict__.get('_loaded_model')
        if loaded is not None:
            return loaded.named_parameters(prefix=prefix, recurse=recurse, remove_duplicate=remove_duplicate)
        return iter(())

    def __getattr__(self, name: str):
        try:
            return super().__getattr__(name)
        except AttributeError:
            loaded = self.__dict__.get('_loaded_model')
            if loaded is not None:
                return getattr(loaded, name)
            raise


def from_pretrained(path: str, **kwargs):
    """
    Load a model from a pretrained checkpoint.

    Args:
        path: The path to the checkpoint. Can be either local path or a Hugging Face model name.
              NOTE: config file and model file should take the name f'{path}.json' and f'{path}.safetensors' respectively.
        **kwargs: Additional arguments for the model constructor.
    """
    from safetensors.torch import load_file
    eager = kwargs.pop('_eager', False)
    use_disk_offload = (os.environ.get("LOW_VRAM", "0") == "1") and not eager

    is_local = os.path.exists(f"{path}.json") and os.path.exists(f"{path}.safetensors")

    if is_local:
        config_file = f"{path}.json"
        model_file = f"{path}.safetensors"
    else:
        from huggingface_hub import hf_hub_download
        path_parts = path.split('/')
        repo_id = f'{path_parts[0]}/{path_parts[1]}'
        model_name = '/'.join(path_parts[2:])
        config_file = hf_hub_download(repo_id, f"{model_name}.json")
        model_file = hf_hub_download(repo_id, f"{model_name}.safetensors")

    with open(config_file, 'r') as f:
        config = json.load(f)

    if use_disk_offload:
        return DiskOffloadedModel(config, model_file, kwargs)

    model_cls = __getattr__(config['name'])
    sig = inspect.signature(model_cls.__init__)
    if any(p.kind == inspect.Parameter.VAR_KEYWORD for p in sig.parameters.values()) or 'skip_init' in sig.parameters:
        kwargs.setdefault('skip_init', True)
    model = model_cls(**config['args'], **kwargs)
    model.load_state_dict(load_file(model_file), strict=False)

    return model


# For Pylance
if __name__ == '__main__':
    from .sparse_structure_vae import SparseStructureEncoder, SparseStructureDecoder
    from .sparse_structure_flow import SparseStructureFlowModel
    from .structured_latent_flow import SLatFlowModel, ElasticSLatFlowModel
        
    from .sc_vaes.sparse_unet_vae import SparseUnetVaeEncoder, SparseUnetVaeDecoder
    from .sc_vaes.fdg_vae import FlexiDualGridVaeEncoder, FlexiDualGridVaeDecoder
