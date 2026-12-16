"""Точка входа Mesh Mod (Flet / APK)."""

import flet as ft

from meshmod.app import main as mesh_main


def _run():
    # Flet 1.x: ft.run(main)
    # Flet 0.x: ft.app(target=main)
    run = getattr(ft, "run", None)
    app = getattr(ft, "app", None)
    if callable(run):
        run(mesh_main)
    elif callable(app):
        app(target=mesh_main)
    else:
        raise RuntimeError(
            "Flet build without ft.run/ft.app. Update flet dependency and rebuild APK."
        )


if __name__ == "__main__":
    _run()
