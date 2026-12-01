"""THE AWAKENING — level definition (Calder Institute, Sublevel B).

Single source of truth for the Chapter 1 facility.  Consumed by
tools/blender/build_level.py, which builds the architecture in Blender and
writes content/levels/awakening/layout.json for the game runtime.

Coordinates: metres, Z up, X east, Y north (identical in Blender and Panda3D).
Panda3D heading: 0 = facing +Y (north), 90 = facing -X (west), -90 = +X (east).
"""

WALL_T = 0.2          # wall thickness (each room builds a half-wall on its side)
DOOR_H = 2.12

# ------------------------------------------------------------------ materials
# name -> (polyhaven texture id, uv metres-per-tile, tint rgb, roughness scale)
MATERIALS = {
    "lino":        ("old_linoleum_flooring_01", 2.0, (0.92, 0.95, 0.92), 1.0),
    "tile_floor":  ("worn_tile_floor", 1.6, (1.0, 1.0, 1.0), 1.0),
    "dirty_tiles": ("dirty_tiles", 1.4, (0.95, 1.0, 0.97), 1.0),
    "concrete_fl": ("concrete_floor_worn_001", 3.0, (0.9, 0.9, 0.9), 1.0),
    "metal_floor": ("metal_plate", 1.5, (0.8, 0.8, 0.8), 1.0),
    "peel_wall":   ("peeling_painted_wall", 2.5, (0.86, 0.93, 0.88), 1.0),
    "plaster":     ("painted_plaster_wall", 2.5, (0.92, 0.92, 0.88), 1.0),
    "worn_plaster": ("worn_plaster_wall", 2.5, (0.85, 0.85, 0.8), 1.0),
    "wall_tiles":  ("square_tiled_wall", 1.2, (0.95, 1.0, 0.98), 1.0),
    "concrete_wl": ("concrete_wall_006", 3.0, (0.85, 0.85, 0.85), 1.0),
    "paint_conc":  ("painted_concrete", 3.0, (0.78, 0.82, 0.78), 1.0),
    "ceiling":     ("ceiling_interior", 2.4, (0.9, 0.9, 0.86), 1.0),
    "rust_metal":  ("rusty_metal_02", 1.5, (1.0, 1.0, 1.0), 1.0),
    "green_metal": ("green_metal_rust", 1.5, (1.0, 1.0, 1.0), 1.0),
    "grate":       ("metal_grate_rusty", 1.0, (1.0, 1.0, 1.0), 1.0),
    "debris":      ("concrete_debris", 1.5, (1.0, 1.0, 1.0), 1.0),
    "leather":     ("leather_white", 1.0, (0.75, 0.8, 0.78), 1.0),
}

# ---------------------------------------------------------------------- rooms
ROOMS = {
    "R1": dict(name="Recovery Room B-07", rect=(0.0, 0.0, 5.6, 4.8), h=2.8,
               floor="lino", wall="peel_wall", ceil="ceiling", trim=True,
               visible=["R2", "R3"]),
    "R2": dict(name="Examination Room", rect=(5.8, 0.0, 11.4, 4.8), h=2.8,
               floor="lino", wall="plaster", ceil="ceiling", trim=True,
               visible=["R1", "R3"]),
    "R3": dict(name="Reception", rect=(0.0, 5.0, 15.6, 13.8), h=3.0,
               floor="tile_floor", wall="peel_wall", ceil="ceiling", trim=True,
               visible=["R1", "R2", "R4", "R7"]),
    "R4": dict(name="Maintenance Corridor", rect=(15.8, 5.4, 31.6, 7.4), h=2.6,
               floor="concrete_fl", wall="concrete_wl", ceil="concrete_wl", trim=False,
               visible=["R3", "R5", "R6"]),
    "R5": dict(name="Security Office", rect=(16.2, 0.4, 22.4, 5.2), h=2.7,
               floor="lino", wall="worn_plaster", ceil="ceiling", trim=True,
               visible=["R4"]),
    "R6": dict(name="Emergency Generator Room", rect=(22.6, -0.6, 31.6, 5.2), h=3.4,
               floor="metal_floor", wall="concrete_wl", ceil="concrete_wl", trim=False,
               visible=["R4"]),
    "R7": dict(name="Quarantine Chamber", rect=(15.8, 7.6, 27.6, 15.6), h=3.0,
               floor="dirty_tiles", wall="wall_tiles", ceil="ceiling", trim=False,
               visible=["R3", "R8"]),
    "R8": dict(name="Emergency Stairwell", rect=(27.8, 8.0, 32.4, 15.6), h=7.2,
               floor="concrete_fl", wall="paint_conc", ceil="paint_conc", trim=False,
               visible=["R7"]),
}

