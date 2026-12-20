DARK = {
    "background": "#09090B",
    "surface": "#151518",
    "secondary": "#202024",
    "border": "#2B2B30",
    "text": "#F5F3ED",
    "muted": "#A6A6AF",
    "gold": "#E8C36A",
    "gold_text": "#171207",
    "highlight": "#302712",
    "green": "#7BD8A3",
    "red": "#FF8585",
}


LIGHT = {
    "background": "#F5F4F0",
    "surface": "#FFFFFF",
    "secondary": "#EFEEE9",
    "border": "#E5E2DA",
    "text": "#191918",
    "muted": "#686761",
    "gold": "#896010",
    "gold_text": "#FFFFFF",
    "highlight": "#FFF1CF",
    "green": "#227A49",
    "red": "#B33232",
}


def palette(dark=True):
    return DARK if dark else LIGHT
