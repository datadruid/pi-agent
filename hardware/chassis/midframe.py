#!/usr/bin/env python3
"""Mid-frame chassis plate for the Zero 2 W build (see docs/enclosure-and-power.md).

Parametric: change the numbers in PARAMS and run

    pip install manifold3d trimesh numpy
    python hardware/chassis/midframe.py            # writes midframe.stl + layout.json

Coordinates (mm): X across the device (0 = left edge seen from the BACK),
Y up the device (0 = bottom, where USB-C exits), Z = depth. The plate's front
face (screen side) is Z = 0; its back face is Z = PLATE_T, and the board posts
grow towards the back cover (+Z). The speaker cradle grows towards the front
(-Z), in the pocket below the screen glass.

Every number tagged [M] is not published by the maker and must be measured
before printing; [I] is inferred. Untagged sizes are from datasheets.
"""
import json
import os
import sys

import manifold3d as mf

P = dict(
    # cavity and plate
    CAV_W=68.0, CAV_H=113.0,          # inside of shell, 2 mm walls -> 72 x 117 outside [I]
    CLEAR=0.5,                         # gap plate <-> shell walls, each side
    PLATE_T=1.2, RIM_H=2.0, RIM_W=1.2, CORNER_R=3.0,
    # screen (on the front of the plate) - Waveshare 3.5" LCD (F), 61.00 x 92.44
    SCR_W=61.0, SCR_H=92.44, SCR_TOP_GAP=4.5,
    SCR_T=6.6,                         # glass front to PCB back (14.6 - 8.0 standoffs) [V, Waveshare drawing]
    SCR_GAP=3.0,                       # printed pads replace the screen's 8 mm standoffs [I: clears its FPC latch]
    # Screen in portrait, top = the end with the 13-pin socket. Positions are on the
    # screen, seen from the back: sx from its left edge, sy down from its top edge.
    SCR_PADS=((6.0, 3.48), (55.0, 3.48), (6.0, 61.48), (55.0, 61.48)),   # 58 x 49 standoff pattern [V]
    SCR_PAD_D=6.0,
    GH_SOCKET=(21.0, 10.5, 22.0, 4.0),  # 13-pin GH1.25 socket x, y, w, h, 4.5 mm tall [V drawing, I height]
    SPRING_PINS=(53.0, 12.4, 6.0, 27.0),  # spring-pin strip; plan is to remove the pins [V drawing]
    KEEP_SPRING_PINS=False,            # True cuts a window so they can stay (then the Clipper socket must not sit over them)
    # Zero-footprint boards: 65 x 30, holes 58 x 23 at 3.5 mm from edges
    BRD_L=65.0, BRD_W=30.0, HOLE_IN=3.5,
    POST_OD=5.5, POST_HOLE=3.6,        # 3.6 mm for M2.5 heat-set inserts [I]
    PI_POST=3.4,                       # clears the 13-pin plug under the Pi's edge [I]
    CLIP_POST=9.0,                     # Clipper socket 8.5 mm faces the plate [I]
    SUGAR_POST=10.5,                   # PiSugar cell 10 mm faces the plate [I/M]
    # where things sit (plate coordinates, see layout())
    SUGAR_Y=0.0, BAND_H=16.0, BOARD_GAP=2.0,
    # boost + load switch in the middle band
    BOOST=15.2, SWITCH_W=12.0, SWITCH_H=10.0,                 # switch size [I]
    # speaker in the pocket under the screen glass, 15 x 11 x 3.5 [I]
    SPK_W=15.0, SPK_H=11.0, SPK_T=3.5,
    FIX_HOLE=2.7,                      # M2.5 screws, plate -> front shell bosses
)


def box(x, y, z, w, h, d):
    return mf.Manifold.cube([w, h, d]).translate([x, y, z])


def cyl(x, y, z, h, r):
    return mf.Manifold.cylinder(h, r, quality=48).translate([x, y, z])


def rounded_plate(w, h, t, r):
    core = box(r, 0, 0, w - 2 * r, h, t) + box(0, r, 0, w, h - 2 * r, t)
    for cx in (r, w - r):
        for cy in (r, h - r):
            core += cyl(cx, cy, 0, t, r)
    return core


def layout(p):
    """Positions of everything, in plate coordinates (mm)."""
    W = p["CAV_W"] - 2 * p["CLEAR"]
    H = p["CAV_H"] - 2 * p["CLEAR"]
    L, B = p["BRD_L"], p["BRD_W"]
    sugar = dict(x=(W - L) / 2, y=p["SUGAR_Y"], w=L, h=B)                  # lying across
    band_y = sugar["y"] + B
    top_y = band_y + p["BAND_H"]
    pair_w = 2 * B + p["BOARD_GAP"]
    x0 = (W - pair_w) / 2
    pi = dict(x=x0, y=top_y, w=B, h=L)                                     # standing up
    clip = dict(x=x0 + B + p["BOARD_GAP"], y=top_y, w=B, h=L)
    scr_top = H - (p["SCR_TOP_GAP"] - p["CLEAR"])
    screen = dict(x=(W - p["SCR_W"]) / 2, y=scr_top - p["SCR_H"], w=p["SCR_W"], h=p["SCR_H"])
    boost = dict(x=5.5, y=band_y + (p["BAND_H"] - p["BOOST"]) / 2, w=p["BOOST"], h=p["BOOST"])
    switch = dict(x=boost["x"] + p["BOOST"] + 3, y=band_y + (p["BAND_H"] - p["SWITCH_H"]) / 2,
                  w=p["SWITCH_W"], h=p["SWITCH_H"])
    spk = dict(x=(W - p["SPK_W"]) / 2, y=(screen["y"] - p["SPK_H"]) / 2, w=p["SPK_W"], h=p["SPK_H"])
    return dict(W=W, H=H, sugar=sugar, pi=pi, clip=clip, screen=screen, boost=boost,
                switch=switch, speaker=spk, band_y=band_y, top_y=top_y)