# ---------------------------------------------------------------------- doors
# wall: "x" -> wall runs along X (door in a north/south wall, centre at (x, y))
#       "y" -> wall runs along Y (door in an east/west wall)
# lock: none | jammed | power | card | exit | surface
DOORS = [
    dict(id="D1_b07_reception", rooms=("R1", "R3"), pos=(2.2, 4.9), wall="x", width=1.0,
         kind="standard", lock="jammed", open_deg=0, swing=1),
    dict(id="D2_b07_exam", rooms=("R1", "R2"), pos=(5.7, 3.7), wall="y", width=0.95,
         kind="standard", lock="none", open_deg=28, swing=-1),
    dict(id="D3_exam_reception", rooms=("R2", "R3"), pos=(9.2, 4.9), wall="x", width=1.0,
         kind="standard", lock="none", open_deg=0, swing=1),
    dict(id="D4_reception_maint", rooms=("R3", "R4"), pos=(15.7, 6.4), wall="y", width=1.0,
         kind="metal", lock="none", open_deg=0, swing=1),
    dict(id="D5_reception_quarantine", rooms=("R3", "R7"), pos=(15.7, 11.6), wall="y", width=1.2,
         kind="quarantine", lock="power", open_deg=0, swing=1),
    dict(id="D6_maint_security", rooms=("R4", "R5"), pos=(18.0, 5.3), wall="x", width=0.95,
         kind="standard", lock="none", open_deg=0, swing=-1),
    dict(id="D7_maint_generator", rooms=("R4", "R6"), pos=(27.0, 5.3), wall="x", width=1.1,
         kind="metal", lock="card", open_deg=0, swing=-1),
    dict(id="D8_quarantine_exit", rooms=("R7", "R8"), pos=(27.7, 14.0), wall="y", width=1.1,
         kind="heavy", lock="exit", open_deg=0, swing=1),
    dict(id="D9_surface", rooms=("R8", None), pos=(28.6, 15.7), wall="x", width=1.1, base_z=3.6,
         kind="heavy", lock="surface", open_deg=0, swing=1),
]

# --------------------------------------------------------------------- stairs
STAIR_RISE, STAIR_RUN, STAIR_STEPS = 0.18, 0.28, 10
STAIRS = dict(
    flight1=dict(x=(31.0, 32.4), y0=12.4, dir=-1, z0=0.0),     # going south
    landing1=dict(rect=(27.8, 8.0, 32.4, 9.6), z=1.8),
    flight2=dict(x=(27.8, 29.2), y0=9.6, dir=1, z0=1.8),       # going north
    core=dict(rect=(29.2, 9.6, 31.0, 12.4), z=4.7),
    landing2=dict(rect=(27.8, 12.4, 29.4, 15.6), z=3.6, thick=0.2),
    railing=dict(x=29.42, y=(12.4, 15.6), z=3.6, h=1.05),
)

# ------------------------------------------------------- custom (built) props
# Built procedurally in build_level.py and exported as nodes of custom_props.glb
CUSTOM_PROPS = [
    "hospital_mattress", "exam_table", "iv_stand", "patient_monitor", "bed_tray",
    "reception_desk", "lockers", "cot", "cctv_bank", "breaker_panel", "lever",
    "generator", "gurney", "biohazard_bin", "decon_shower", "strip_curtain",
    "coat_stand", "raincoat", "xray_lightbox", "sink", "elevator_doors",
    "door_standard", "door_metal", "door_quarantine", "door_heavy",
    "door_frame", "keycard", "bandage", "notice_board", "paper_sheet",
    "handprints", "debris_pile", "fallen_beam", "ceiling_tile", "steam_pipe",
    "exit_sign", "card_reader", "maglock", "puddle", "battery", "moth_drawing",
    "cable_tray", "fuel_tank", "chair_simple", "diagram_poster", "sign_calder",
    "railing", "blood_trail", "tally_marks",
]

