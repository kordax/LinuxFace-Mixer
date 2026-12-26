import sys

if "--legacy-widgets" in sys.argv[1:]:
    sys.argv = [sys.argv[0], *[arg for arg in sys.argv[1:] if arg != "--legacy-widgets"]]
    from .app import main
else:
    from .qml_app import main

main()
