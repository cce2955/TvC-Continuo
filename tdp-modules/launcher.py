"""
launcher.py
-----------
Single entry point for the TvCGUI frozen EXE.
"""

import multiprocessing
import sys


def main():
    if "--pillow-self-test" in sys.argv:
        from PIL import Image, ImageDraw, ImageFont, _imaging, _imagingft
        image = Image.new("L", (64, 32))
        font = ImageFont.load_default()
        ImageDraw.Draw(image).text((0, 0), "TvC", font=font, fill=255)
        if not image.getbbox():
            raise RuntimeError("Pillow rendering self-test failed")
        print("[Pillow] Frozen font rendering OK")
        return
    mode = "main"

    args = sys.argv[1:]
    for i, arg in enumerate(args):
        if arg == "--mode" and i + 1 < len(args):
            mode = args[i + 1]
            break

    if mode == "master_overlay":
        from tvcgui.features.overlay import master_renderer
        master_renderer.main()

    elif mode == "hud_overlay":
        from tvcgui.features.overlay import hud_renderer
        hud_renderer.main()

    else:
        import main as hud_main
        hud_main.main()


if __name__ == "__main__":
    multiprocessing.freeze_support()
    main()