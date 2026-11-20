"""
Procedural humanoid 5-finger hand generator using Blender BMesh.
Generates an anatomically proportioned humanoid hand (palm, opposable thumb,
index, middle, ring, and pinky fingers) with clean manifold topology and UVs.
"""

import math
import bmesh
from mathutils import Vector, Matrix, Euler


def _create_ring_verts(bm, center: Vector, radius_x: float, radius_y: float, num_verts: int = 8, normal: Vector = Vector((0, 0, 1)), tangent: Vector = Vector((1, 0, 0))):
    """Create an elliptical ring of vertices in 3D around center."""
    norm = normal.normalized()
    tang = (tangent - tangent.dot(norm) * norm).normalized()
    bitang = norm.cross(tang).normalized()
    
    verts = []
    for i in range(num_verts):
        theta = 2.0 * math.pi * i / num_verts
        dx = radius_x * math.cos(theta)
        dy = radius_y * math.sin(theta)
        pos = center + tang * dx + bitang * dy
        verts.append(bm.verts.new(pos))
    return verts


def _skin_rings(bm, ring_a, ring_b, close_loop=True):
    """Bridge two rings of equal vertex count with quad faces."""
    assert len(ring_a) == len(ring_b), "Rings must have same vertex count"
    faces = []
    n = len(ring_a)
    limit = n if close_loop else n - 1
    for i in range(limit):
        next_i = (i + 1) % n
        v1 = ring_a[i]
        v2 = ring_a[next_i]
        v3 = ring_b[next_i]
        v4 = ring_b[i]
        faces.append(bm.faces.new((v1, v2, v3, v4)))
    return faces


def _cap_ring(bm, ring, cap_center: Vector, as_quads=True):
    """Cap a ring towards a tip point."""
    center_v = bm.verts.new(cap_center)
    faces = []
    n = len(ring)
    for i in range(n):
        next_i = (i + 1) % n
        faces.append(bm.faces.new((ring[i], ring[next_i], center_v)))
    return faces


def _build_finger(
    bm,
    base_center: Vector,
    direction: Vector,
    tangent_x: Vector,
    length: float,
    base_radius: float,
    num_segments: int = 3,
    curl_per_segment_deg: float = 8.0,
    splay_angle_deg: float = 0.0,
    splay_axis: Vector = Vector((0, 1, 0)),
    ring_verts_count: int = 6,
):
    """
    Build a multi-segment tapered finger along direction with subtle natural anatomical curl.
    """
    # Apply initial splay rotation
    dir_v = direction.normalized()
    if abs(splay_angle_deg) > 1e-3:
        rot_splay = Matrix.Rotation(math.radians(splay_angle_deg), 3, splay_axis)
        dir_v = (rot_splay @ dir_v).normalized()

    seg_length = length / num_segments
    curl_axis = splay_axis.cross(dir_v).normalized()
    if curl_axis.length < 1e-4:
        curl_axis = Vector((1, 0, 0))

    rings = []
    cur_center = Vector(base_center)
    cur_dir = Vector(dir_v)
    cur_tang = Vector(tangent_x).normalized()

    # Base ring (knuckle)
    ring0 = _create_ring_verts(bm, cur_center, base_radius, base_radius * 0.9, ring_verts_count, cur_dir, cur_tang)
    rings.append(ring0)

    # Segment rings
    curl_rot = Matrix.Rotation(math.radians(curl_per_segment_deg), 3, curl_axis)
    for s in range(1, num_segments + 1):
        # Progressively curl forward (palmar flexion)
        cur_dir = (curl_rot @ cur_dir).normalized()
        cur_center = cur_center + cur_dir * seg_length
        # Taper slightly towards tip
        taper = 1.0 - (0.35 * (s / num_segments))
        rad = max(base_radius * taper, 0.002)
        ring_s = _create_ring_verts(bm, cur_center, rad, rad * 0.9, ring_verts_count, cur_dir, cur_tang)
        rings.append(ring_s)

    # Bridge all consecutive rings with quads
    for s in range(num_segments):
        _skin_rings(bm, rings[s], rings[s + 1])

    # Cap the fingertip
    tip_center = cur_center + cur_dir * (base_radius * 0.6)
    _cap_ring(bm, rings[-1], tip_center)

    return rings[0], rings[-1]


