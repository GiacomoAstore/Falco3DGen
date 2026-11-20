"""
Falco3DGen Core Framework
State-of-the-art Multi-View 3D Generative Pipeline & Biomechanical Auto-Rigging Engine.
"""
import sys

# Ensure pixal3d module is loaded and aliased symmetrically
try:
    import pixal3d
    from pixal3d import *
    sys.modules['falco3dgen'] = pixal3d
    # Alias submodules
    for mod_name in list(sys.modules.keys()):
        if mod_name == 'pixal3d' or mod_name.startswith('pixal3d.'):
            alias = mod_name.replace('pixal3d', 'falco3dgen', 1)
            sys.modules[alias] = sys.modules[mod_name]
except (ImportError, ModuleNotFoundError):
    pass