# --------------------------------------------------------------------- props
# (model, (x, y, z), heading_deg, scale, flags)  flags: s=solid collider
PROPS = [
    # ---- R1 recovery room
    ("old_bed_frame", (1.75, 2.55, 0.0), 90, 1.0, "s"),
    ("hospital_mattress", (1.75, 2.55, 0.52), 90, 1.0, ""),
    ("iv_stand", (0.55, 3.55, 0.0), 0, 1.0, ""),
    ("patient_monitor", (0.45, 1.45, 0.0), 30, 1.0, "s"),
    ("bed_tray", (1.55, 3.55, 0.0), 0, 1.0, "s"),
    ("portable_cassette_player", (1.55, 3.55, 0.79), 160, 1.0, ""),
    ("clipboard", (2.95, 2.25, 0.62), 80, 1.0, ""),
    ("drawer_cabinet", (4.85, 0.3, 0.0), 180, 1.0, "s"),
    ("wheelchair_01", (4.75, 1.55, 0.0), 250, 1.0, "s"),
    ("trashbag", (0.45, 0.45, 0.0), 0, 1.0, ""),
    ("wall_clock", (2.8, 0.12, 2.15), 0, 1.0, ""),
    ("medical_box", (4.85, 0.3, 0.0), 20, 1.0, "top:drawer_cabinet"),
    ("tally_marks", (2.72, 3.07, 0.47), 0, 1.0, ""),
    ("chair_simple", (3.7, 1.0, 0.0), 140, 1.0, "s"),
    # ---- R2 examination
    ("exam_table", (8.6, 2.2, 0.0), 0, 1.0, "s"),
    ("drawer_cabinet", (10.7, 0.3, 0.0), 180, 1.0, "s"),
    ("metal_office_desk", (7.7, 4.3, 0.0), 180, 0.85, "s"),
    ("binder_notebook", (7.3, 4.2, 0.79), 15, 1.0, ""),
    ("steel_frame_shelves_02", (11.1, 3.3, 0.0), 90, 1.0, "s"),
    ("medical_box", (11.1, 3.15, 1.02), 80, 0.8, ""),
    ("medical_tape", (11.1, 3.55, 1.02), 0, 1.0, ""),
    ("metal_stool_01", (9.5, 2.5, 0.0), 0, 1.0, "s"),
    ("xray_lightbox", (8.6, 0.12, 1.55), 0, 1.0, ""),
    ("sink", (6.2, 0.45, 0.0), 180, 1.0, "s"),
    ("desk_lamp_arm_01", (8.2, 4.45, 0.79), 200, 1.0, ""),
    ("industrial_microscope", (6.85, 4.4, 0.79), 160, 1.0, ""),
    ("korean_fire_extinguisher_01", (11.15, 4.55, 0.0), 0, 1.0, ""),
    ("vintage_flashlight", (10.7, 0.45, 0.62), 70, 1.0, "hidden"),
    ("bandage", (11.1, 3.42, 1.02), 0, 1.0, ""),
    # ---- R3 reception
    ("reception_desk", (7.6, 10.4, 0.0), 0, 1.0, "s"),
    ("classic_laptop", (7.2, 10.75, 1.05), 190, 1.0, ""),
    ("office_notepads", (8.4, 10.7, 1.05), 0, 0.45, ""),
    ("SchoolChair_01", (1.2, 7.0, 0.0), 0, 1.0, "s"),
    ("SchoolChair_01", (1.9, 7.0, 0.0), 0, 1.0, "s"),
    ("SchoolChair_01", (2.6, 7.05, 0.0), -8, 1.0, "s"),
    ("SchoolChair_01", (1.2, 9.2, 0.0), 180, 1.0, "s"),
    ("SchoolChair_01", (2.0, 9.4, 0.0), 160, 1.0, "s"),
    ("SchoolChair_01", (2.8, 9.2, 0.0), 185, 1.0, "s"),
    ("plastic_monobloc_chair_01", (4.3, 8.4, 0.0), 75, 1.0, "s"),
    ("battery", (4.3, 8.4, 0.0), 30, 1.0, "top:plastic_monobloc_chair_01"),
    ("vintage_crutches_01", (0.25, 8.2, 0.0), 90, 1.0, ""),
    ("coat_stand", (0.5, 13.3, 0.0), 0, 1.0, "s"),
    ("raincoat", (0.5, 13.3, 1.55), 0, 1.0, ""),
    ("Television_01", (7.6, 13.62, 2.15), 180, 1.3, ""),
    ("notice_board", (12.0, 13.75, 1.5), 180, 1.0, ""),
    ("elevator_doors", (4.4, 13.75, 0.0), 180, 1.0, "s"),
    ("sign_calder", (9.6, 13.75, 2.15), 180, 1.0, ""),
    ("debris_pile", (2.2, 5.95, 0.0), 0, 1.0, "s"),
    ("fallen_beam", (2.6, 6.2, 0.55), 25, 1.0, ""),
    ("ceiling_tile", (3.6, 6.6, 0.02), 30, 1.0, ""),
    ("ceiling_tile", (1.1, 6.9, 0.03), 75, 1.0, ""),
    ("handprints", (2.2, 5.01, 1.1), 0, 1.0, ""),
    ("WetFloorSign_01", (11.5, 7.4, 0.0), 30, 1.0, ""),
    ("trashbag", (14.8, 13.1, 0.0), 0, 1.0, ""),
    ("cardboard_box_01", (13.9, 5.4, 0.0), 10, 1.0, "s"),
    ("cardboard_box_01", (13.4, 5.35, 0.0), 40, 0.8, "s"),
    ("wheelchair_01", (12.6, 6.4, 0.0), 120, 1.0, "s"),
    ("fire_alarm", (15.5, 8.8, 1.45), 90, 1.0, ""),
    ("security_camera_01", (15.45, 13.5, 2.7), 135, 1.0, ""),
    ("maglock", (15.58, 12.3, 2.15), 90, 1.0, ""),
    ("standing_picture_frame_01", (8.6, 10.55, 1.05), 200, 1.0, ""),
    ("paper_sheet", (5.2, 8.6, 0.01), 20, 1.0, ""),
    ("paper_sheet", (10.5, 9.1, 0.01), 70, 1.0, ""),
    ("blood_trail", (13.5, 11.8, 0.006), 0, 1.0, ""),
    # ---- R4 maintenance corridor
    ("cable_tray", (23.7, 7.15, 2.25), 0, 1.0, ""),
    ("steam_pipe", (23.7, 5.62, 0.0), 0, 1.0, ""),
    ("modular_industrial_pipes_01", (20.0, 7.1, 0.6), 90, 1.0, ""),
    ("plastic_crate_01", (21.2, 7.0, 0.0), 15, 1.0, "s"),
    ("plastic_crate_01", (21.3, 7.05, 0.36), 40, 1.0, "s"),
    ("metal_jerrycan", (25.6, 7.1, 0.0), 80, 1.0, ""),
    ("hand_truck", (30.9, 7.0, 0.0), 200, 1.0, "s"),
    ("utility_box_01", (29.4, 7.36, 1.3), 180, 1.0, ""),
    ("puddle", (19.3, 6.3, 0.004), 0, 1.0, ""),
    ("puddle", (26.4, 6.6, 0.004), 60, 1.3, ""),
    ("card_reader", (26.25, 5.42, 1.25), 0, 1.0, ""),
    ("mousetrap", (17.0, 7.2, 0.0), 30, 1.0, ""),
    # ---- R5 security office
    ("metal_office_desk", (18.6, 1.6, 0.0), 0, 1.0, "s"),
    ("metal_office_desk", (20.8, 1.6, 0.0), 0, 1.0, "s"),
    ("cctv_bank", (19.7, 0.55, 0.0), 0, 1.0, "s"),
    ("lockers", (22.15, 3.6, 0.0), 90, 1.0, "s"),
    ("moth_drawing", (21.86, 3.2, 1.35), 90, 1.0, "hidden"),
    ("cot", (17.1, 3.9, 0.0), 0, 1.0, "s"),
    ("portable_cassette_player", (17.0, 3.7, 0.42), 30, 1.0, ""),
    ("keycard", (20.5, 1.75, 0.765), 20, 1.0, ""),
    ("classic_laptop", (18.4, 1.7, 0.76), 10, 1.0, ""),
    ("binder_notebook", (21.2, 1.5, 0.76), -20, 1.0, ""),
    ("diagram_poster", (16.22, 2.2, 1.5), -90, 1.0, ""),
    ("steel_frame_shelves_02", (21.9, 0.85, 0.0), 0, 1.0, "s"),
    ("security_camera_01", (16.4, 5.0, 2.55), -45, 1.0, ""),
    ("korean_fire_extinguisher_01", (22.2, 5.0, 0.0), 0, 1.0, ""),
    ("blood_trail", (17.8, 4.4, 0.006), 30, 1.0, ""),
    ("chair_simple", (18.6, 2.4, 0.0), 170, 1.0, "s"),
    # ---- R6 generator room
    ("generator", (27.6, 1.6, 0.0), 0, 1.0, "s"),
    ("breaker_panel", (23.0, 2.6, 1.0), -90, 1.0, "s"),
    ("fuel_tank", (30.8, 0.2, 0.0), 0, 1.0, "s"),
    ("metal_tool_chest", (24.3, -0.15, 0.0), 0, 1.0, "s"),
    ("portable_generator", (30.6, 4.0, 0.0), 200, 1.0, "s"),
    ("metal_jerrycan", (29.6, -0.2, 0.0), 10, 1.0, ""),
    ("metal_jerrycan", (29.9, -0.25, 0.0), -15, 1.0, ""),
    ("power_box_01", (31.5, 2.5, 1.4), 90, 1.0, ""),
    ("cable_tray", (27.0, 5.0, 3.0), 0, 1.0, ""),
    # ---- R7 quarantine
    ("decon_shower", (18.6, 11.6, 0.0), 0, 1.0, ""),
    ("strip_curtain", (20.2, 11.6, 0.0), 90, 1.0, ""),
    ("strip_curtain", (24.4, 11.6, 0.0), 90, 1.0, ""),
    ("gurney", (22.8, 8.6, 0.0), 0, 1.0, "s"),
    ("gurney", (25.6, 15.0, 0.0), 90, 1.0, "s"),
    ("biohazard_bin", (16.3, 8.1, 0.0), 0, 1.0, "s"),
    ("biohazard_bin", (27.1, 8.1, 0.0), 0, 1.0, "s"),
    ("biohazard_bin", (19.0, 15.1, 0.0), 0, 1.0, "s"),
    ("old_gas_mask", (23.3, 12.6, 0.0), 40, 1.0, ""),
    ("medical_box", (22.6, 8.5, 0.86), 0, 1.0, ""),
    ("exit_sign", (27.58, 14.0, 2.45), 90, 1.0, ""),
    ("card_reader", (27.58, 13.25, 1.25), 90, 1.0, ""),
    ("steel_frame_shelves_02", (16.15, 14.6, 0.0), -90, 1.0, "s"),
    ("rubber_duck_toy", (16.15, 14.5, 1.02), 120, 0.5, ""),
    ("blood_trail", (19.5, 13.8, 0.006), 110, 1.0, ""),
    # ---- R8 stairwell
    ("railing", (29.42, 14.0, 3.6), 0, 1.0, ""),
    ("exit_sign", (28.6, 15.58, 5.95), 180, 1.0, ""),
    ("korean_fire_extinguisher_01", (32.2, 15.3, 0.0), 0, 1.0, ""),
]

