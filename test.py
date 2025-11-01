import os
import xml.etree.ElementTree as ET
import json
from collections import Counter
from math import sqrt
from translation import translation_dict

# --- Input dataset folders ---
folders = [
    r"C:\Users\lenovo\Desktop\cucbicase\cubicasa5k\cubicasa5k\high_quality",
    r"C:\Users\lenovo\Desktop\cucbicase\cubicasa5k\cubicasa5k\high_quality_architectural",
    r"C:\Users\lenovo\Desktop\cucbicase\cubicasa5k\cubicasa5k\colorful"
]

# --- Collect SVG files ---
svg_files = []
for main_dir in folders:
    for root_dir, dirs, files in os.walk(main_dir):
        for f in files:
            if f.lower().endswith(".svg"):
                svg_files.append(os.path.join(root_dir, f))

# --- Limit to 20 SVG files ---
svg_files = svg_files[:20]
print("Found", len(svg_files), "SVG files. Processing...")

# --- Helper: calculate polygon area ---
def polygon_area(points_str):
    try:
        pts = [list(map(float, p.split(','))) for p in points_str.strip().split()]
        if len(pts) < 3:
            return 0
        area = 0
        for i in range(len(pts)):
            x1, y1 = pts[i]
            x2, y2 = pts[(i + 1) % len(pts)]
            area += x1 * y2 - x2 * y1
        return abs(area) / 2.0
    except:
        return 0


# --- Process each SVG file ---
for svg_path in svg_files:
    try:
        # --- Detect dataset type ---
        if "colorful" in svg_path.lower():
            dataset_type = "colorful"
        elif "high_quality_architectural" in svg_path.lower():
            dataset_type = "high_quality_architectural"
        elif "high_quality" in svg_path.lower():
            dataset_type = "high_quality"
        else:
            dataset_type = "unknown"

        tree = ET.parse(svg_path)
        root = tree.getroot()

        # --- Initialize data structure ---
        data = {
            "analysis_type": "Architectural Floor Plan SVG Analysis",
            "plan_details": {
                "id": os.path.basename(svg_path).split('.')[0],
                "version": "v1-1",
                "dataset_type": dataset_type,
                "view_box": root.get("viewBox"),
                "floor_level": {
                    "id": None,
                    "spaces_summary": {"count": 0, "classes": []},
                    "walls_summary": {"count": 0, "types": [], "openings": {"windows": 0, "doors": 0}},
                    "fixed_furniture_summary": {"count": 0, "types": []}
                }
            },
            "detailed_spaces": []
        }

        # --- Find floor id ---
        for g in root.findall(".//{*}g"):
            cls = g.get("class") or ""
            if "Floor" in cls or "Floorplan" in cls:
                data["plan_details"]["floor_level"]["id"] = g.get("id")

        # --- Temporary containers ---
        space_classes = set()
        wall_types = set()
        furniture_types = set()
        spaces_data = []
        door_count = 0
        window_count = 0

        # --- Parse SVG elements ---
        for g in root.findall(".//{*}g"):
            cls = g.get("class") or ""

            # --- Rooms / Spaces ---
            if "Space" in cls and "SpaceDimensionsLabel" not in cls:
                room_id = g.get("id")
                room_type = cls.replace("Space ", "").strip()
                space_classes.add(room_type)

                # --- Label (name) ---
                name = ""
                label = g.find(".//{*}text")
                if label is not None and label.text:
                    name = label.text.strip()

                # --- Polygon data ---
                poly = g.find(".//{*}polygon")
                dims = ""
                area_m2 = 0
                polygon_points = ""
                if poly is not None:
                    pts = poly.get("points")
                    if pts:
                        polygon_points = pts.strip()
                        dims = f"{len(pts.split())} points"
                        area_px = polygon_area(pts)
                        area_m2 = round(area_px * (0.01 ** 2), 2)

                # --- Translate name ---
                translated = translation_dict.get(name, name)
                final_class = translated if room_type in ["UserDefined", "Undefined"] else room_type

                spaces_data.append({
                    "id": room_id,
                    "class": final_class,
                    "original_label": name if name else room_type,
                    "dimensions_approx_ft": dims,
                    "size_approx_m2": area_m2,
                    "polygon_points": polygon_points,
                    "location_relative": "Extracted from SVG structure."
                })

            # --- Walls ---
            if "Wall" in cls:
                wall_types.add("External" if "External" in cls else "Interior")

            # --- Windows ---
            if "Window" in cls:
                window_count += 1

            # --- Doors ---
            if "Door" in cls:
                door_count += 1

            # --- Fixed Furniture ---
            if "FixedFurniture" in cls:
                furniture_types.add("Furniture")

        # --- Fill summaries ---
        data["plan_details"]["floor_level"]["spaces_summary"]["count"] = len(spaces_data)
        data["plan_details"]["floor_level"]["spaces_summary"]["classes"] = sorted(list(space_classes))
        data["plan_details"]["floor_level"]["walls_summary"]["count"] = len(wall_types)
        data["plan_details"]["floor_level"]["walls_summary"]["types"] = sorted(list(wall_types))
        data["plan_details"]["floor_level"]["walls_summary"]["openings"]["windows"] = window_count
        data["plan_details"]["floor_level"]["walls_summary"]["openings"]["doors"] = door_count
        data["plan_details"]["floor_level"]["fixed_furniture_summary"]["count"] = len(furniture_types)
        data["plan_details"]["floor_level"]["fixed_furniture_summary"]["types"] = sorted(list(furniture_types))
        data["detailed_spaces"] = spaces_data

        # --- Generate prompt with room counts and sizes ---
        valid_rooms = [s for s in spaces_data if s["class"].lower() not in ["undefined", "undefined space", "userdefined"]]

        if not valid_rooms:
            prompt_text = "Generate a simple floor plan with undefined spaces."
        else:
            room_counts = Counter([s["class"] for s in valid_rooms])
            room_descriptions = []
            for room_name, count in room_counts.items():
                example_room = next(s for s in valid_rooms if s["class"] == room_name)
                area = example_room["size_approx_m2"]
                side = round(sqrt(area), 1) if area > 0 else 0
                room_descriptions.append(
                    f"{count} {room_name.lower()} (~{area} m², approx {side}x{side} m)"
                )

            if len(room_descriptions) > 1:
                prompt_text = (
                    "Generate a floor plan that includes "
                    + ", ".join(room_descriptions[:-1])
                    + f", and {room_descriptions[-1]}."
                )
            else:
                prompt_text = f"Generate a floor plan that includes {room_descriptions[0]}."

        # --- Move prompt to top ---
        final_data = {"prompt": prompt_text}
        final_data.update(data)
        data = final_data

        # --- Save JSON in same folder as SVG ---
        json_filename = os.path.basename(svg_path).replace(".svg", "_data.json")
        json_path = os.path.join(os.path.dirname(svg_path), json_filename)
        with open(json_path, "w", encoding="utf-8") as f:
            json.dump(data, f, indent=2, ensure_ascii=False)

        print(f"✅ Created JSON for {os.path.basename(svg_path)} → {json_path}")

    except Exception as e:
        print("❌ Error processing", svg_path, ":", e)
