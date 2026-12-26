from dataclasses import dataclass


# How a person looks on Discord. A program cannot set it there, so it is kept to be pasted
@dataclass(slots=True)
class Profile:
    display_name: str = ""
    pronouns: str = ""
    about: str = ""
    status: str = ""
    # Names of kept pictures, see storage/pictures.py
    avatar: str = ""
    banner: str = ""
    # As #RRGGBB
    banner_color: str = ""
    primary_color: str = ""
    accent_color: str = ""
    # Decoration, effect, nameplate: choices from Discord's own lists
    extras: str = ""


# In the order of Discord's settings, with what each one is called there
CAPTIONS = {
    "display_name": "Display name",
    "pronouns": "Pronouns",
    "avatar": "Avatar",
    "banner": "Banner",
    "banner_color": "Banner colour",
    "primary_color": "Theme primary",
    "accent_color": "Theme accent",
    "about": "About me",
    "status": "Status",
    "extras": "Decoration, effect and nameplate",
}
PICTURES = ("avatar", "banner")