# --------------------------------------------------------------------- lights
# group: battery (on at start) | mains (on after power) | both
# flicker: none | dying | pulse | heartbeat | buzz
LIGHTS = [
    dict(id="L_r1_emergency", room="R1", pos=(4.6, 4.6, 2.35), color=(1.0, 0.16, 0.10), energy=3.2,
         radius=7.0, group="battery", flicker="pulse", fixture="emergency_red"),
    dict(id="L_r1_monitor", room="R1", pos=(0.6, 1.6, 1.25), color=(0.35, 1.0, 0.6), energy=0.35,
         radius=2.2, group="battery", flicker="buzz", fixture=None),
    dict(id="L_r2_fluor", room="R2", pos=(8.6, 2.4, 2.72), color=(0.85, 0.95, 1.0), energy=4.0,
         radius=8.0, group="battery", flicker="dying", fixture="mounted_fluorescent_lights"),
    dict(id="L_r3_emerg_w", room="R3", pos=(0.25, 10.4, 2.6), color=(1.0, 0.55, 0.22), energy=1.6,
         radius=7.5, group="battery", flicker="none", fixture="emergency_amber"),
    dict(id="L_r3_emerg_e", room="R3", pos=(15.35, 9.0, 2.6), color=(1.0, 0.55, 0.22), energy=1.4,
         radius=7.0, group="battery", flicker="none", fixture="emergency_amber"),
    dict(id="L_r3_fluor_a", room="R3", pos=(4.0, 9.4, 2.95), color=(0.85, 0.95, 1.0), energy=3.5,
         radius=8.0, group="mains", flicker="buzz", fixture="mounted_fluorescent_lights"),
    dict(id="L_r3_fluor_b", room="R3", pos=(11.2, 9.4, 2.95), color=(0.85, 0.95, 1.0), energy=3.0,
         radius=8.0, group="mains", flicker="dying", fixture="mounted_fluorescent_lights"),
    dict(id="L_r4_bulb_a", room="R4", pos=(17.6, 6.4, 2.35), color=(1.0, 0.78, 0.5), energy=1.1,
         radius=5.5, group="battery", flicker="buzz", fixture="industrial_caged_sconce"),
    dict(id="L_r4_bulb_b", room="R4", pos=(24.5, 6.4, 2.35), color=(1.0, 0.78, 0.5), energy=1.6,
         radius=6.5, group="mains", flicker="buzz", fixture="industrial_caged_sconce"),
    dict(id="L_r4_bulb_c", room="R4", pos=(30.4, 6.4, 2.35), color=(1.0, 0.78, 0.5), energy=1.4,
         radius=6.0, group="mains", flicker="none", fixture="industrial_caged_sconce"),
    dict(id="L_r5_emerg", room="R5", pos=(19.3, 5.0, 2.45), color=(1.0, 0.55, 0.22), energy=1.2,
         radius=6.0, group="battery", flicker="none", fixture="emergency_amber"),
    dict(id="L_r5_desk", room="R5", pos=(20.9, 1.4, 1.2), color=(1.0, 0.85, 0.6), energy=0.9,
         radius=4.0, group="mains", flicker="none", fixture=None),
    dict(id="L_r6_reader", room="R6", pos=(26.25, 5.55, 1.3), color=(1.0, 0.6, 0.1), energy=0.25,
         radius=1.6, group="battery", flicker="none", fixture=None),
    dict(id="L_r6_work_a", room="R6", pos=(25.0, 2.3, 3.2), color=(1.0, 0.88, 0.7), energy=3.5,
         radius=9.0, group="mains", flicker="none", fixture="caged_hanging_light"),
    dict(id="L_r6_work_b", room="R6", pos=(29.8, 2.3, 3.2), color=(1.0, 0.88, 0.7), energy=3.0,
         radius=9.0, group="mains", flicker="buzz", fixture="caged_hanging_light"),
    dict(id="L_r7_fluor_a", room="R7", pos=(18.2, 11.6, 2.95), color=(0.75, 1.0, 0.85), energy=3.2,
         radius=8.0, group="mains", flicker="heartbeat", fixture="mounted_fluorescent_lights"),
    dict(id="L_r7_fluor_b", room="R7", pos=(22.0, 11.6, 2.95), color=(0.75, 1.0, 0.85), energy=3.0,
         radius=8.0, group="mains", flicker="heartbeat", fixture="mounted_fluorescent_lights"),
    dict(id="L_r7_fluor_c", room="R7", pos=(25.8, 11.6, 2.95), color=(0.75, 1.0, 0.85), energy=2.6,
         radius=8.0, group="mains", flicker="dying", fixture="mounted_fluorescent_lights"),
    dict(id="L_r7_exit", room="R7", pos=(27.3, 14.0, 2.45), color=(0.2, 1.0, 0.35), energy=0.7,
         radius=4.0, group="battery", flicker="none", fixture=None),
    dict(id="L_r8_low", room="R8", pos=(30.0, 15.3, 2.6), color=(0.25, 1.0, 0.4), energy=1.3,
         radius=7.0, group="battery", flicker="none", fixture="emergency_green"),
    dict(id="L_r8_mid", room="R8", pos=(30.2, 8.25, 4.3), color=(0.25, 1.0, 0.4), energy=1.2,
         radius=7.0, group="battery", flicker="buzz", fixture="emergency_green"),
    dict(id="L_r8_top", room="R8", pos=(28.6, 15.35, 6.3), color=(0.25, 1.0, 0.4), energy=1.0,
         radius=6.0, group="battery", flicker="none", fixture="emergency_green"),
]

