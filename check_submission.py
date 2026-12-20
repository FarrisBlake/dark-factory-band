#!/usr/bin/env python3
import sys
import os
import glob

REQUIRED_ITEMS = [
    "presentation.pdf",
    "mandates/planner.md",
    "mandates/builder.md",
    "mandates/checker.md",
    "FACTORY.md",
    "README.md",
    "stage-1/app.py",
    "stage-1/Dockerfile",
    "stage-1/RUN.md",
    "room.json",
    "usage.json",
    "*.mp4",  # Special glob check for demo video
]

def check_pack(pack_dir):
    results = []
    present_count = 0

    for item in REQUIRED_ITEMS:
        if item == "*.mp4":
            # Check for any .mp4 file in the root or anywhere in the pack directory
            matches = glob.glob(os.path.join(pack_dir, "**", "*.mp4"), recursive=True)
            is_present = len(matches) > 0
            display_name = "demo_video.mp4" # Or generic description
            # Let's check specifically if there's an mp4 in root or matching standard convention, 
            # glob check across the whole tree or root. Usually a demo video ending in .mp4.
            # Let's check root or any subfolder, glob recursive covers it.
        else:
            path = os.path.join(pack_dir, item)
            is_present = os.path.isfile(path)
            display_name = item

        if is_present:
            results.append((display_name, True))
            present_count += 1
        else:
            results.append((display_name, False))

    for name, present in results:
        status = "PRESENT" if present else "MISSING"
        print(f"{status}: {name}")

    print(f"PRESENT {present_count}/12")
    return present_count == 12

def main():
    if len(sys.argv) != 2:
        print(f"Usage: {sys.argv[0]} <pack_directory>", file=sys.stderr)
        sys.exit(1)

    pack_dir = sys.argv[1]
    if not os.path.isdir(pack_dir):
        print(f"Error: {pack_dir} is not a valid directory.", file=sys.stderr)
        sys.exit(1)

    success = check_pack(pack_dir)
    sys.exit(0 if success else 1)

if __name__ == "__main__":
    main()
