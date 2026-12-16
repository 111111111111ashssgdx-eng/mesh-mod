"""Mesh Mod — entry point for desktop & APK."""
import flet as ft
from meshmod.app import main as mesh_main

def _run():
    run = getattr(ft, "run", None)
    app_fn = getattr(ft, "app", None)
    if callable(run):
        run(mesh_main)
    elif callable(app_fn):
        app_fn(target=mesh_main)
    else:
        raise RuntimeError("Flet has no ft.run / ft.app")

if __name__ == "__main__":
    _run()