# ---------------------------------------------------------------- gameplay
PLAYER_START = dict(pos=(1.95, 3.15, 0.0), heading=0.0)      # sitting at the bed edge, facing D1
BED_VIEW = dict(pos=(1.15, 2.55, 0.78), hpr=(-90.0, 88.0, 0.0))   # lying, looking at the ceiling

INFECTED_START = dict(id="okafor", pos=(21.8, 11.4, 0.0), heading=-90.0)

CHECKPOINTS = {
    "start": dict(pos=(1.95, 3.15, 0.0), heading=0.0, room="R1"),
    "power_restored": dict(pos=(25.6, 3.4, 0.0), heading=40.0, room="R6"),
}

# interactables: id, kind, pos (x, y, z), radius, prompt, plus kind-specific data
INTERACTABLES = [
    dict(id="i_recorder", kind="recorder", pos=(1.55, 3.55, 0.85), radius=1.6, prompt="Play recorder"),
    dict(id="i_chart", kind="document", pos=(2.95, 2.25, 0.65), radius=1.9, prompt="Read chart",
         doc="patient_chart", bark="d_chart"),
    dict(id="i_tally", kind="examine", pos=(2.72, 3.05, 0.5), radius=1.7, prompt="Examine bed rail",
         bark="d_counting", sub="Someone was counting."),
    dict(id="i_flashlight", kind="pickup", pos=(10.7, 0.6, 0.62), radius=1.5, prompt="Search drawer",
         item="flashlight", bark="d_please_work"),
    dict(id="i_okafor_log", kind="document", pos=(7.3, 4.2, 0.82), radius=1.6, prompt="Read log",
         doc="okafor_log"),
    dict(id="i_bandage_r2", kind="pickup", pos=(11.1, 3.42, 1.06), radius=1.5, prompt="Take bandage",
         item="bandage"),
    dict(id="i_xray", kind="examine", pos=(8.6, 0.2, 1.55), radius=2.0, prompt="Examine scans",
         bark="d_xray", sub="That's not damage. That's surgical. Someone did that on purpose."),
    dict(id="i_visitor_log", kind="document", pos=(8.0, 10.6, 1.08), radius=1.8, prompt="Read visitor log",
         doc="visitor_log"),
    dict(id="i_notice", kind="document", pos=(12.0, 13.6, 1.5), radius=1.8, prompt="Read notice",
         doc="shelter_directive"),
    dict(id="i_sign", kind="examine", pos=(9.6, 13.6, 2.1), radius=3.5, prompt="Look at sign",
         bark="d_calder", sub="Calder Institute... Why do I know that name?"),
    dict(id="i_elevator", kind="examine", pos=(4.4, 13.5, 1.2), radius=1.8, prompt="Call elevator",
         bark="d_no_power", sub="No power."),
    dict(id="i_battery_r3", kind="pickup", pos=(4.3, 8.4, 0.47), radius=1.4, prompt="Take batteries",
         item="battery"),
    dict(id="i_keycard", kind="pickup", pos=(20.5, 1.75, 0.8), radius=1.5, prompt="Take keycard",
         item="keycard", bark="d_okafor"),
    dict(id="i_hale_memo", kind="document", pos=(18.4, 1.7, 0.85), radius=1.6, prompt="Read memo",
         doc="hale_memo"),
    dict(id="i_reyes_memo", kind="audiolog", pos=(17.0, 3.7, 0.5), radius=1.5, prompt="Play voice memo",
         audio="reyes_memo14", doc="reyes_memo"),
    dict(id="i_locker", kind="pickup", pos=(22.0, 3.6, 1.2), radius=1.5, prompt="Search locker",
         item="bandage", anchor="moth_drawing"),
    dict(id="i_diagram", kind="document", pos=(16.3, 2.2, 1.5), radius=1.8, prompt="Read procedure",
         doc="restore_procedure"),
    dict(id="i_breaker", kind="breaker", pos=(23.15, 2.6, 1.45), radius=1.7, prompt="Use breaker panel"),
    dict(id="i_gen_start", kind="generator", pos=(26.0, 1.6, 1.0), radius=1.8, prompt="Pull start lever"),
]