def holes(b, p):
    i = p["HOLE_IN"]
    return [(b["x"] + i, b["y"] + i), (b["x"] + b["w"] - i, b["y"] + i),
            (b["x"] + i, b["y"] + b["h"] - i), (b["x"] + b["w"] - i, b["y"] + b["h"] - i)]


def build(p):
    lo = layout(p)
    W, H, T = lo["W"], lo["H"], p["PLATE_T"]
    part = rounded_plate(W, H, T, p["CORNER_R"])

    # stiffening rim round the back edge
    rim = rounded_plate(W, H, p["RIM_H"], p["CORNER_R"]) - rounded_plate(
        W - 2 * p["RIM_W"], H - 2 * p["RIM_W"], p["RIM_H"], p["CORNER_R"] - p["RIM_W"]
    ).translate([p["RIM_W"], p["RIM_W"], 0])
    part += rim.translate([0, 0, T])

    # board posts with insert holes
    r, rh = p["POST_OD"] / 2, p["POST_HOLE"] / 2
    for key, hgt in (("pi", p["PI_POST"]), ("clip", p["CLIP_POST"]), ("sugar", p["SUGAR_POST"])):
        for (x, y) in holes(lo[key], p):
            part += cyl(x, y, T, hgt, r)
            part -= cyl(x, y, T + 0.4, hgt, rh)

    # boost: low fence on the back face; switch board: two clips
    b = lo["boost"]
    fence = box(b["x"] - 1, b["y"] - 1, T, b["w"] + 2, b["h"] + 2, 1.5) - box(b["x"], b["y"], T, b["w"], b["h"], 2)
    part += fence
    s = lo["switch"]
    part += box(s["x"] - 1, s["y"], T, 1, s["h"], 2.5) + box(s["x"] + s["w"], s["y"], T, 1, s["h"], 2.5)

    # pads on the FRONT face that bear on the screen PCB where its standoffs were
    for (sx, sy) in p["SCR_PADS"]:
        x, y = lo["screen"]["x"] + sx, lo["screen"]["y"] + lo["screen"]["h"] - sy
        part += cyl(x, y, -p["SCR_GAP"], p["SCR_GAP"], p["SCR_PAD_D"] / 2)
        part -= cyl(x, y, -p["SCR_GAP"] - 1, T + p["SCR_GAP"] + 2, 1.35)   # M2.5 clearance, optional screw

    # speaker cradle on the FRONT face, below the screen glass, with a sound hole behind
    k = lo["speaker"]
    cradle = box(k["x"] - 1.2, k["y"] - 1.2, -p["SPK_T"], k["w"] + 2.4, k["h"] + 2.4, p["SPK_T"]) - box(
        k["x"], k["y"], -p["SPK_T"] - 1, k["w"], k["h"], p["SPK_T"] + 1)
    part += cradle

    # cut-outs
    cuts = []
    sc = lo["screen"]

    def on_screen(sx, sy):  # screen-back coordinates -> plate coordinates
        return sc["x"] + sx, sc["y"] + sc["h"] - sy

    # window round the 13-pin socket so the plug and cable pass through the plate
    gx, gy, gw, gh = p["GH_SOCKET"]
    x, y = on_screen(gx, gy + gh)
    cuts.append(box(x - 1.5, y - 1.5, -p["SCR_GAP"] - 1, gw + 3, gh + 3, T + p["SCR_GAP"] + 3))
    if p["KEEP_SPRING_PINS"]:
        px, py, pw, ph = p["SPRING_PINS"]
        x, y = on_screen(px, py + ph)
        cuts.append(box(x - 1, y - 1, -1, pw + 2, ph + 2, T + 2))
    pi = lo["pi"]
    # vent slots under the Pi's processor
    for i in range(4):
        cuts.append(box(pi["x"] + 7, pi["y"] + 28 + i * 4, -1, 16, 2, T + 1.01))
    # two screws into the front shell, at the ends of the middle band
    for x in (2.6, W - 2.6):
        cuts.append(cyl(x, lo["band_y"] + p["BAND_H"] / 2, -1, T + 5, p["FIX_HOLE"] / 2))
    for c in cuts:
        part -= c

    # two tabs at the top edge that hook into slots in the front shell
    for x in (W / 2 - 14, W / 2 + 6):
        part += box(x, H, 0, 8, 2.0, T)

    return part, lo


def main():
    out_dir = os.path.dirname(os.path.abspath(__file__))
    part, lo = build(P)
    mesh = part.to_mesh()
    import numpy as np
    import trimesh

    verts = np.asarray(mesh.vert_properties)[:, :3]
    faces = np.asarray(mesh.tri_verts)
    tm = trimesh.Trimesh(verts, faces, process=True)
    tm.export(os.path.join(out_dir, "midframe.stl"))
    lo["params"] = P
    with open(os.path.join(out_dir, "layout.json"), "w") as f:
        json.dump(lo, f, indent=1)
    bb = tm.bounds
    print(f"midframe.stl: {len(tm.faces)} triangles, watertight={tm.is_watertight}, "
          f"size {bb[1][0]-bb[0][0]:.1f} x {bb[1][1]-bb[0][1]:.1f} x {bb[1][2]-bb[0][2]:.1f} mm, "
          f"{tm.volume/1000:.1f} cm3", file=sys.stderr)


if __name__ == "__main__":
    main()
