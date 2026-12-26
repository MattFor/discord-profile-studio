from discord_profile_studio.system.launcher import TITLE, window_command

FILE = "discord-profile-studio.desktop"
# The name of the installed icon, and of its file without .png
ICON = "discord-profile-studio"
EXEC_ESCAPED = ("\\", '"', "`", "$")


# Desktop Entry spec: a quoted Exec argument escapes these with a backslash, and % doubles
def quote_exec(argument: str) -> str:
    for char in EXEC_ESCAPED:
        argument = argument.replace(char, "\\" + char)
    return '"' + argument.replace("%", "%%") + '"'


# lines are what the entry has besides its name, its icon and the command. icon is a name or a path
def render(*arguments: str, lines: tuple[str, ...], icon: str = ICON) -> str:
    program, *rest = window_command()
    command = " ".join([quote_exec(program), *rest, *arguments]).replace("\\", "\\\\")

    return "\n".join(
        [
            "[Desktop Entry]",
            "Type=Application",
            f"Name={TITLE}",
            f"Exec={command}",
            "Icon=" + icon.replace("\\", "\\\\"),
            "Terminal=false",
            *lines,
            "",
        ]
    )