# trigger volumes: id, box (x0, y0, z0, x1, y1, z1), event, once
TRIGGERS = [
    dict(id="t_reception_enter", box=(0.0, 5.0, 0.0, 15.6, 13.8, 3.0), event="enter_reception", once=True),
    dict(id="t_debris_look", box=(0.5, 5.0, 0.0, 5.5, 8.5, 3.0), event="see_debris", once=True),
    dict(id="t_hallucination_girl", box=(4.0, 6.0, 0.0, 9.0, 12.5, 3.0), event="hallucination_girl", once=True),
    dict(id="t_maint_footsteps", box=(18.5, 5.4, 0.0, 20.5, 7.4, 2.6), event="footsteps_above", once=True),
    dict(id="t_steam_burst", box=(23.0, 5.4, 0.0, 24.6, 7.4, 2.6), event="steam_burst", once=True),
    dict(id="t_card_reader", box=(26.0, 5.4, 0.0, 28.0, 7.0, 2.6), event="see_card_reader", once=True),
    dict(id="t_security_enter", box=(16.2, 0.4, 0.0, 22.4, 5.2, 2.7), event="enter_security", once=True),
    dict(id="t_quarantine_enter", box=(15.8, 7.6, 0.0, 19.0, 15.6, 3.0), event="enter_quarantine", once=True),
    dict(id="t_okafor_near", box=(17.5, 8.5, 0.0, 26.0, 14.5, 3.0), event="okafor_near", once=False),
    dict(id="t_stairwell", box=(27.8, 12.4, 0.0, 32.4, 15.6, 3.0), event="enter_stairwell", once=True),
]

