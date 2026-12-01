"""Project paths and global constants."""
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
CONTENT = ROOT / "content"
LEVELS = CONTENT / "levels"
AUDIO = CONTENT / "audio"
PROPS = CONTENT / "props"
CHARACTERS = CONTENT / "characters"
FONTS = CONTENT / "fonts"
DIALOGUE = CONTENT / "dialogue"
SAVE_DIR = ROOT / "save"
PROFILE_DIR = ROOT / "profiling"
MEDIA_DIR = ROOT / "media"

GAME_TITLE = "AFTER HUMANITY"
VERSION = "0.1.0 — Chapter 1 vertical slice"

# collision groups (Bullet bitmask bits)
BIT_WORLD = 0
BIT_DOOR = 1
BIT_PLAYER = 2
BIT_ENEMY = 3

# player physical constants (metres, seconds)
PLAYER_RADIUS = 0.30
PLAYER_HEIGHT_STAND = 1.78
PLAYER_HEIGHT_CROUCH = 1.15
EYE_STAND = 1.64
EYE_CROUCH = 1.02
STEP_HEIGHT = 0.36
WALK_SPEED = 2.3
SPRINT_SPEED = 4.4
CROUCH_SPEED = 1.15
BACKPEDAL_FACTOR = 0.72
GROUND_ACCEL = 13.0
GROUND_DECEL = 11.0
AIR_ACCEL = 2.0
GRAVITY = 9.81
JUMP_SPEED = 3.1


def path_str(p: Path) -> str:
    """Panda3D filename string from an OS path."""
    from panda3d.core import Filename
    return Filename.from_os_specific(str(p)).get_fullpath()