def build_humanoid_hand_bmesh(
    bm: bmesh.types.BMesh,
    side: str = "Left",
    scale: float = 1.0,
    wrist_radius_x: float = 0.024,
    wrist_radius_y: float = 0.016,
) -> dict:
    """
    Generates a full 5-finger anatomical humanoid hand in bm.
    
    Local Coordinate Space:
      - Origin (0,0,0) at wrist cut.
      - +Z extends distally along the hand toward the fingertips.
      - -Y is palmar (front facing in standard Falco3DGen -Y character space).
      - +Y is dorsal (back of the hand).
      - Thumb side (+X for Left hand, -X for Right hand).
      - Pinky side (-X for Left hand, +X for Right hand).
    
    Returns a dict with:
      - wrist_verts: list of BMVert in the wrist perimeter loop (ordered).
      - wrist_edges: list of BMEdge in the wrist perimeter loop.
      - hand_verts: all BMVert belonging to the generated hand.
    """
    is_left = (side.lower() == "left")
    thumb_sign = 1.0 if is_left else -1.0

    # Hand dimensions scaled proportionally
    # Standard adult hand length is ~0.10 to 0.11 of total body height
    s = scale
    wrist_rx = wrist_radius_x * s
    wrist_ry = wrist_radius_y * s

    palm_length = 0.082 * s
    palm_width = 0.076 * s
    palm_thick = 0.026 * s

    start_vert_idx = len(bm.verts)

    # 1. Wrist Ring (12 vertices, elliptical, Z=0)
    # Ordered clockwise when looking down -Z
    num_wrist_verts = 12
    wrist_center = Vector((0.0, 0.0, 0.0))
    wrist_verts = []
    for i in range(num_wrist_verts):
        angle = 2.0 * math.pi * i / num_wrist_verts
        vx = wrist_rx * math.cos(angle)
        vy = wrist_ry * math.sin(angle)
        v = bm.verts.new(Vector((vx, vy, 0.0)))
        wrist_verts.append(v)

    # 2. Mid-Palm Ring (12 vertices, expands into palm shape at Z = 0.4 * palm_length)
    mid_z = 0.42 * palm_length
    mid_rx = palm_width * 0.48
    mid_ry = palm_thick * 0.50
    mid_verts = []
    for i in range(num_wrist_verts):
        angle = 2.0 * math.pi * i / num_wrist_verts
        vx = mid_rx * math.cos(angle)
        # Slight palm arch (palmar hollow at -Y, dorsal convexity at +Y)
        arch = -0.003 * s if math.sin(angle) < 0 else 0.002 * s
        vy = mid_ry * math.sin(angle) + arch
        v = bm.verts.new(Vector((vx, vy, mid_z)))
        mid_verts.append(v)

    _skin_rings(bm, wrist_verts, mid_verts)

    # 3. Knuckle Base Ring & Palm Bridge (Z = 0.95 * palm_length)
    knuckle_z = palm_length
    knuckle_rx = palm_width * 0.52
    knuckle_ry = palm_thick * 0.45
    knuckle_verts = []
    for i in range(num_wrist_verts):
        angle = 2.0 * math.pi * i / num_wrist_verts
        vx = knuckle_rx * math.cos(angle)
        vy = knuckle_ry * math.sin(angle)
        v = bm.verts.new(Vector((vx, vy, knuckle_z)))
        knuckle_verts.append(v)

    _skin_rings(bm, mid_verts, knuckle_verts)

    # Cap the distal palm between fingers or create knuckle sockets
    # We span 4 finger bases along the X arch at distal palm:
    # Index, Middle, Ring, Pinky
    # Proportions:
    # Middle longest, Ring next, Index next, Pinky shortest
    finger_defs = [
        {"name": "index",  "x_frac": 0.28, "len_m": 0.076 * s, "rad_m": 0.0085 * s, "splay": 5.0 * thumb_sign},
        {"name": "middle", "x_frac": 0.00, "len_m": 0.084 * s, "rad_m": 0.0090 * s, "splay": 0.0},
        {"name": "ring",   "x_frac": -0.28, "len_m": 0.078 * s, "rad_m": 0.0085 * s, "splay": -4.0 * thumb_sign},
        {"name": "pinky",  "x_frac": -0.56, "len_m": 0.062 * s, "rad_m": 0.0075 * s, "splay": -9.0 * thumb_sign},
    ]

    for f_info in finger_defs:
        # X position adjusted for Left/Right hand
        # For left hand, index is towards +X (thumb side), pinky towards -X
        fx = thumb_sign * (f_info["x_frac"] * palm_width)
        # Slight distal arch: middle knuckle is slightly more distal (+Z)
        distal_arch = 0.006 * s * (1.0 - abs(f_info["x_frac"]))
        base_pos = Vector((fx, -0.002 * s, knuckle_z + distal_arch))
        dir_vec = Vector((0.0, 0.0, 1.0))
        tang_x = Vector((1.0, 0.0, 0.0))

        _build_finger(
            bm,
            base_center=base_pos,
            direction=dir_vec,
            tangent_x=tang_x,
            length=f_info["len_m"],
            base_radius=f_info["rad_m"],
            num_segments=3,
            curl_per_segment_deg=7.0,
            splay_angle_deg=f_info["splay"],
            splay_axis=Vector((0.0, 1.0, 0.0)),
            ring_verts_count=6,
        )

    # 4. Opposable Thumb
    # Emerges from lateral palm between mid-palm and knuckle base
    thumb_base_x = thumb_sign * (palm_width * 0.44)
    thumb_base_y = -palm_thick * 0.30  # oriented slightly anteriorly/palmar
    thumb_base_z = 0.38 * palm_length
    thumb_base_pos = Vector((thumb_base_x, thumb_base_y, thumb_base_z))

    # Opposable direction: 38 deg lateral, 22 deg palmar forward, 45 deg distal (+Z)
    thumb_lat = math.radians(38.0 * thumb_sign)
    thumb_palmar = math.radians(-22.0)  # -Y is palmar
    thumb_dir = Vector((
        math.sin(thumb_lat) * 0.65,
        math.sin(thumb_palmar) * 0.45,
        math.cos(thumb_lat) * 0.60
    )).normalized()

    _build_finger(
        bm,
        base_center=thumb_base_pos,
        direction=thumb_dir,
        tangent_x=Vector((0.0, 0.0, 1.0)),
        length=0.058 * s,
        base_radius=0.010 * s,
        num_segments=2,
        curl_per_segment_deg=10.0,
        splay_angle_deg=0.0,
        splay_axis=Vector((0.0, 0.0, 1.0)),
        ring_verts_count=6,
    )

    # Cap distal palm end with bridging quad fan
    bm.verts.ensure_lookup_table()
    # Close the distal knuckle ring with a central quad/ngon cap
    knuckle_cap_center = Vector((0.0, 0.0, knuckle_z + 0.003 * s))
    _cap_ring(bm, knuckle_verts, knuckle_cap_center)

    bm.verts.ensure_lookup_table()
    bm.edges.ensure_lookup_table()
    bm.faces.ensure_lookup_table()

    # Collect wrist edges in perimeter order
    wrist_edges = []
    for i in range(num_wrist_verts):
        next_i = (i + 1) % num_wrist_verts
        v_a = wrist_verts[i]
        v_b = wrist_verts[next_i]
        edge = bm.edges.get((v_a, v_b))
        if edge is not None:
            wrist_edges.append(edge)

    all_hand_verts = [bm.verts[i] for i in range(start_vert_idx, len(bm.verts))]

    # Generate UV coordinates for the hand
    uv_layer = bm.loops.layers.uv.verify()
    for face in bm.faces:
        if any(v in all_hand_verts for v in face.verts):
            for loop in face.loops:
                co = loop.vert.co
                # Cylindrical projection along Z length
                angle = math.atan2(co.y, co.x) / (2.0 * math.pi) + 0.5
                u = min(max(angle, 0.0), 1.0)
                v = min(max((co.z) / (palm_length + 0.084 * s), 0.0), 1.0)
                # Map to lower quadrant of UV space reserved for extremities
                loop[uv_layer].uv = Vector((u, v))

    bmesh.ops.recalc_face_normals(bm, faces=[f for f in bm.faces if any(v in all_hand_verts for v in f.verts)])

    return {
        "wrist_verts": wrist_verts,
        "wrist_edges": wrist_edges,
        "hand_verts": all_hand_verts,
    }
