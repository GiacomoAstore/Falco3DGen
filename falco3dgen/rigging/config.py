from dataclasses import dataclass, field
from typing import Tuple, List

@dataclass
class RiggingV2Config:
    # Decimation target for fast geodesic computation
    decimation_target: int = 5000
    
    # Core torso height station relative to total height [z_min_ratio, z_max_ratio]
    torso_z_range: Tuple[float, float] = (0.45, 0.65)
    torso_x_width_ratio: float = 0.20
    
    # Geodesic prominence threshold to qualify as an extremity
    min_extremity_geodesic_ratio: float = 0.30
    
    # Appendages allowed (not treated as topology errors)
    allowed_appendages: List[str] = field(default_factory=lambda: ["beak", "tail", "ear", "hat_ribbon", "wing"])
    
    # SDF margin inside surface: joint must satisfy SDF <= -sdf_delta
    sdf_delta: float = 0.012  # in meters (relative to 1.8m normalized character)
    
    # Distance threshold to consider an arm extremity "fused" with torso/pelvis
    fused_limb_surface_dist_ratio: float = 0.06
    
    # Confidence scoring thresholds
    confidence_high: float = 0.85
    confidence_med: float = 0.60
    
    # Acceptance error threshold on synthetic fixtures (% of character height)
    acceptance_max_joint_error_pct: float = 3.5