DOCUMENTS = {
    "patient_chart": ("Patient Chart — B-07",
        "PATIENT: K. (ID REDACTED BY ORDER OF PROG. DIR.)\n"
        "PROCEDURE: L (protocol 2) — DAY 117 POST-OP\n\n"
        "Induced coma maintained. Neural integration within expected range.\n"
        "Propofol infusion — pump on battery backup.\n\n"
        "DO NOT WAKE WITHOUT DR. HALE PRESENT.\n"
        "DO NOT DISCUSS PATIENT HISTORY WITH PATIENT.\n"
        "Next of kin: — NONE ON FILE —\n\n"
        "(handwritten, different pen:)\n"
        "He moves his lips in his sleep. Same word. Can't make it out. — M.O."),
    "okafor_log": ("Shift Log — M. Okafor",
        "Day 64. Reyes found more food on A. He says the noises upstairs are getting closer. "
        "I told him we aren't leaving the patient.\n\n"
        "[pages torn out]\n\n"
        "Day 79. He woke up today. He asked me his name, then he asked what he did. "
        "I told him I didn't know. I lied. He asked me to make him sleep again. Same words as last time.\n\n"
        "Day 117. I don't think he would want to remember. I've read what's in his file. "
        "I keep thinking I should hate him. I sit with him anyway. Somebody should.\n\n"
        "(below, shaky:) Reyes's scratch got me. If I start crying and can't stop, "
        "I'll lock myself in Quarantine. Card's in the office."),
    "visitor_log": ("Visitor Log — Sublevel B Reception",
        "08/14 — MORGAN, S. — Reason: \"family\" — DENIED (no clearance)\n"
        "08/16 — MORGAN, S. — DENIED\n"
        "08/21 — MORGAN, S. — DENIED — security escorted\n"
        "09/02 — MORGAN, S. — DENIED — \"tell him I know about the coffin\"\n"
        "            — not delivered per Dr. H."),
    "shelter_directive": ("Directorate Notice — 2040-08-11",
        "SHELTER-IN-PLACE DIRECTIVE\n\n"
        "All residents of Port Calder must remain indoors until further notice. "
        "Individuals exhibiting persistent weeping, disorientation or repetitive speech must not be approached. "
        "Report locations to Directorate field teams on Channel 9.\n\n"
        "Do not attempt to restrain affected family members. They are not able to recognise you."),
    "hale_memo": ("Memo — V. Hale",
        "Reyes, Okafor —\n\n"
        "Procedure complete. No one enters B-07 except Okafor. No exceptions, not the Directorate, not anyone.\n\n"
        "If he wakes, he must not be told who he is or what he worked on. He asked for this. Respect it.\n\n"
        "The batteries will hold until spring. I'll come back before then.\n\n— V.H."),
    "restore_procedure": ("Emergency Power — Sublevel B",
        "EMERGENCY POWER RESTORE\n\n"
        "1. MAIN breaker  ->  OFF\n"
        "2. BUS A  ->  ON.   BUS C  ->  ON.\n"
        "   Bus B feeds Sublevel C — FLOODED. KEEP OFF.\n"
        "3. Generator START lever  ->  PULL\n"
        "4. MAIN breaker  ->  ON"),
    "reyes_memo": ("Voice Memo — T. Reyes (#14)",
        "\"Memo fourteen. Okafor's asleep. The noises on A stopped for a couple days, which is worse. "
        "Doc Hale said the guy in B-07 is important. More important than us, I guess. "
        "I asked Okafor who he is. She just looked at me. ...My arm's bad. If it goes the way it goes "
        "with them — Miriam, don't you sit with me like you sit with him. Promise. ...End memo.\""),
}
