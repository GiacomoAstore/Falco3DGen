# Falco3DGen Humanoid Joint Specification (Mecanim 19-Bone Hierarchy)

**Document Version:** 1.0.0  
**Status:** Approved Specification  
**Architecture Decision Record:** ADR-09  

---

## 1. Overview & Scope

This specification establishes the definitive anatomical landmarks, geometric reference stations, and coordinate constraints for the 19 standard joints required by the Unity Mecanim Humanoid Avatar system.

Every joint position $\mathbf{p}_j = [x_j, y_j, z_j]^T$ produced by the Falco3DGen Rigging Engine (Phase 2a) and all Ground Truth (GT) test fixtures MUST adhere strictly to the definitions, formulas, and constraints described herein.

---

## 2. Global Coordinate Conventions

1. **System Orientation:**
   - $+X$: Character's Left (lateral left).
   - $-X$: Character's Right (lateral right).
   - $+Y$: Character's Posterior / Back (or anterior / forward depending on facing convention; in Falco3DGen standardized canonical frame: $+Y = \text{posterior}$, $-Y = \text{anterior/facing direction}$).
   - $+Z$: Superior (Upward along vertical height axis, from $Z_{min}=0.0$ to $Z_{max}=H$).

2. **Sagittal Midline:**
   - The vertical median plane is defined by $X = X_{midline}$.
   - On bilaterally symmetric meshes centered at the origin, $X_{midline} = 0.0$ and $Y_{midline} = 0.0$.
   - On asymmetric meshes or meshes with off-center bounding boxes, $X_{midline}$ and $Y_{midline}$ are determined by the continuous volumetric centroid of the central torso cylinder.

---

## 3. The 19 Mecanim Joints: Definitions & Constraints

### 3.1 Torso & Head Column (Medial Joints)

All 5 medial column joints MUST lie strictly on the sagittal midline plane:
$$|x_j - X_{midline}| \le \epsilon, \quad |y_j - Y_{midline}| \le \epsilon \quad (\text{on symmetric meshes, } \epsilon \le 1\times 10^{-4}\text{ m})$$

Strict vertical ordering is physically invariant and anatomically mandatory:
$$Z_{min} < Z_{hips} < Z_{spine} < Z_{chest} < Z_{shoulder\_line} < Z_{neck} < Z_{head} \le Z_{max}$$

1. **`Hips` (Pelvic Center):**
   - **Anatomical Definition:** Root of the pelvic girdle, located midway between the femoral acetabula, immediately above the perineal crotch bifurcation.
   - **Vertical Station:** $Z_{hips} = Z_{crotch}$, where $Z_{crotch}$ is the physiological bifurcation height where bilateral thighs merge into the singular torso trunk ($Z \approx 0.467 \cdot H$).
   - **Depth / Transverse:** Continuous centroid of the horizontal torso slice at $Z_{hips}$.

2. **`Spine` (Lumbar Column):**
   - **Anatomical Definition:** Center of the lumbar spine ($L_3/L_4$), providing lumbar flexion and rotation for the lower trunk.
   - **Vertical Station:** $Z_{spine} = Z_{crotch} + 0.31 \cdot (Z_{neck} - Z_{crotch})$.
   - **Depth / Transverse:** Continuous cross-section centroid of the torso at $Z_{spine}$.

3. **`Chest` (Thoracic Column / Sternum Base):**
   - **Anatomical Definition:** Center of the mid-thoracic vertebral column ($T_7/T_8$), centered anteroposteriorly within the ribcage.
   - **Vertical Station:** $Z_{chest} = Z_{crotch} + 0.65 \cdot (Z_{neck} - Z_{crotch})$.
   - **Strict Constraint:** MUST be strictly BELOW the shoulder line ($Z_{chest} < Z_{shoulder}$). Never placed above or at the clavicular girdle.

4. **`Neck` (Cervical Column Base):**
   - **Anatomical Definition:** Base of the neck / cervicothoracic junction ($C_7/T_1$), located at the physiological narrowing between the clavicular girdle and the cranium.
   - **Vertical Station:** $Z_{neck} = Z_{narrowing}$, where $Z_{narrowing}$ is detected via transverse cross-section diameter minima ($Z \approx 0.813 \cdot H$).

5. **`Head` (Cranial Center of Mass):**
   - **Anatomical Definition:** Center of volume/mass of the cranium, located midway between ears and between chin and cranial apex ($Z \approx 0.90 \cdot H$).
   - **Vertical Station:** $Z_{head} = Z_{neck} + 0.48 \cdot (Z_{max} - Z_{neck})$.

---

### 3.2 Bilateral Girdle & Upper Limbs (Arms)

Symmetry rule: For symmetric fixtures, lateral coordinates are strictly anti-symmetric:
$$x_{Left} = -x_{Right}, \quad y_{Left} = y_{Right}, \quad z_{Left} = z_{Right}$$

1. **`LeftShoulder` / `RightShoulder` (Clavicular Origin):**
   - **Anatomical Definition:** Medial origin of the clavicle at the sternoclavicular notch. This represents the optional Mecanim shoulder bone that allows shrugging.
   - **Lateral Offset:** $X = X_{midline} \pm 0.0533 \cdot H$.
   - **Vertical Station:** $Z_{shoulder} = Z_{crotch} + 0.82 \cdot (Z_{neck} - Z_{crotch})$.

2. **`LeftUpperArm` / `RightUpperArm` (Humeral Head / Shoulder Pivot):**
   - **Anatomical Definition:** Center of the glenohumeral joint (pivot head of the humerus inside the glenoid cavity of the scapula).
   - **Lateral Offset:** $X = X_{midline} \pm 0.1067 \cdot H$ (entering the lateral arm cylinder).
   - **Vertical Station:** Coincident with $Z_{shoulder}$ in canonical T-pose.

3. **`LeftLowerArm` / `RightLowerArm` (Elbow Joint):**
   - **Anatomical Definition:** Hinge center of the humeroulnar joint (elbow apex).
   - **Trajectory Rule:** Located along the medial curve axis of the arm branch.
   - **Straight Arm (T/A-pose):** Midpoint (50% arc length) between UpperArm and Hand.
   - **Bent Arm (Dynamic / Hand on Hip):** Located at the vertex of maximum lateral curvature / outward deflection along the arm curve.

4. **`LeftHand` / `RightHand` (Wrist Center / Palm Base):**
   - **Anatomical Definition:** Radiocarpal joint center at the distal end of the forearm, base of the metacarpus.
   - **Trajectory Rule:** Located at 92-95% of the total limb branch length along the arm curve.

---

### 3.3 Bilateral Pelvic Girdle & Lower Limbs (Legs)

1. **`LeftUpperLeg` / `RightUpperLeg` (Femoral Head / Hip Socket):**
   - **Anatomical Definition:** Center of the acetabulofemoral articulation (hip socket).
   - **Lateral Offset:** $X = X_{midline} \pm 0.0853 \cdot H$.
   - **Vertical Station:** $Z = Z_{crotch} = Z_{hips}$.

2. **`LeftLowerLeg` / `RightLowerLeg` (Knee Joint):**
   - **Anatomical Definition:** Center of the tibiofemoral joint (knee apex).
   - **Vertical Station:** $Z_{knee} = Z_{min} + 0.54 \cdot (Z_{crotch} - Z_{min})$ ($Z \approx 0.253 \cdot H$).
   - **Lateral / Sagittal:** Centroid of the transverse leg cross section at $Z_{knee}$.

3. **`LeftFoot` / `RightFoot` (Ankle Joint):**
   - **Anatomical Definition:** Center of the talocrural articulation (ankle).
   - **Vertical Station:** $Z_{ankle} = Z_{min} + 0.040 \cdot H$.
   - **Lateral / Sagittal:** Centroid of the lower leg cross section at $Z_{ankle}$.

---

## 4. Geometric Invariants & Quality Acceptance Rules

| Metric | Tolerance on Canonical Fixtures | Tolerance on Dynamic Fixtures |
| :--- | :--- | :--- |
| **Medial Midline Deviation** $\|X - X_{mid}\|, \|Y - Y_{mid}\|$ | $< 1\times 10^{-4}\text{ m}$ (0.1 mm) | N/A (Midline follows torso curvature) |
| **Bilateral Symmetry Difference** $\|e_L - e_R\|$ | $< 1\times 10^{-4}\text{ m}$ | N/A |
| **Vertical Order Invariant** $Z_{spine} < Z_{chest} < Z_{shoulder}$ | Mandatory ($\Delta Z \ge 0.02 \cdot H$) | Mandatory |
| **Mean Joint Error ($\% H$)** | $< 3.5\% \cdot H$ | $< 7.0\% \cdot H$ (and strictly better than legacy) |
| **SDF Containment** | $SDF \le -\delta$ ($\delta = 0.015 \cdot H$) | $SDF \le -\delta$ |

